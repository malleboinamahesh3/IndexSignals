"""Web dashboard (http://127.0.0.1:8765) - runs in the same program as the live engine.
Screens: Today, Strategies, Backtest, Chart, Settings. Read-only except strategy tiers / settings."""
import json
import os
import sqlite3
import threading
import traceback
from datetime import timedelta

import numpy as np
import pandas as pd
from flask import Flask, jsonify, request, send_from_directory

from . import config, indicators as I
from . import backtest as BT
from .frame import Frame
from .market import Store, candles, closed_only

HERE = os.path.dirname(os.path.abspath(__file__))
PROMOTE = {"trades": 40, "win": 65.0}


def _num(x, d=2):
    try:
        x = float(x)
        return None if not np.isfinite(x) else round(x, d)
    except (TypeError, ValueError):
        return None


def save_settings(patch):
    s = {}
    if os.path.exists(config.SETTINGS_PATH):
        with open(config.SETTINGS_PATH, encoding="utf-8-sig") as f:
            s = json.load(f)
    def merge(a, b):
        for k, v in b.items():
            if isinstance(v, dict) and isinstance(a.get(k), dict): merge(a[k], v)
            else: a[k] = v
    merge(s, patch)
    with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2)
    return s


STARTED = int(__import__('time').time())


def create_app(engine=None, strategies=None):
    app = Flask(__name__, static_folder=os.path.join(HERE, "static"))
    app.config["JSON_SORT_KEYS"] = False
    store = Store()
    from .strategies import load_all
    strategies = strategies or (engine.strategies if engine else load_all(config.load_settings()))
    bt_state = {"status": "idle", "result": None, "error": None, "started": None}

    def db():
        return sqlite3.connect(config.DB_PATH, timeout=10)

    def m1(sym, days=45):
        if engine is not None and sym in engine.market.m1:
            return engine.market.m1[sym]
        start = config.now_ist().replace(tzinfo=None) - timedelta(days=days)
        return store.load(sym, start)

    # ---------------------------------------------------------------- pages
    @app.route("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    # ---------------------------------------------------------------- Today
    @app.route("/api/state")
    def state():
        now = config.now_ist()
        out = {"now": now.strftime("%d-%b-%Y %H:%M:%S"), "engine": engine is not None, "indices": {}, "open": [], "today": [], "messages": [],
               "stopouts": engine.stopouts if engine else 0, "telegram": bool(engine and engine.telegram and engine.telegram.ready)}
        for sym in list(config.INDICES) + ["VIX"]:
            df = m1(sym)
            if df is None or len(df) == 0: continue
            days = df.index.normalize().unique()
            today = df[df.index.normalize() == days[-1]]; prev = df[df.index.normalize() == days[-2]] if len(days) > 1 else today
            live = engine.market.ltp.get(sym, (None,))[0] if engine else None
            last = float(live or today.c.iloc[-1]); pc = float(prev.c.iloc[-1])
            try:      # official previous close (closing session), as Kite/Groww show it; falls back to the last candle
                d0 = days[-1].date()
                if engine is not None and hasattr(engine.market, "prev_official_close"):
                    oc = engine.market.prev_official_close(sym, d0)
                else:
                    from .market import Store
                    dcs = Store().day_closes(sym); prv = [d for d in dcs if d < d0]; oc = dcs[max(prv)] if prv else None
                if oc: pc = float(oc)
            except Exception:
                pass
            info = {"price": _num(last), "prev_close": _num(pc), "change": _num(last - pc), "change_pct": _num((last / pc - 1) * 100),
                    "high": _num(today.h.max()), "low": _num(today.l.min()), "open": _num(today.o.iloc[0]), "as_of": f"{today.index[-1]:%d-%b %H:%M}"}
            if sym in config.INDICES:
                rng = df.groupby(df.index.normalize()).agg(h=("h", "max"), l=("l", "min"))
                avg = float((rng.h - rng.l).iloc[-21:-1].mean())
                # trend day = what the strategies see: 1-minute closes 09:15-15:14 only. After 15:15 the index price
                # is frozen for the closing session and the final close print is not tradable by the rules.
                sess = today[today.index.hour * 60 + today.index.minute < 15 * 60 + 15]
                o0 = float(today.o.iloc[0])
                mv = ((sess.c - o0) / avg) if avg and len(sess) else pd.Series([0.0])
                move = float(mv.iloc[-1])
                peak = float(mv.max()) if mv.max() > -mv.min() else float(mv.min())
                info.update(avg_range=_num(avg, 1), day_move=_num(move), day_move_peak=_num(peak), trend_day=abs(peak) > 0.75)
            out["indices"][sym] = info
        if engine is not None:
            auto = getattr(engine, "auto_index", None) or getattr(engine, "auto", None)    # index alerts' order buttons
            lines = {}
            for bk in (getattr(engine, "auto", None), getattr(engine, "auto_index", None)):
                if bk is not None: lines.update(bk.lines())
            out["orders"] = auto.status() if auto is not None else None
            def leg(l, t):
                return {"key": l.label, "label": l.label, "symbol": l.symbol.split(":")[1], "entry": _num(l.entry), "now": _num(l.last), "exit": _num(l.exit),
                        "pnl": _num(t.pnl(l, l.exit if t.status != "open" else None), 1), "stop": _num(l.entry * (1 + t.level / 100)),
                        "lot": l.lot, "pos": lines.get(f"{t.id}|{l.label}")}
            scalp_rows = []
            for t in engine.trades:
                row = {"id": t.id, "strategy": t.strategy.id, "name": t.strategy.name, "index": t.index, "tier": t.tier,
                       "side": "CALL" if t.direction > 0 else "PUT", "label": t.label, "reason": t.reason, "time": f"{t.signal_time:%H:%M}",
                       "spot": _num(t.spot, 1), "level": _num(t.level, 1), "best": _num(t.best if t.best > -1e8 else 0, 1),
                       "legs": [leg(l, t) for l in t.legs.values()] + [
                           {"key": f"B:{b.label}", "label": (b.label if b.label.startswith("🎯") else f"💰 {b.label}") + (f" ({getattr(b, 'lots', 1)} lots)" if getattr(b, 'lots', 1) > 1 else "")
                            + (" (open)" if b.status == "open" and t.status != "open" else ""),
                            "symbol": b.leg.symbol.split(":")[1], "entry": _num(b.leg.entry), "now": _num(b.leg.last), "exit": _num(b.leg.exit),
                            "pnl": _num(b.pnl(b.leg.exit if b.status != "open" else None), 1), "lot": b.leg.lot, "budget_open": b.status == "open",
                            "pos": lines.get(f"{t.id}|B:{b.label}")} for b in getattr(t, "budget", []) if not getattr(b, "silent", False)],
                       "status": t.status, "exit_reason": t.exit_reason,
                       "exit_time": f"{t.exit_time:%H:%M}" if t.exit_time else ""}
                if getattr(t.strategy, "section", "index") == "scalp":
                    scalp_rows.append(row); continue
                (out["open"] if t.status == "open" else out["today"]).append(row)
            out["scalp_trades"] = scalp_rows
            with engine.lock:
                out["messages"] = [{"time": f"{m[0]:%H:%M:%S}", "kind": m[1], "text": m[2], "live": m[3]}
                                   for m in engine.messages[-300:] if not str(m[1]).startswith(("stock", "scalp"))][-60:][::-1]
                out["scalp_messages"] = [{"time": f"{m[0]:%H:%M:%S}", "kind": m[1], "text": m[2], "live": m[3]}
                                         for m in engine.messages[-300:] if str(m[1]).startswith("scalp")][-60:][::-1]
        else:
            con = db()
            try:
                day = con.execute("SELECT max(day) FROM trades").fetchone()[0]
                if day:
                    rows = con.execute("SELECT strategy, name, idx, tier, direction, label, reason, signal_time, itm_symbol, itm_entry, itm_exit, itm_pnl, exit_time, exit_reason FROM trades WHERE day=? ORDER BY id", (day,)).fetchall()
                    for r in rows:
                        out["today"].append({"strategy": r[0], "name": r[1], "index": r[2], "tier": r[3], "side": "CALL" if r[4] > 0 else "PUT",
                                             "label": r[5], "reason": r[6], "time": (r[7] or "")[11:16], "status": "closed",
                                             "legs": [{"label": "ITM", "symbol": r[8], "entry": r[9], "exit": r[10], "pnl": _num(r[11], 1)}],
                                             "exit_time": (r[12] or "")[11:16], "exit_reason": r[13]})
            except sqlite3.Error:
                pass
            con.close()
        return jsonify(out)

    # ---------------------------------------------------------------- Strategies
    def latest_backtest():
        rep = config.REPORTS
        files = sorted(f for f in os.listdir(rep) if f.startswith("backtest_trades_")) if os.path.isdir(rep) else []
        if not files: return None, None
        t = pd.read_csv(os.path.join(rep, files[-1]))
        return t, files[-1][16:29]

    STOCK_BT = {"S-R1A": "5 yrs, 218 stocks: 1,060 alerts, 64.5% won, ₹444/lot avg (model)",
                "S-R1B": "5 yrs: 60% won overall; on days without R1A it lost → paper",
                "S-GAP": "5 yrs: 481 alerts, 59.7% won, ₹204/lot avg (model)",
                "S-WLP": "PUT · downtrend stock breaks its 20-day low · REAL option prices: 288 trades, 76% won, ₹445/lot (−30% stop)",
                "S-BNC": "CALL · bounce above yesterday's high after a selloff day · REAL option prices: 110 trades, 72% won, ₹156/lot (weak)"}

    try:
        REAL = json.load(open(os.path.join(os.path.dirname(__file__), "real_results.json"), encoding="utf-8"))
    except Exception:
        REAL = {"index": {}, "scalp": {}, "stamp": None, "note": ""}

    SCALP_BT = {"SC1": "trend-day pullback to the 1-min EMA20", "SC2": "trend-day 15-min breakout",
                "SC3V": "1-min EMA 9/21 cross + RSI, +5% target, VWAP side, VIX not falling (SC3 merged in)",
                "SC4": "fade a fresh 3-min EMA 9/15 cross (-10% stop)",
                "SC7M": "3-min RSI(2) extreme inside the EMA50 trend, VWAP side: buying strength (dip entries optional, SC7 merged in)", "SC8": "5-min inside-bar breakout in the trend",
                "EX1": "EXPIRY DAY: first 20-min 0.5% burst after 11:00, same-day ATM, -50% / +100%",
                "SC5": "Finest 'MACD' (1-min 12/26/9 cross)"}

    @app.route("/api/scalp")
    def scalp_api():
        st = state().get_json()
        try:
            con = db(); t = pd.read_sql("SELECT strategy, idx, itm_pnl, itm_rs, status FROM trades WHERE strategy LIKE 'SC%'", con); con.close()
        except Exception:
            t = pd.DataFrame()
        res = []
        for sid, note in SCALP_BT.items():
            x = t[(t.strategy == sid) & (t.status == "closed")] if len(t) else t
            res.append({"strategy": sid, "trades": int(len(x)), "win": _num((x.itm_rs > 0).mean() * 100, 1) if len(x) else None,
                        "avg_pnl": _num(x.itm_pnl.mean(), 1) if len(x) else None, "avg_rs": _num(x.itm_rs.mean(), 0) if len(x) else None,
                        "total_rs": _num(x.itm_rs.sum(), 0) if len(x) else None, "backtest": note,
                        "real": {k: REAL["scalp"].get(f"{sid}|{k}") for k in ("NIFTY", "SENSEX")}})
        return jsonify({"now": st["now"], "trades": st.get("scalp_trades", []), "messages": st.get("scalp_messages", []), "results": res,
                        "real_note": REAL.get("note"), "real_stamp": REAL.get("stamp"),
                        "indices": st["indices"]})

    # ---------------------------------------------------------------- automatic orders
    def _book(name):
        if engine is None: return None
        return getattr(engine, "auto_index" if name == "index" else "auto", None)

    @app.route("/api/auto")
    def auto_api():
        from .autotrade import DEFAULTS, INDEX_DEFAULTS
        from .strategies import load_all
        bk = "index" if request.args.get("book") == "index" else "scalp"
        a = _book(bk)
        st_all = config.load_settings()
        cfg = {**DEFAULTS, **(INDEX_DEFAULTS if bk == "index" else {}), **(st_all.get("auto_index" if bk == "index" else "auto") or {})}
        if bk == "index": cfg["static_ip"] = (st_all.get("auto") or {}).get("static_ip", "")
        st = a.status() if a is not None else {"mode": cfg["mode"], "halted": None, "strategies": cfg["strategies"],
                                              "indices": cfg["indices"], "max_daily_loss": cfg["max_daily_loss"],
                                              "max_trades": cfg["max_trades"], "entries": 0, "realised": 0, "static_ip": cfg["static_ip"],
                                              "ip_now": None, "open": [], "engine": False}
        st["saved"] = {k: cfg[k] for k in ("mode", "static_ip", "max_daily_loss", "max_trades", "strategies", "max_premium_per_lot", "manual_lots", "lots", "leg")}
        from .strategies.base import SCALP_EXIT_DEFAULT
        st["saved"]["scalp_exit"] = {**SCALP_EXIT_DEFAULT, **(cfg.get("scalp_exit") or {})}
        st["saved"]["index_exit"] = {**INDEX_DEFAULTS["index_exit"], **(cfg.get("index_exit") or {})}
        st["saved"]["capital"] = {**DEFAULTS["capital"], **(cfg.get("capital") or {})}
        st["book"] = bk
        try:                                                 # tick-box list for "Strategies (auto orders)"
            cur = engine.strategies if engine is not None else load_all(st_all)
        except Exception:
            cur = strategies
        ch = [{"id": x.id, "title": x.title, "tiers": dict(x.tiers)} for x in cur
              if (getattr(x, "section", "index") == "scalp") == (bk == "scalp")]
        if bk == "index": ch.append({"id": "CF", "title": "CF Confluence (2+ of N1/N4/N9/N2R/A5, or A1/N8)", "tiers": {"NIFTY": "paper"}})
        st["choices"] = sorted(ch, key=lambda c: (c["id"] != "CF", c["id"]))
        day = config.now_ist().strftime("%Y-%m-%d")
        try:
            con = db()
            try:
                con.execute("ALTER TABLE auto_positions ADD COLUMN book TEXT")
            except Exception:
                pass
            pos = pd.read_sql("SELECT * FROM auto_positions WHERE day=? AND COALESCE(book,'scalp')=? ORDER BY id", con, params=(day, bk))
            orders = pd.read_sql("SELECT o.* FROM auto_orders o LEFT JOIN auto_positions p ON p.id=o.pos_id WHERE substr(o.ts,1,10)=? "
                                 "AND COALESCE(p.book,'scalp')=? ORDER BY o.ts DESC LIMIT 60", con, params=(day, bk))
            allp = pd.read_sql("SELECT mode, pnl_rs, day FROM auto_positions WHERE status='closed' AND COALESCE(book,'scalp')=?", con, params=(bk,))
            con.close()
        except Exception:
            pos = orders = allp = pd.DataFrame()
        st["positions"] = pos.astype(object).where(pd.notna(pos), None).to_dict("records") if len(pos) else []
        st["orders"] = orders.astype(object).where(pd.notna(orders), None).to_dict("records") if len(orders) else []
        st["totals"] = [{"mode": m, "trades": int(len(x)), "won": int((x.pnl_rs > 0).sum()), "rs": round(float(x.pnl_rs.sum()), 0),
                         "first": str(x.day.min()), "last": str(x.day.max()), "today": int((x.day == day).sum())}
                        for m, x in allp.groupby("mode")] if len(allp) else []
        return jsonify(st)

    @app.route("/api/order/take", methods=["POST"])
    def order_take():
        if engine is None: return jsonify({"ok": False, "msg": "The live engine is not running."})
        b = request.get_json(force=True)
        t = next((x for x in engine.trades if x.id == int(b.get("trade_id", -1))), None)
        if t is None: return jsonify({"ok": False, "msg": "Alert not found."})
        a = engine.book_for(t)
        if a is None: return jsonify({"ok": False, "msg": "Automatic orders are not running."})
        if t.tier != "live": return jsonify({"ok": False, "msg": "Order buttons are only for real alerts."})
        ok, msg = a.manual_take(t, str(b.get("leg", "")), engine.clock())
        return jsonify({"ok": ok, "msg": msg})

    @app.route("/api/order/close", methods=["POST"])
    def order_close():
        books = [x for x in (_book("index"), _book("scalp")) if x is not None]
        if not books: return jsonify({"ok": False, "msg": "The live engine is not running."})
        b = request.get_json(force=True)
        if b.get("all"):
            n = sum(x.manual_close_all() for x in books); return jsonify({"ok": True, "msg": f"Closing {n} order(s)."})
        pid = int(b.get("id", -1))
        a = next((x for x in books if any(p.id == pid for p in x.positions)), books[0])
        ok, msg = a.manual_close(pid)
        return jsonify({"ok": ok, "msg": msg})

    @app.route("/api/auto/resume", methods=["POST"])
    def auto_resume():
        a = _book((request.get_json(silent=True) or {}).get("book", "index"))
        if a is None: return jsonify({"ok": False, "msg": "The live engine is not running."})
        ok, msg = a.resume()
        return jsonify({"ok": ok, "msg": msg})

    @app.route("/api/version")
    def version():
        """Changes when the app restarts or its page is updated - open tabs reload themselves."""
        page = os.path.join(os.path.dirname(__file__), "static", "index.html")
        return jsonify({"v": f"{STARTED}-{int(os.path.getmtime(page))}"})

    @app.route("/api/auto/stop", methods=["POST"])
    def auto_stop():
        a = _book((request.get_json(silent=True) or {}).get("book", "scalp"))
        if a is None: return jsonify({"ok": False, "msg": "the live engine is not running"})
        return jsonify({"ok": True, "msg": a.kill()})

    @app.route("/api/auto/settings", methods=["POST"])
    def auto_settings():
        b = request.get_json(force=True); out = {}
        bk = "index" if b.get("book") == "index" else "scalp"; key = "auto_index" if bk == "index" else "auto"
        if b.get("mode") in ("off", "shadow", "live"): out["mode"] = b["mode"]
        if "static_ip" in b and bk == "scalp": out["static_ip"] = str(b["static_ip"]).strip()
        if b.get("leg") in ("ATM", "ITM"): out["leg"] = b["leg"]
        for ek, nm in (("scalp_exit", "Scalp exits"), ("index_exit", "Index exits")):
            if not isinstance(b.get(ek), dict) or (ek == "scalp_exit") != (bk == "scalp"): continue
            se = b[ek]
            try:
                stop, m, s_ = float(se["stop"]), float(se["min_lock"]), float(se["lock_step"])
            except (KeyError, TypeError, ValueError):
                return jsonify({"ok": False, "msg": f"{nm}: enter numbers for stop, minimum lock and raise-every."})
            if not (1 <= stop <= 90 and 0.5 <= m <= 100 and 0.5 <= s_ <= 100):
                return jsonify({"ok": False, "msg": f"{nm}: stop 1-90%, minimum lock 0.5-100%, raise every 0.5-100%."})
            out[ek] = {"on": bool(se.get("on", True)), "stop": stop, "min_lock": m, "lock_step": s_}
        for k in ("max_daily_loss", "max_trades", "max_premium_per_lot"):
            if k in b: out[k] = float(b[k]) if k != "max_trades" else int(b[k])
        if "manual_lots" in b: out["manual_lots"] = max(1, min(int(b["manual_lots"]), 10))
        if "lots" in b: out["lots"] = max(1, min(int(b["lots"]), 10))
        if "strategies" in b: out["strategies"] = [x.strip().upper() for x in str(b["strategies"]).split(",") if x.strip()]
        if isinstance(b.get("capital"), dict):                # 29-Dec: capital test (shadow) for this book
            from .autotrade import DEFAULTS as _D
            from datetime import date as _date
            cb = b["capital"]; prev = {**_D["capital"], **((config.load_settings().get(key) or {}).get("capital") or {})}
            try:
                start = float(cb.get("start")); f_, t_ = str(cb.get("from")), str(cb.get("to"))
                _date.fromisoformat(f_); _date.fromisoformat(t_)
                ln, ls = int(cb.get("lots_nifty")), int(cb.get("lots_sensex"))
            except (TypeError, ValueError):
                return jsonify({"ok": False, "msg": "Capital test: enter the start amount, from / to dates (YYYY-MM-DD) and lots."})
            if not (1000 <= start <= 10_000_000) or f_ > t_ or not (1 <= ln <= 10 and 1 <= ls <= 10):
                return jsonify({"ok": False, "msg": "Capital test: start ₹1,000-1,00,00,000, from on/before to, lots 1-10."})
            out["capital"] = {"on": bool(cb.get("on")), "start": start, "from": f_, "to": t_, "lots": {"NIFTY": ln, "SENSEX": ls},
                              "stopped": None if cb.get("reset") else prev.get("stopped")}
        a = _book(bk)
        if a is not None:
            ok, msg = a.apply(out)
            if not ok and "mode" in out and a.mode != out["mode"]:
                out.pop("mode")                              # keep the running mode in the saved settings too
            save_settings({key: out})
            return jsonify({"ok": ok, "msg": msg})
        save_settings({key: out})
        return jsonify({"ok": True, "msg": "Saved. The live engine isn't running - it will use these settings at its next start."})

    @app.route("/api/stocks")
    def stocks_api():
        now = config.now_ist()
        se = getattr(engine, "stocks", None) if engine is not None else None
        out = {"now": now.strftime("%d-%b-%Y %H:%M:%S"), "engine": se is not None and se.ready, "messages": [], "results": [], "trades": [],
               "movers": [], "breadth": None, "budget": None}
        if se is not None and se.ready:
            out.update(se.snapshot(now))
            out["messages"] = [{"time": f"{m[0]:%H:%M:%S}", "kind": m[1], "text": m[2], "live": m[3]}
                               for m in engine.messages[-300:] if str(m[1]).startswith("stock")][-60:][::-1]
        try:
            con = db(); t = pd.read_sql("SELECT * FROM stock_trades WHERE exit IS NOT NULL", con); con.close()
        except Exception:
            t = pd.DataFrame()
        res = []
        if len(t):
            for (sid, leg), x in t.groupby(["strategy", "leg"]):
                res.append({"strategy": sid, "leg": leg, "tier": x.tier.iloc[-1], "trades": int(len(x)), "win": _num((x.rs > 0).mean() * 100, 1),
                            "avg_pnl": _num(x.pnl.mean(), 1), "avg_rs": _num(x.rs.mean(), 0), "total_rs": _num(x.rs.sum(), 0)})
        for sid, note in STOCK_BT.items():
            if not any(r["strategy"] == sid for r in res):
                res.append({"strategy": sid, "leg": "-", "tier": "", "trades": 0})
        for r in res: r["backtest"] = STOCK_BT.get(r["strategy"], "")
        out["results"] = res
        return jsonify(out)

    @app.route("/api/budget")
    def budget_api():
        try:
            con = db(); t = pd.read_sql("SELECT * FROM budget WHERE exit IS NOT NULL AND label != 'ATM-ref' ORDER BY day DESC, trade_id DESC", con); con.close()
        except Exception:
            t = pd.DataFrame()
        if len(t) == 0:
            return jsonify({"summary": [], "rows": []})
        summ = [{"label": lab, "trades": int(len(x)), "win": _num((x.rs > 0).mean() * 100, 1), "avg_pnl": _num(x.pnl.mean(), 1),
                 "avg_rs": _num(x.rs.mean(), 0), "total_rs": _num(x.rs.sum(), 0), "avg_cost": _num((x.entry * x.lot).mean(), 0)} for lab, x in t.groupby("label")]
        rows = [{k: (None if (isinstance(v, float) and not np.isfinite(v)) else v) for k, v in r.items()} for r in t.head(100).to_dict("records")]
        return jsonify({"summary": summ, "rows": rows})

    def _exit_text(s, sym):
        """The exit that alerts of this strategy follow NOW (your settings where they apply, else the strategy's own)."""
        from .autotrade import INDEX_DEFAULTS
        from .strategies.base import SCALP_EXIT_DEFAULT
        st_ = config.load_settings()
        if getattr(s, "section", "index") == "scalp":
            c = {**SCALP_EXIT_DEFAULT, **((st_.get("auto") or {}).get("scalp_exit") or {})}
            from .strategies.base import uses_scalp_exit
            mine = c.get("on") and uses_scalp_exit(s)
        else:
            c = {**INDEX_DEFAULTS["index_exit"], **((st_.get("auto_index") or {}).get("index_exit") or {})}
            mine = bool(c.get("on"))
        if mine:
            return f"your settings: stop {c['stop']:g}%, lock +{c['min_lock']:g}% once crossed, raise every {c['lock_step']:g}%"
        stop, step, gap = s.exit_rule(sym)
        if getattr(s, "exit_note", None): return s.exit_note
        if getattr(s, "premium_target", None): return f"stop {stop:g}%, target +{s.premium_target:g}%"
        if getattr(s, "trail_ladder", None): return f"stop {stop:g}%, ladder trail"
        return f"stop {stop:g}%, trail {step:g}/{gap:g}"

    @app.route("/api/strategies")
    def strategies_api():
        bt, stamp = latest_backtest()
        fwd = pd.DataFrame()
        con = db()
        try:
            fwd = pd.read_sql("SELECT strategy, idx, tier, itm_pnl, itm_rs FROM trades WHERE status='closed'", con)
        except Exception:
            pass
        con.close()
        rows = []
        ndays = bt.date.nunique() if bt is not None else 1
        for s in strategies:
            for sym in s.indices:
                r = {"id": s.id, "name": s.name, "source": s.source, "index": sym, "tier": s.tier(sym), "section": getattr(s, "section", "index"),
                     "exit": _exit_text(s, sym), "doc": (s.__doc__ or "").strip(),
                     "real": REAL["scalp" if getattr(s, "section", "index") == "scalp" else "index"].get(f"{s.id}|{sym}")}
                if bt is not None:
                    b = bt[(bt.strategy == s.id) & (bt["index"] == sym)]
                    if len(b):
                        yr = b.groupby(b.date.str[:4]).rs.sum()
                        r.update(bt_trades=len(b), bt_win=_num((b.rs > 0).mean() * 100, 1), bt_avg=_num(b.rs.mean(), 0),
                                 bt_years=f"{int((yr > 0).sum())}/{len(yr)}", bt_per_day=_num(len(b) / max(1, ndays), 2))
                f = fwd[(fwd.strategy == s.id) & (fwd.idx == sym)] if len(fwd) else fwd
                if len(f):
                    win = (f.itm_pnl > 0).mean() * 100
                    r.update(fw_trades=len(f), fw_win=_num(win, 1), fw_avg=_num(f.itm_pnl.mean(), 1), fw_rs=_num(f.itm_rs.sum(), 0))
                    if r["tier"] == "paper":
                        r["promote"] = bool(len(f) >= PROMOTE["trades"] and win >= PROMOTE["win"] and f.itm_rs.mean() > 0)
                rows.append(r)
        return jsonify({"rows": rows, "backtest_stamp": stamp, "promote_rule": PROMOTE, "real_note": REAL.get("note"), "real_stamp": REAL.get("stamp")})

    @app.route("/api/strategies/<sid>", methods=["POST"])
    def set_tier(sid):
        body = request.get_json(force=True)
        sym, tier = body.get("index"), body.get("tier")
        if tier not in ("live", "paper"):
            return jsonify({"ok": False, "error": "tier must be live or paper"}), 400
        for s in strategies:
            if s.id == sid and sym in s.indices:
                s.tiers = {**s.tiers, sym: tier}
                save_settings({"strategies": {sid: {"tiers": {sym: tier}}}})
                return jsonify({"ok": True})
        return jsonify({"ok": False, "error": "unknown strategy"}), 404

    # ---------------------------------------------------------------- Chart
    @app.route("/api/chart")
    def chart():
        sym = request.args.get("sym", "NIFTY"); tf = int(request.args.get("tf", 5)); ndays = int(request.args.get("days", 2))
        df = m1(sym)
        if df is None or len(df) == 0: return jsonify({"candles": []})
        b = closed_only(candles(df, tf), tf, config.now_ist())
        o, h, l, c = (b[k].to_numpy(float) for k in "ohlc")
        e9, e20 = I.ema(c, 9), I.ema(c, 20); up, st = I.supertrend(h, l, c, 10, 3.0); r = I.rsi(c, 14)
        tp = (df.h + df.l + df.c) / 3; day = df.index.normalize()
        vw = (tp.groupby(day).cumsum() / tp.groupby(day).cumcount().add(1))
        vwb = vw.reindex(b.index + pd.Timedelta(minutes=tf - 1), method="ffill").to_numpy()
        days = b.index.normalize().unique()[-ndays:]
        keep = np.isin(b.index.normalize(), days)
        ts = ((b.index[keep] - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)).tolist()   # IST clock shown as-is
        idx = np.flatnonzero(keep)
        out = {"candles": [{"time": t, "open": _num(o[i]), "high": _num(h[i]), "low": _num(l[i]), "close": _num(c[i])} for t, i in zip(ts, idx)],
               "ema9": [{"time": t, "value": _num(e9[i])} for t, i in zip(ts, idx)],
               "ema20": [{"time": t, "value": _num(e20[i])} for t, i in zip(ts, idx)],
               "vwap": [{"time": t, "value": _num(vwb[i])} for t, i in zip(ts, idx) if np.isfinite(vwb[i])],
               "st": [{"time": t, "value": _num(st[i]), "color": "#16a34a" if up[i] else "#dc2626"} for t, i in zip(ts, idx)],
               "rsi": [{"time": t, "value": _num(r[i])} for t, i in zip(ts, idx)], "markers": []}
        if engine is not None:
            for t in engine.trades:
                if t.index != sym or t.tier == "confirm": continue
                ent = ((pd.Timestamp(t.signal_time.replace(tzinfo=None)).floor(f"{tf}min") - pd.Timedelta(minutes=tf)) - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)
                out["markers"].append({"time": int(ent), "position": "belowBar" if t.direction > 0 else "aboveBar",
                                       "color": "#16a34a" if t.direction > 0 else "#dc2626", "shape": "arrowUp" if t.direction > 0 else "arrowDown",
                                       "text": f"{t.strategy.id}{'' if t.tier == 'live' else ' (paper)'}"})
            out["markers"].sort(key=lambda m: m["time"])
        return jsonify(out)

    # ---------------------------------------------------------------- Backtest
    def run_bt(years, ids):
        try:
            bt_state.update(status="running", error=None, result=None)
            now = config.now_ist().replace(tzinfo=None)
            start = now - timedelta(days=int(365 * years) + 40)
            data = {s: store.load(s, start) for s in list(config.INDICES) + ["VIX"]}
            if len(data["NIFTY"]) == 0:
                raise RuntimeError("No history stored yet - run Backtest-All.bat once to download it.")
            F = {n: Frame(n, data[n], data["VIX"]) for n in config.INDICES}
            F["NIFTY"].other, F["SENSEX"].other = F["SENSEX"], F["NIFTY"]
            from .strategies import load_all
            rows, trades = [], []
            for s in load_all(config.load_settings()):
                if ids and s.id not in ids: continue
                for n in s.indices:
                    t = BT.run(s, F[n]); trades.append(t)
                    rows.append({"id": s.id, "name": s.name, "index": n, "tier": s.tier(n),
                                 **{k: (_num(v, 1) if not isinstance(v, str) else v) for k, v in BT.summary(t, len(F[n].days)).items()}})
            T = pd.concat(trades) if trades else pd.DataFrame()
            bt_state["trades"] = T
            bt_state.update(status="done", result={"rows": rows, "period": f"{F['NIFTY'].days[0]:%d-%b-%Y} to {F['NIFTY'].days[-1]:%d-%b-%Y}"})
        except Exception as ex:
            bt_state.update(status="error", error=f"{ex}")
            traceback.print_exc()

    @app.route("/api/backtest", methods=["GET", "POST"])
    def backtest_api():
        if request.method == "POST":
            if bt_state["status"] == "running":
                return jsonify({"ok": False, "error": "already running"})
            body = request.get_json(force=True)
            threading.Thread(target=run_bt, args=(float(body.get("years", 2)), body.get("ids") or []), daemon=True).start()
            return jsonify({"ok": True})
        return jsonify({k: v for k, v in bt_state.items() if k != "trades"})

    @app.route("/api/backtest/trades")
    def backtest_trades():
        T = bt_state.get("trades")
        if T is None or len(T) == 0: return jsonify([])
        sid, sym = request.args.get("id"), request.args.get("index")
        t = T[(T.strategy == sid) & (T["index"] == sym)].tail(200)
        hm = lambda k: f"{9 + (15 + int(k)) // 60:02d}:{(15 + int(k)) % 60:02d}"
        return jsonify([{"date": r.date, "time": hm(r.entry_k), "side": "CALL" if r.direction > 0 else "PUT", "exit": hm(r.exit_k),
                         "why": r.why, "ret": _num(r.ret, 1), "rs": _num(r.rs, 0)} for r in t.itertuples()][::-1])

    # ---------------------------------------------------------------- Settings
    @app.route("/api/settings", methods=["GET", "POST"])
    def settings_api():
        if request.method == "POST":
            body = request.get_json(force=True)
            eng = {}
            if "max_stopouts_per_day" in body: eng["max_stopouts_per_day"] = int(body["max_stopouts_per_day"])
            if "max_spread_pct" in body: eng["max_spread_pct"] = float(body["max_spread_pct"])
            st = {}
            if "stock_budget" in body: st["budget_per_lot"] = float(body["stock_budget"])
            if "stock_runner" in body: st["runner"] = bool(body["stock_runner"])
            extra = {}
            if body.get("ticker_mode") in ("off", "compare", "on"): extra["ticker"] = {"mode": body["ticker_mode"]}
            save_settings({"engine": eng, **({"stocks": st} if st else {}), **extra})
            se = getattr(engine, "stocks", None) if engine is not None else None
            if se is not None: se.cfg.update(st)
            if engine is not None:
                engine.max_stopouts = eng.get("max_stopouts_per_day", engine.max_stopouts)
                engine.max_spread = eng.get("max_spread_pct", engine.max_spread)
            return jsonify({"ok": True})
        allset = config.load_settings(); s = allset.get("engine", {}); stc = allset.get("stocks", {})
        from .telegram import Telegram
        return jsonify({"max_stopouts_per_day": s.get("max_stopouts_per_day", 0), "max_spread_pct": s.get("max_spread_pct", 5.0),
                        "stock_budget": stc.get("budget_per_lot", 20000), "stock_runner": stc.get("runner", True),
                        "telegram": Telegram().ready, "data_folder": config.ROOT,
                        "ticker_mode": allset.get("ticker", {}).get("mode", "compare"),
                        "ticker_now": (engine.ticker_summary() if engine is not None and hasattr(engine, "ticker_summary") else None)})

    @app.route("/api/telegram/test", methods=["POST"])
    def tg_test():
        from .telegram import Telegram
        ok = Telegram().send("🔔 Test message from the IndexSignals dashboard.")
        return jsonify({"ok": ok})

    return app


def serve(app, port=8765):
    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False, threaded=True)
