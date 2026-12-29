"""Automatic orders for chosen alerts (first test: scalps SC1/SC2, NIFTY, 1 lot).

Modes (settings.json -> "auto": {"mode": ...}):
  off     nothing happens
  shadow  the full order logic runs against a simulated exchange fed with live prices - nothing is sent to Kite.
          Shows on the dashboard what would have been bought, where the stop sits, every stop move and the exit.
  live    real orders through Kite Connect (needs the static IP registered in the Kite developer console and
          written in settings "auto.static_ip"; the app checks it before every entry).

One trade, step by step (the same code in all modes):
  1. alert from an allowed strategy -> safety checks -> BUY LIMIT at the ask (+ small buffer), product MIS
  2. not filled in `entry_wait_s` -> one re-price to the new ask -> still not filled: cancel ("missed")
  3. filled -> at once a SELL stop-loss-limit order at the exchange (stop -X% from the fill; limit a little below)
  4. trailing: when profit reaches +step%, the exchange stop is moved up (modify); before the broker's
     25-modifications-per-order cap the stop order is cancelled and placed again
  5. target / strategy exit / 15:15 / kill switch: cancel the stop -> SELL LIMIT at the bid -> re-price ->
     last resort a MARKET order with market protection. If the stop fills meanwhile, that is the exit.
  6. any rejection or unknown state: no new trades today ("halted"); an open position is still closed safely.
Hard limits (scalp auto trades): 1 lot, one position at a time, daily loss limit, trades per day, max premium per lot.

Manual orders ("Take order" button on each option line of a real index alert): same order handling, several positions
at once, lots from settings (default 1), trail = the alert's tested rule from your own buy price (budget lines: their own
rule), closed also by the alert's index stop / strategy exit / 15:15, or by "Close order". A rejection (e.g. funds) is only
reported - it does not stop anything else.
"""
import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass, field

import requests

from . import config
from .kite import KiteError
from .strategies.base import trail_level

TICK = 0.05
DEFAULTS = {
    "mode": "shadow",                 # off | shadow | live
    "strategies": ["SC1", "SC2"],
    "indices": ["NIFTY", "SENSEX"],
    "leg": "ATM",                     # which strike of the alert to trade
    "lots": 1,                        # lots per auto trade (1-10, set on the dashboard)
    "scalp_exit": {"on": True, "stop": 20, "min_lock": 5, "lock_step": 5},   # your exits for LIVE scalp trades (alerts + orders)
    "max_daily_loss": 2000,           # rupees, realised; then no new trades today
    "max_trades": 6,                  # entries per day
    "max_premium_per_lot": 15000,     # rupees (price x lot size)
    "entry_buffer_pct": 0.0,          # buy limit = ask + this % (04-Dec: +0.5% bought 1.3% above the paper price -> missed +5%)
    "target_from_signal": True,       # a +X% target counts from the signal price (where the paper trade buys), never below fill +2.5%
    "target_min_pct": 2.5,
    "entry_wait_s": 10,
    "exit_wait_s": 6,
    "sl_limit_buffer_pct": 5.0,       # stop-loss limit price this % below its trigger
    "market_protection": 10,          # % (only for the last-resort MARKET exit)
    "static_ip": "",                  # IP(s) registered in the Kite developer console, comma separated - up to 2 (live mode only)
    "telegram_live": True,            # live mode: every order step also to Telegram
    "manual_lots": 1,                 # lots per "Take order" click (index alerts)
    "manual_trail": [5, 2],           # your orders: at +5% move the stop to +3%, then every +5% (5 yrs: 76% won, ~22 min hold)
    "auto_trail": [5, 2],             # scalp auto-trades: same trail, never tighter (04-Dec: SC4's 4/2 sold at +2% before a +8% run)
    # 29-Dec (user): CAPITAL TEST - each book runs on its own virtual capital in SHADOW mode between "from" and "to".
    # Every closed shadow auto trade changes the balance; orders are sized from it: the set lots per index (NIFTY 2,
    # SENSEX 4), fewer if the balance can't pay for them; if it can't pay for 1 lot the test stops (Telegram).
    "capital": {"on": False, "start": 25000, "from": "2027-01-01", "to": "2027-01-31", "lots": {"NIFTY": 2, "SENSEX": 4}, "stopped": None},
    "manual_warn_move_pct": 10,       # dashboard asks again when the option moved this much since the alert
}
# 13-Dec: a second, separate book for INDEX strategies (settings "auto_index"), with its own mode, strategies, lots and limits.
# It shares the scalp book's registered static IP(s). Its trades follow the index stop / lock settings ("index_exit").
INDEX_DEFAULTS = {
    "mode": "shadow",
    "strategies": [],
    "leg": "ITM",                     # index alerts: the ITM line (as in the 5-year tests); SENSEX alerts have one ₹180–250 line
    "max_daily_loss": 3000,
    "max_trades": 3,
    "index_exit": {"on": True, "stop": 20, "min_lock": 5, "lock_step": 5},   # ALL index trades (live + paper + orders)
}
ACTIVE = ("ENTRY", "CANCEL_ENTRY", "OPEN", "EXITING")
MAX_MODS = 20                          # broker cap is 25 per order; renew the stop order before reaching it


def trade_exits(t):
    """(ladder, target) in force for an alert: the trade's own (strategy's, or your live-scalp settings)."""
    if hasattr(t, "own_exit"): return t.ladder, t.target
    return getattr(t.strategy, "trail_ladder", None), getattr(t.strategy, "premium_target", None)


def rnd(x, up=False):
    n = x / TICK
    n = int(n) + (1 if up and n - int(n) > 1e-9 else 0)
    return round(max(n, 1) * TICK, 2)


# ---------------------------------------------------------------- brokers
class KiteBroker:
    live = True

    def __init__(self, kite):
        self.kite = kite

    def place(self, **p): return self.kite.place_order("regular", **p)
    def modify(self, oid, **p): return self.kite.modify_order(oid, "regular", **p)
    def cancel(self, oid): return self.kite.cancel_order(oid, "regular")
    def orders(self): return {o["order_id"]: o for o in self.kite.orders()}
    def positions(self): return self.kite.positions().get("net", [])

    def funds(self):
        """Money free for a new F&O order right now (Kite 'net' equity margin)."""
        m = self.kite.margins("equity")
        return float(m.get("net") if m.get("net") is not None else (m.get("available") or {}).get("live_balance") or 0)


class SimBroker:
    """Simulated exchange on live (or replayed) last prices. Mimics Kite's order fields and statuses.
    Used by shadow mode and by the tests (which can inject rejections, network errors and partial fills)."""
    live = False

    def __init__(self, price_fn):
        self.price = price_fn
        self.book = {}
        self.n = 0
        self.fail_next = {}            # tests: {"place"|"modify"|"cancel": KiteError}
        self.partial_next = None       # tests: fill only this many on the next fill

    def _fail(self, op):
        ex = self.fail_next.pop(op, None)
        if ex: raise ex

    def place(self, **p):
        self._fail("place")
        self.n += 1; oid = f"SIM{self.n}"
        o = {"order_id": oid, "status": "TRIGGER PENDING" if p["order_type"] in ("SL", "SL-M") else "OPEN",
             "filled_quantity": 0, "average_price": 0.0, "modifications": 0, "status_message": None, **p}
        if self.partial_next: o["_cap"], self.partial_next = self.partial_next, None
        self.book[oid] = o
        self._match(o)
        return oid

    def modify(self, oid, **p):
        self._fail("modify")
        o = self.book[oid]
        if o["status"] not in ("OPEN", "TRIGGER PENDING"):
            raise KiteError(400, "InputException", f"order {oid} is {o['status']}")
        if o["modifications"] >= 25:
            raise KiteError(400, "InputException", "maximum allowed order modifications exceeded")
        o.update({k: v for k, v in p.items() if v is not None}); o["modifications"] += 1
        self._match(o)
        return oid

    def cancel(self, oid):
        self._fail("cancel")
        o = self.book[oid]
        if o["status"] not in ("OPEN", "TRIGGER PENDING"):
            raise KiteError(400, "InputException", f"order {oid} is {o['status']}")
        o["status"] = "CANCELLED"
        return oid

    def _match(self, o):
        ltp = self.price(f"{o['exchange']}:{o['tradingsymbol']}")
        if not ltp: return
        sell = o["transaction_type"] == "SELL"
        if o["status"] == "TRIGGER PENDING" and (ltp <= o["trigger_price"] if sell else ltp >= o["trigger_price"]):
            o["status"] = "OPEN"                       # stop triggered: now a limit order at o['price']
            if o["order_type"] == "SL-M": o["order_type"] = "MARKET"
        if o["status"] != "OPEN": return
        if o["order_type"] == "MARKET" or (ltp >= o["price"] if sell else ltp <= o["price"]):
            q = min(o["quantity"], o.get("_cap") or o["quantity"]) - o["filled_quantity"]
            if q <= 0: return
            px = ltp if o["order_type"] == "MARKET" else (max(ltp, o["price"]) if sell else min(ltp, o["price"]))
            tot = o["average_price"] * o["filled_quantity"] + px * q
            o["filled_quantity"] += q; o["average_price"] = round(tot / o["filled_quantity"], 2)
            if o["filled_quantity"] >= o["quantity"]: o["status"] = "COMPLETE"

    def orders(self):
        for o in self.book.values(): self._match(o)
        return {k: dict(v) for k, v in self.book.items()}

    def positions(self):
        return []


# ---------------------------------------------------------------- one auto trade
@dataclass
class Position:
    id: int
    trade_id: int
    strategy: str
    index: str
    symbol: str                 # NFO:NIFTY26D0825650CE
    qty: int
    stop: float
    step: float
    gap: float
    target: float = None
    state: str = "ENTRY"
    buy_id: str = None
    buy_tries: int = 0
    t_state: float = 0.0        # time.time() when the current step started
    fill: float = 0.0
    filled: int = 0
    sl_id: str = None
    sl_mods: int = 0
    sl_trigger: float = None
    level: float = None
    best: float = -1e9
    exit_reason: str = ""
    exit_id: str = None
    exit_tries: int = 0
    exit_price: float = 0.0
    sl_cancel_sent: bool = False
    t_trig: float = 0.0
    mod_fail: int = 0
    sig_ref: float = 0.0        # option price at the signal (the paper trade's buy price)
    target_px: float = None     # exit price for a +X% target
    source: str = "auto"        # auto (scalp rule) | manual (Take order button)
    ladder: tuple = None        # scalp trail ladder (same as the paper alert)
    leg: str = ""               # ATM / ITM / B:₹100–150 ...
    errors: int = 0
    log: list = field(default_factory=list)

    @property
    def exchange(self): return self.symbol.split(":")[0]

    @property
    def tsym(self): return self.symbol.split(":")[1]


class AutoTrader:
    def __init__(self, settings, clock, notify, price_fn, quote_fn, broker=None, db_path=None, kite=None, book="scalp", ip_source=None):
        self.book = "index" if book == "index" else "scalp"
        self.key = "auto_index" if self.book == "index" else "auto"
        self.ip_source = ip_source                          # index book: the scalp book's registered IP(s)
        cfg = {**DEFAULTS, **(INDEX_DEFAULTS if self.book == "index" else {}), **(settings.get(self.key) or {})}
        if self.book == "index" and not cfg.get("static_ip"):
            cfg["static_ip"] = (settings.get("auto") or {}).get("static_ip", "")
        cfg["lots"] = max(1, min(int(cfg.get("lots") or 1), 10))
        self.cfg = cfg
        self.mode = cfg["mode"] if cfg["mode"] in ("off", "shadow", "live") else "off"
        self.clock, self.notify_fn, self.price, self.quote = clock, notify, price_fn, quote_fn
        if self.mode == "live" and cfg.get("live_day") != clock().strftime("%Y-%m-%d"):
            self.mode = "shadow"                  # 14-Dec: LIVE lasts one day - each morning you switch it on yourself
            self._persist({"mode": "shadow"})
            print(f"[auto {self.book}] LIVE was switched on for an earlier day - starting in SHADOW (switch to LIVE on the dashboard).")
        self.db = db_path or config.DB_PATH
        self.halted = None
        self.kill_requested = False
        self.positions = []
        self._ip = (0.0, None)
        self.lock = threading.RLock()
        self.kite = kite
        if broker is not None:
            self.broker = broker
        elif self.mode == "live" and kite is not None:
            self.broker = KiteBroker(kite)
        else:
            self.broker = SimBroker(price_fn)
        if self.mode == "live" and not self.broker.live:
            self.mode = "shadow"
        self._init_db()
        if not self.broker.live: self._close_shadow_orphans()
        self.realised = self._today_sum("pnl_rs")              # scalp auto trades only (daily loss limit)
        self.realised_manual = self._today_sum("pnl_rs", "manual")
        self.entries = self._today_count()
        if self.mode == "live":
            if not self.allowed_ips():
                self.halted = "static IP not set in Settings (auto.static_ip) - live orders are blocked"
            elif self.book == "scalp":            # one book takes over left-over positions after a restart
                self._recover()

    def _persist(self, patch):
        """Write this book's settings to settings.json (merge), e.g. the mode going back to SHADOW."""
        try:
            path = config.SETTINGS_PATH; data = {}
            if os.path.exists(path):
                with open(path, encoding="utf-8-sig") as f: data = json.load(f)
            data.setdefault(self.key, {}).update(patch)
            with open(path, "w", encoding="utf-8") as f: json.dump(data, f, indent=2)
        except Exception as ex:
            print(f"[auto {self.book}] could not save settings: {ex}")

    def back_to_shadow(self, why="market closed"):
        """After the close (or at the next start) LIVE goes back to SHADOW; a real open position keeps it LIVE."""
        with self.lock:
            if self.mode != "live" or self.active(): return False
            self.mode = "shadow"; self.broker = SimBroker(self.price)
            self.realised = self._today_sum("pnl_rs"); self.realised_manual = self._today_sum("pnl_rs", "manual")
            self.entries = self._today_count()
        self._persist({"mode": "shadow"})
        nm = "Index" if self.book == "index" else "Scalp"
        self.notify_fn(f"🌙 {nm} auto-orders back to SHADOW ({why}). Switch to LIVE on the dashboard tomorrow morning if you want real orders.", True)
        return True

    # ------------------------------------------------------------ storage
    def _con(self): return sqlite3.connect(self.db, timeout=10)

    def _init_db(self):
        con = self._con()
        con.execute("""CREATE TABLE IF NOT EXISTS auto_positions (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, mode TEXT,
            trade_id INTEGER, strategy TEXT, idx TEXT, symbol TEXT, qty INTEGER, entry REAL, exit REAL, pnl_pct REAL, pnl_rs REAL,
            status TEXT, reason TEXT, entry_time TEXT, exit_time TEXT)""")
        con.execute("""CREATE TABLE IF NOT EXISTS auto_orders (ts TEXT, mode TEXT, pos_id INTEGER, action TEXT, order_id TEXT,
            detail TEXT)""")
        cols = {r[1] for r in con.execute("PRAGMA table_info(auto_positions)")}
        for c in ("source", "leg", "book"):
            if c not in cols: con.execute(f"ALTER TABLE auto_positions ADD COLUMN {c} TEXT")
        con.commit(); con.close()

    def _close_shadow_orphans(self):
        """29-Dec: SHADOW positions still 'open' in the database belong to an earlier copy of the app (simulated - nothing to
        sell). Today's are closed at the current price ('app restarted'), older ones without a price. Live positions are
        never touched here (_recover takes those over from Kite)."""
        try:
            con = self._con()
            rows = con.execute("SELECT id, day, symbol, qty, entry FROM auto_positions WHERE status='open' AND mode='shadow' "
                               "AND COALESCE(book,'scalp')=?", (self.book,)).fetchall()
            con.close()
        except Exception as ex:
            print(f"[auto {self.book}] orphan check failed: {ex}"); return
        now = self.clock(); today = now.strftime("%Y-%m-%d"); when = now.strftime("%H:%M:%S")
        for pid, day, sym, qty, entry in rows:
            px = None
            if day == today and entry:
                try: px = self.broker.price(sym)
                except Exception: px = None
            cols = dict(status="closed", exit_time=when)
            if px:
                cols.update(exit=px, pnl_pct=round((px / entry - 1) * 100, 2), pnl_rs=round((px - entry) * (qty or 0) - 60, 2),
                            reason="app restarted - closed at the restart price")
            else:
                cols.update(reason="app was stopped - no exit price")
            con = self._con()
            con.execute(f"UPDATE auto_positions SET {', '.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), pid))
            con.commit(); con.close()
        if rows: print(f"[auto {self.book}] closed {len(rows)} shadow position(s) left open by an earlier copy of the app")

    # ------------------------------------------------------------ capital test (29-Dec)
    def _cap(self):
        return {**DEFAULTS["capital"], **(self.cfg.get("capital") or {})}

    def capital_on(self, day=None):
        c = self._cap(); d = day or self._today()
        return bool(c.get("on")) and self.mode == "shadow" and str(c["from"]) <= d <= str(c["to"])

    def capital_state(self, light=False):
        """Balance = start + every CLOSED shadow auto trade of this book between from and to (the database is the record, so
        restarts never lose it). light=True: balance only (used for sizing each order)."""
        c = self._cap(); start = float(c.get("start") or 0)
        con = self._con()
        rows = con.execute("""SELECT id, day, entry_time, exit_time, strategy, idx, symbol, qty, entry, exit, pnl_rs, status, reason
            FROM auto_positions WHERE mode='shadow' AND COALESCE(source,'auto')='auto' AND COALESCE(book,'scalp')=? AND day BETWEEN ? AND ?
            AND status IN ('open','closed') ORDER BY id""", (self.book, str(c["from"]), str(c["to"]))).fetchall()
        con.close()
        closed = [r for r in rows if r[11] == "closed" and r[10] is not None]
        bal = start + sum(r[10] for r in closed)
        if light: return {"balance": round(bal, 2)}
        days, run, peak, mdd = [], start, start, 0.0
        trades = []
        for r in rows:
            if r[11] == "closed" and r[10] is not None:
                run += r[10]; peak = max(peak, run); mdd = max(mdd, peak - run)
            trades.append({"id": r[0], "day": r[1], "in": r[2], "out": r[3], "strategy": r[4], "index": r[5],
                           "symbol": (r[6] or "").split(":")[-1], "qty": r[7], "entry": r[8], "exit": r[9], "pnl_rs": r[10],
                           "status": r[11], "reason": r[12], "balance": round(run, 2) if r[11] == "closed" and r[10] is not None else None})
        by = {}
        for r in closed: by.setdefault(r[1], []).append(r[10])
        run = start
        for d in sorted(by):
            v = by[d]; run += sum(v)
            days.append({"day": d, "trades": len(v), "won": sum(1 for x in v if x > 0), "pnl": round(sum(v), 2), "balance": round(run, 2)})
        today = self._today()
        state = ("stopped" if c.get("stopped") else "not started" if today < str(c["from"]) else "ended" if today > str(c["to"])
                 else "running" if self.mode == "shadow" else f"paused - book is {self.mode.upper()} (counts SHADOW trades only)")
        unreal = sum(((self.price(p.symbol) or p.fill) - p.fill) * p.filled for p in self.active() if p.source == "auto" and p.fill) \
            if self.capital_on() else 0.0
        won = sum(1 for r in closed if r[10] > 0)
        return {"on": bool(c.get("on")), "start": start, "from": str(c["from"]), "to": str(c["to"]), "lots": c.get("lots") or {},
                "balance": round(bal, 2), "pnl": round(bal - start, 2), "ret_pct": round((bal - start) / start * 100, 2) if start else None,
                "trades": len(closed), "won": won, "max_drawdown": round(mdd, 2), "unrealised": round(unreal, 2),
                "stopped": c.get("stopped"), "state": state, "days": days, "list": trades}

    def _capital_stop(self, why):
        c = self._cap(); c["stopped"] = f"{self.clock():%d-%b %H:%M}: {why}"
        self.cfg["capital"] = c; self._persist({"capital": c})
        self.notify_fn(f"💼 CAPITAL TEST · {self.book.upper()} book STOPPED - {why}. No more {self.book} orders in this test "
                       f"(till {c['to']}). Balance stays on the dashboard.", True)

    def _capital_safe(self):
        try: return self.capital_state()
        except Exception as ex: return {"on": False, "error": str(ex)}

    def capital_day_report(self):
        """End of day Telegram line for the capital test (called from finish())."""
        if not self.capital_on(): return
        st = self.capital_state(); d = self._today(); td = next((x for x in st["days"] if x["day"] == d), None)
        today = f"today ₹{td['pnl']:+,.0f} ({td['trades']} trades, {td['won']} won)" if td else "no trades today"
        self.notify_fn(f"💼 Capital test · {self.book.upper()} · {self.clock():%d-%b}: {today} · balance ₹{st['balance']:,.0f} "
                       f"(start ₹{st['start']:,.0f}, {st['ret_pct']:+.1f}%) · max drop ₹{st['max_drawdown']:,.0f}", True)

    def _today(self): return self.clock().strftime("%Y-%m-%d")

    def _today_sum(self, col, source="auto"):
        con = self._con()
        v = con.execute(f"SELECT COALESCE(SUM({col}),0) FROM auto_positions WHERE day=? AND mode=? AND COALESCE(source,'auto')=? "
                        "AND COALESCE(book,'scalp')=?", (self._today(), self.mode, source, self.book)).fetchone()[0]
        con.close(); return float(v)

    def _today_count(self):
        con = self._con()
        v = con.execute("SELECT COUNT(*) FROM auto_positions WHERE day=? AND mode=? AND COALESCE(source,'auto')='auto' "
                        "AND COALESCE(book,'scalp')=?", (self._today(), self.mode, self.book)).fetchone()[0]
        con.close(); return int(v)

    def _new_row(self, p):
        con = self._con()
        cur = con.execute("INSERT INTO auto_positions (day, mode, trade_id, strategy, idx, symbol, qty, status, entry_time, source, leg, book) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (self._today(), self.mode, p.trade_id, p.strategy, p.index, p.symbol, p.qty,
                                                               p.state, self.clock().strftime("%H:%M:%S"), p.source, p.leg, self.book))
        con.commit(); pid = cur.lastrowid; con.close(); return pid

    def _save(self, p, **cols):
        if not cols: return
        con = self._con()
        con.execute(f"UPDATE auto_positions SET {', '.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), p.id))
        con.commit(); con.close()

    def _olog(self, p, action, oid, detail=""):
        con = self._con()
        con.execute("INSERT INTO auto_orders VALUES (?,?,?,?,?,?)", (self.clock().strftime("%Y-%m-%d %H:%M:%S"), self.mode,
                                                                    p.id if p else None, action, oid, detail))
        con.commit(); con.close()

    # ------------------------------------------------------------ messages
    def say(self, p, text, important=False):
        bk = " · INDEX" if self.book == "index" else ""
        tag = ("🖐 MY ORDER" if p is not None and p.source == "manual" else f"🤖 AUTO{bk}") if self.mode == "live" else \
              ("🖐 MY ORDER · SHADOW (no real order)" if p is not None and p.source == "manual" else f"🤖 SHADOW{bk} (no real order)")
        head = f"{tag} · {p.strategy} {p.tsym}" if p else tag
        to_telegram = self.mode == "live" and (important or self.cfg["telegram_live"])
        self.notify_fn(f"{head}\n{text}", to_telegram)

    # ------------------------------------------------------------ checks
    def active(self): return [p for p in self.positions if p.state in ACTIVE]

    def symbols(self): return {p.symbol for p in self.active()}

    def _ip_ok(self):
        if self.mode != "live": return True
        t, ip = self._ip
        if time.time() - t > 300 or ip is None:
            try:
                ip = requests.get("https://api.ipify.org", timeout=5).text.strip()
            except Exception:
                ip = None
            self._ip = (time.time(), ip)
        return ip is not None and ip in self.allowed_ips()

    def allowed_ips(self):
        if self.ip_source is not None: return self.ip_source.allowed_ips()
        return [x.strip() for x in str(self.cfg.get("static_ip") or "").replace(";", ",").replace("\n", ",").split(",") if x.strip()][:2]

    def halt(self, reason, p=None):
        if self.halted is None:
            self.halted = reason
            self.say(p, f"⛔ Auto-trading stopped for today: {reason}. Open positions are still closed safely.", important=True)

    # ------------------------------------------------------------ entry
    def on_signal(self, t, now):
        with self.lock:
            return self._on_signal(t, now)

    def _on_signal(self, t, now):
        """Called by the engine for every new alert."""
        if self.mode == "off": return
        c = self.cfg
        if t.strategy.id not in c["strategies"] or t.index not in c["indices"]: return
        why = None
        if self.halted: why = f"auto-trading halted ({self.halted})"
        elif any(p.source == "auto" for p in self.active()): why = "another auto position is open (one at a time)"
        elif self.entries >= c["max_trades"]: why = f"{c['max_trades']} auto trades already today"
        elif self.realised <= -abs(c["max_daily_loss"]): why = f"daily loss limit ₹{c['max_daily_loss']:,.0f} reached"
        elif now.hour * 60 + now.minute >= 15 * 60 + 5: why = "too late in the day (after 15:05)"
        elif not self._ip_ok(): why = "this PC's internet IP is not the registered static IP"; self.halt(why)
        leg = t.legs.get(c["leg"]) or t.ref
        if why:
            self.notify_fn(f"🤖 {'AUTO' if self.mode == 'live' else 'SHADOW'} · skipped {t.strategy.id} {leg.symbol.split(':')[1]}: {why}", False)
            return
        ltp, bid, ask = self.quote(leg.symbol)
        ref = ask or ltp
        if not ref:
            self.notify_fn(f"🤖 skipped {t.strategy.id}: no price for {leg.symbol}", False); return
        price = rnd(ref * (1 + c["entry_buffer_pct"] / 100), up=True)
        lots, capnote = c["lots"], ""
        if self.capital_on():
            cp = self._cap()
            if cp.get("stopped"):
                self.notify_fn(f"🤖 SHADOW · skipped {t.strategy.id}: capital test stopped ({cp['stopped']})", False); return
            bal = self.capital_state(light=True)["balance"]; per = price * leg.lot
            want = max(1, min(int((cp.get("lots") or {}).get(t.index, 1) or 1), 10)); can = int(bal // per) if per > 0 else 0
            lots = min(want, can)
            if lots < 1:
                self._capital_stop(f"balance ₹{bal:,.0f} can't buy 1 lot of {leg.symbol.split(':')[1]} (₹{per:,.0f})"); return
            capnote = f" · capital test: {lots} lot{'s' if lots > 1 else ''} of {want}, balance ₹{bal:,.0f}"
        qty = leg.lot * lots
        cash = self._funds()
        if cash is not None and price * qty > cash:
            self.notify_fn(f"🤖 skipped {t.strategy.id} {leg.symbol.split(':')[1]}: needs ₹{price * qty:,.0f}, only ₹{cash:,.0f} free in Kite", True)
            return
        if price * leg.lot > c["max_premium_per_lot"]:
            self.notify_fn(f"🤖 skipped {t.strategy.id} {leg.symbol.split(':')[1]}: 1 lot costs ₹{price * leg.lot:,.0f} "
                           f"(limit ₹{c['max_premium_per_lot']:,.0f})", False); return
        stop, step, gap = t.stop, t.step, t.gap
        ladder, target = trade_exits(t)                          # real orders use exactly the alert's exits
        tr = c.get("auto_trail")
        if tr and not ladder and step and step < float(tr[0]) and not getattr(t, "own_exit", False):
            step, gap = float(tr[0]), float(tr[1])               # an old-style trail tighter than this is widened to it
        p = Position(0, t.id, t.strategy.id, t.index, leg.symbol, qty, stop, step, gap, target,
                     ladder=ladder)
        p.sig_ref = float(getattr(leg, "entry", 0) or ref)
        p.id = self._new_row(p)
        self.positions.append(p); self.entries += 1
        oid = self._place(p, "BUY", "LIMIT", price, tag="E1")
        if oid is None:
            p.state = "ERROR"; self._save(p, status="error", reason="entry order not accepted"); return
        p.buy_id, p.buy_tries, p.t_state = oid, 1, time.time()
        self.say(p, f"BUY {qty} @ limit ₹{price:.2f} (ask ₹{ask:.2f}) · MIS · after {t.strategy.id} alert{capnote}")

    # ------------------------------------------------------------ order helpers
    def _params(self, p, side, otype, price=None, trigger=None, qty=None, tag=""):
        d = {"exchange": p.exchange, "tradingsymbol": p.tsym, "transaction_type": side, "quantity": qty or p.qty,
             "product": "MIS", "order_type": otype, "validity": "DAY", "tag": f"IS{p.id}{tag}"[:20]}
        if otype in ("LIMIT", "SL"): d["price"] = price
        if otype in ("SL", "SL-M"): d["trigger_price"] = trigger
        if otype in ("MARKET", "SL-M"): d["market_protection"] = self.cfg["market_protection"]
        return d

    def _place(self, p, side, otype, price=None, trigger=None, qty=None, tag=""):
        prm = self._params(p, side, otype, price, trigger, qty, tag)
        try:
            oid = self.broker.place(**prm)
            self._olog(p, f"place {side} {otype}", oid, f"qty {prm['quantity']} price {price} trigger {trigger}")
            return oid
        except KiteError as ex:
            if ex.error_type == "NetworkException":        # did it reach Kite? look for our tag before doing anything else
                time.sleep(2)
                try:
                    for o in self.broker.orders().values():
                        if o.get("tag") == prm["tag"]:
                            self._olog(p, f"place {side} {otype} (found after network error)", o["order_id"]); return o["order_id"]
                except KiteError:
                    pass
            self._olog(p, f"place {side} {otype} FAILED", None, str(ex))
            if p is not None and side == "BUY" and (p.source == "manual" or "insufficient funds" in str(ex).lower()):
                self.say(p, f"⚠️ order not accepted by Kite: {ex.message or ex}", important=True)
            else:
                self.halt(f"order rejected by Kite: {ex.message or ex}", p)
            return None

    def _modify(self, p, oid, **prm):
        try:
            self.broker.modify(oid, **prm); self._olog(p, "modify", oid, str(prm)); return True
        except KiteError as ex:
            self._olog(p, "modify FAILED", oid, str(ex)); return False

    def _cancel(self, p, oid):
        try:
            self.broker.cancel(oid); self._olog(p, "cancel", oid); return True
        except KiteError as ex:
            self._olog(p, "cancel FAILED", oid, str(ex)); return False

    def _sl_prices(self, p, level):
        trig = rnd(p.fill * (1 + level / 100))
        return trig, rnd(trig * (1 - self.cfg["sl_limit_buffer_pct"] / 100))

    def _place_sl(self, p):
        trig, lim = self._sl_prices(p, p.level)
        oid = self._place(p, "SELL", "SL", lim, trig, qty=p.filled, tag=f"S{p.sl_mods // MAX_MODS + 1}")
        if oid is None:
            self.say(p, "⚠️ stop-loss order was not accepted - closing the position now", important=True)
            self._start_exit(p, "stop order rejected"); return
        p.sl_id, p.sl_trigger = oid, trig
        return oid

    # ------------------------------------------------------------ the loop (engine calls this every few seconds)
    def tick(self, now):
        with self.lock:
            return self._tick(now)

    def _tick(self, now):
        if self.mode == "off" or not self.active():
            return
        if self.kill_requested:
            self.kill_requested = False
            self.halt("STOP button pressed")
            for p in self.active():
                if p.state in ("ENTRY", "CANCEL_ENTRY"): self._cancel(p, p.buy_id); p.state = "CANCEL_ENTRY"
                elif p.state == "OPEN": self._start_exit(p, "STOP button")
        try:
            book = self.broker.orders()
        except KiteError as ex:
            print(f"[auto] order book: {ex}"); return
        for p in list(self.active()):
            try:
                getattr(self, f"_st_{p.state.lower()}")(p, book, now)
            except Exception as ex:                          # never let one position break the engine
                p.errors += 1
                print(f"[auto] {p.tsym} {p.state}: {type(ex).__name__}: {ex}", flush=True)
                if p.errors >= 5:
                    self.halt(f"repeated error on {p.tsym}: {ex}", p)
                    self.say(p, "⚠️ MANUAL CHECK NEEDED in Kite: the app could not finish managing this position", important=True)
                    p.state = "ERROR"; self._save(p, status="error", reason=str(ex)[:200])

    def _st_entry(self, p, book, now):
        o = book.get(p.buy_id)
        if o is None: return
        if o["status"] == "COMPLETE":
            return self._filled(p, o)
        if o["status"] in ("REJECTED", "CANCELLED"):
            if o["filled_quantity"]: return self._filled(p, o)
            p.state = "MISSED"; self._save(p, status="missed", reason=o.get("status_message") or o["status"])
            funds = "insufficient funds" in str(o.get("status_message") or "").lower()
            if o["status"] == "REJECTED" and p.source == "auto" and not funds: self.halt(f"entry rejected: {o.get('status_message')}", p)
            elif funds: self.say(p, f"⚠️ not enough money in Kite for this order - skipped ({o.get('status_message')}). Next signals will be tried.",
                                 important=True)
            else: self.say(p, f"buy order {o['status'].lower()}{': ' + o['status_message'] if o.get('status_message') else ''} - no position",
                           important=p.source == "manual")
            return
        if time.time() - p.t_state >= self.cfg["entry_wait_s"]:
            ltp, bid, ask = self.quote(p.symbol)
            if p.buy_tries < 2 and (ask or ltp):
                price = rnd((ask or ltp) * (1 + self.cfg["entry_buffer_pct"] / 100), up=True)
                if self._modify(p, p.buy_id, price=price, order_type="LIMIT"):
                    p.buy_tries += 1; p.t_state = time.time()
                    self.say(p, f"not filled yet - buy price moved to ₹{price:.2f}"); return
            self._cancel(p, p.buy_id)
            p.state, p.t_state = "CANCEL_ENTRY", time.time()

    def _st_cancel_entry(self, p, book, now):
        o = book.get(p.buy_id)
        if o is None: return
        if o["status"] == "COMPLETE" or (o["status"] in ("CANCELLED", "REJECTED") and o["filled_quantity"]):
            return self._filled(p, o)
        if o["status"] in ("CANCELLED", "REJECTED"):
            p.state = "MISSED"; self._save(p, status="missed", reason="not filled at the ask - cancelled")
            self.say(p, "not filled - buy order cancelled (missed, no position)")
        elif time.time() - p.t_state > 15:
            self._cancel(p, p.buy_id); p.t_state = time.time()

    def _filled(self, p, o):
        p.fill, p.filled = float(o["average_price"]), int(o["filled_quantity"])
        p.level, p.best = -p.stop, 0.0
        if p.target is not None:
            tp = p.fill * (1 + p.target / 100)
            if self.cfg.get("target_from_signal", True) and p.sig_ref:
                tp = max(p.sig_ref * (1 + p.target / 100), p.fill * (1 + self.cfg.get("target_min_pct", 2.5) / 100))
            p.target_px = rnd(tp, up=True)
        p.state = "OPEN"; p.t_state = time.time()
        self._save(p, status="open", entry=p.fill, qty=p.filled, entry_time=self.clock().strftime("%H:%M:%S"))
        part = "" if p.filled == p.qty else f" (partial: {p.filled} of {p.qty})"
        if o["status"] == "OPEN" or (o["status"] != "COMPLETE" and p.filled < p.qty):
            self._cancel(p, p.buy_id)
        if self._place_sl(p):
            self.say(p, f"✅ BOUGHT {p.filled} @ ₹{p.fill:.2f}{part}. Stop-loss at the exchange: trigger ₹{p.sl_trigger:.2f} (−{p.stop:.0f}%)"
                        + (f" · target ₹{p.target_px:.2f}" if p.target_px else ""),
                     important=True)

    def _kite_qty(self, p, fresh=False):
        """Live only: open quantity of this option in Kite right now (None if unknown). Lets you close a position from the
        Kite app: the app sees it and stops managing it instead of sending another sell."""
        if self.mode != "live" or not getattr(self.broker, "live", False): return None
        if not fresh and time.time() - getattr(p, "t_pos", 0) < 8: return getattr(p, "kite_qty", None)
        p.t_pos = time.time()
        try:
            for pos in self.broker.positions():
                if pos.get("tradingsymbol") == p.tsym and pos.get("product") == "MIS":
                    p.kite_qty = int(pos.get("quantity") or 0); p.kite_pos = pos
                    return p.kite_qty
            p.kite_qty = 0; p.kite_pos = {}
            return 0
        except Exception as ex:
            print(f"[auto] positions: {ex}"); return None

    def _closed_outside(self, p, book):
        """The position is already flat in Kite (you exited it there): cancel our stop if still pending, record, stop managing."""
        sl = book.get(p.sl_id) if p.sl_id else None
        if sl is not None and sl["status"] in ("OPEN", "TRIGGER PENDING"): self._cancel(p, p.sl_id)
        pos = getattr(p, "kite_pos", {}) or {}
        px = float(pos.get("sell_price") or 0) or float(self.price(p.symbol) or p.fill)
        self._closed(p, px, "closed by you in Kite")

    def _st_open(self, p, book, now):
        sl = book.get(p.sl_id) if p.sl_id else None
        if sl is not None and sl["status"] == "COMPLETE":
            return self._closed(p, float(sl["average_price"]), "stop hit" if p.level < 0 else f"trailing stop (+{p.level:.0f}% locked)")
        q = self._kite_qty(p, fresh=sl is not None and sl["status"] in ("CANCELLED", "REJECTED"))
        if q == 0:
            return self._closed_outside(p, book)
        if sl is not None and sl["status"] in ("CANCELLED", "REJECTED"):
            self.say(p, f"⚠️ stop order {sl['status'].lower()} ({sl.get('status_message') or ''}) - closing the position", important=True)
            p.sl_id = None
            return self._start_exit(p, "stop order lost")
        if sl is not None and sl["status"] == "OPEN":            # stop triggered at the exchange, its limit not filled yet
            p.t_trig = p.t_trig or time.time()
            if time.time() - p.t_trig > self.cfg["exit_wait_s"]:   # fast fall: give up the limit, exit at the bid
                return self._start_exit(p, "stop triggered, limit not filled")
            return
        ltp = self.price(p.symbol)
        if not ltp: return
        pct = (ltp - p.fill) / p.fill * 100
        p.best = max(p.best, pct)
        if p.target_px is not None and ltp >= p.target_px:
            return self._start_exit(p, f"target ₹{p.target_px:.2f} reached ({pct:+.1f}% from fill, signal +{p.target:.0f}%)")
        if now.hour * 60 + now.minute >= 15 * 60 + 15:
            return self._start_exit(p, "15:15 time exit")
        new = trail_level(p.best, p.stop, p.step, p.gap, p.ladder)
        if new > p.level:
            old, p.level = p.level, new
            trig, lim = self._sl_prices(p, new)
            if trig >= ltp:                                   # price already back below the new stop: exit now
                return self._start_exit(p, f"trailing stop (+{new:.0f}% locked)")
            if p.sl_mods and p.sl_mods % MAX_MODS == 0:      # renew the order before the broker's modification cap
                if self._cancel(p, p.sl_id):
                    p.sl_mods += 1
                    self._place_sl(p)
            elif self._modify(p, p.sl_id, order_type="SL", trigger_price=trig, price=lim):
                p.sl_mods += 1; p.sl_trigger = trig; p.mod_fail = 0
            else:
                p.mod_fail += 1; p.level = old                  # try again on the next tick (e.g. 'MODIFY PENDING')
                if p.mod_fail >= 3: return self._start_exit(p, "could not move the stop")
                return
            self.say(p, f"🔼 stop moved to ₹{trig:.2f} (entry {'+' if new >= 0 else ''}{new:.0f}%) · best +{p.best:.0f}% · now ₹{ltp:.2f}")

    def _start_exit(self, p, reason):
        if p.state == "EXITING": return
        p.state, p.exit_reason, p.t_state, p.exit_tries = "EXITING", reason, time.time(), 0
        p.sl_cancel_sent = False
        self._save(p, status="exiting", reason=reason)

    def _st_exiting(self, p, book, now):
        sl = book.get(p.sl_id) if p.sl_id else None
        if sl is not None and sl["status"] == "COMPLETE":         # the stop filled first: that is the exit
            return self._closed(p, float(sl["average_price"]), p.exit_reason + " (stop filled first)")
        if sl is not None and sl["status"] not in ("CANCELLED", "REJECTED"):
            if sl["status"] in ("OPEN", "TRIGGER PENDING") and (not p.sl_cancel_sent or time.time() - p.t_state > 10):
                self._cancel(p, p.sl_id); p.sl_cancel_sent = True; p.t_state = time.time()
            return              # wait until the stop is really cancelled (also through 'CANCEL PENDING'): never sell twice
        sold = int(sl["filled_quantity"]) if sl is not None else 0
        if p.exit_id is None and self._kite_qty(p, fresh=True) == 0 and sold == 0:
            return self._closed_outside(p, book)            # already sold in Kite: never send a second sell
        left = p.filled - sold
        if p.exit_id is None:
            if left <= 0: return self._closed(p, float(sl["average_price"]) if sl else p.fill, p.exit_reason)
            ltp, bid, ask = self.quote(p.symbol)
            px = rnd(bid or ltp * 0.99)
            p.exit_id = self._place(p, "SELL", "LIMIT", px, qty=left, tag="X1")
            p.exit_tries, p.t_state = 1, time.time()
            if p.exit_id is None:
                p.errors += 5; raise RuntimeError("exit order not accepted")
            self.say(p, f"EXIT ({p.exit_reason}): SELL {left} @ limit ₹{px:.2f}")
            return
        o = book.get(p.exit_id)
        if o is None: return
        if o["status"] == "COMPLETE":
            avg = float(o["average_price"])
            if sold: avg = (avg * o["filled_quantity"] + float(sl["average_price"]) * sold) / (o["filled_quantity"] + sold)
            return self._closed(p, avg, p.exit_reason)
        if o["status"] in ("CANCELLED", "REJECTED"):
            if o["status"] == "REJECTED" and p.exit_tries >= 3:
                p.errors += 5; raise RuntimeError(f"exit rejected: {o.get('status_message')}")
            remaining = left - int(o["filled_quantity"])
            if p.exit_tries >= 3:
                p.exit_id = self._place(p, "SELL", "MARKET", qty=remaining, tag=f"X{p.exit_tries + 1}")
            else:
                ltp, bid, ask = self.quote(p.symbol)
                p.exit_id = self._place(p, "SELL", "LIMIT", rnd((bid or ltp) * (1 - 0.01 * p.exit_tries)), qty=remaining, tag=f"X{p.exit_tries + 1}")
            p.exit_tries += 1; p.t_state = time.time()
            return
        if time.time() - p.t_state >= self.cfg["exit_wait_s"]:
            if p.exit_tries >= 3:
                self._cancel(p, p.exit_id)                     # next pass places the MARKET order for what is left
                return
            ltp, bid, ask = self.quote(p.symbol)
            px = rnd((bid or ltp) * (1 - 0.01 * p.exit_tries))
            if self._modify(p, p.exit_id, order_type="LIMIT", price=px):
                p.exit_tries += 1; p.t_state = time.time()
                self.say(p, f"exit not filled yet - sell price moved to ₹{px:.2f}")

    def _closed(self, p, price, reason):
        p.state, p.exit_price, p.exit_reason = "CLOSED", price, reason
        pct = (price - p.fill) / p.fill * 100 if p.fill else 0.0
        rs = (price - p.fill) * p.filled - 60                  # approximate brokerage + taxes per round trip
        if p.source == "manual": self.realised_manual += rs
        else: self.realised += rs
        self._save(p, status="closed", exit=price, pnl_pct=round(pct, 2), pnl_rs=round(rs, 2), reason=reason,
                   exit_time=self.clock().strftime("%H:%M:%S"))
        today = f"Today my orders: ₹{self.realised_manual:+,.0f}" if p.source == "manual" else f"Today auto: ₹{self.realised:+,.0f}"
        self.say(p, f"{'✅' if rs > 0 else '⛔'} CLOSED ({reason}): {p.filled} × ₹{p.fill:.2f} → ₹{price:.2f} ({pct:+.1f}%, ₹{rs:+,.0f} after ~₹60 costs). "
                    f"{today}", important=True)
        if p.source == "auto" and self.realised <= -abs(self.cfg["max_daily_loss"]):
            self.halt(f"daily loss limit ₹{self.cfg['max_daily_loss']:,.0f} reached")

    # ------------------------------------------------------------ engine events
    def on_trade_exit(self, t, now, reason):
        with self.lock:
            return self._on_trade_exit(t, now, reason)

    def _on_trade_exit(self, t, now, reason):
        """The alert's own exit (strategy exit, index stop/target, 15:15, end of day) also closes the auto position.
        Premium stops/trails/targets are not copied: the auto position follows its own fill price."""
        if reason.startswith(("stop hit", "trailing stop", "target")): return
        for p in self.active():
            if p.trade_id == t.id:
                if p.state == "OPEN": self._start_exit(p, reason)
                elif p.state == "ENTRY":
                    self._cancel(p, p.buy_id); p.state, p.t_state = "CANCEL_ENTRY", time.time()

    def kill(self):
        """Dashboard STOP button (any thread): handled on the next tick."""
        with self.lock:
            if self.active():
                self.kill_requested = True
                return "Stopping: the open auto position is being closed, no new auto trades today."
            self.halt("STOP button pressed")
            return "Stopped: no open position, no new auto trades today. ▶ Resume undoes this."

    def apply(self, new):
        """Dashboard Save: settings take effect at once (no restart). A mode change waits until no position is open."""
        with self.lock:
            mode = new.get("mode", self.mode)
            closed_sim = 0
            if mode != self.mode and self.active() and self.mode == "shadow":
                for p in list(self.active()):             # 14-Dec: shadow positions are simulated - close them at the bid now
                    if p.state in ("ENTRY", "CANCEL_ENTRY") or not p.filled:
                        p.state = "CLOSED"; self._save(p, status="cancelled", reason="cancelled: switched to " + mode); continue
                    q = self.quote(p.symbol) or (None, None, None)
                    px = q[1] or q[0] or self.price(p.symbol) or p.fill
                    self._closed(p, float(px), f"closed: switched SHADOW → {mode.upper()}"); closed_sim += 1
            if mode != self.mode and self.active():
                return False, "A REAL position is open - close it first (Close button), then change the mode."
            old_mode = self.mode
            self.cfg.update({k: v for k, v in new.items() if k != "mode"}); self.cfg["lots"] = max(1, min(int(self.cfg.get("lots") or 1), 10))
            if mode != old_mode:
                if mode == "live":
                    if self.kite is None: return False, "Live needs the running engine with a Kite login."
                    self.broker = KiteBroker(self.kite)
                    self.cfg["live_day"] = self._today(); self._persist({"live_day": self._today()})   # LIVE for today only
                elif not isinstance(self.broker, SimBroker):
                    self.broker = SimBroker(self.price)
                self.mode = mode
                self.realised = self._today_sum("pnl_rs"); self.realised_manual = self._today_sum("pnl_rs", "manual")
                self.entries = self._today_count()
                if self.halted and self.halted.startswith("static IP not set"): self.halted = None
            if self.halted and self.halted.startswith("daily loss limit") and self.realised > -abs(self.cfg["max_daily_loss"]):
                self.halted = None              # the stop came from the other mode's trades or an older, lower limit
            if self.mode == "live":
                if not self.allowed_ips():
                    self.halted = "static IP not set in Settings (auto.static_ip) - live orders are blocked"
                    return False, "Saved, but LIVE is blocked: enter the registered static IP(s) first."
                if self.halted and self.halted.startswith("static IP not set"): self.halted = None
                self._ip = (0.0, None)
                ipok = self._ip_ok()
                if mode != old_mode: self._recover()
                msg = (f"LIVE now: real orders, 1 lot. This PC's IP {self._ip[1]} is registered ✔" if ipok else
                       f"LIVE now, but this PC is on IP {self._ip[1]} which is not registered - orders will be blocked until it is.")
            else:
                msg = f"Saved - mode {self.mode.upper()} is active now."
            if closed_sim: msg += f" ({closed_sim} simulated shadow position(s) closed first.)"
        if mode != old_mode:
            self.notify_fn(f"🤖 {'Index' if self.book == 'index' else 'Scalp'} auto-trading mode changed: {old_mode.upper()} → {self.mode.upper()}", True)
        return True, msg

    def resume(self):
        """Undo the STOP button for today (a stop for the loss limit or a Kite rejection stays)."""
        with self.lock:
            if self.halted is None: return True, "Auto-trading is already running."
            if self.halted != "STOP button pressed" and "insufficient funds" not in self.halted.lower():
                return False, f"Can't resume: stopped for a safety reason ({self.halted}). It starts fresh tomorrow."
            self.halted = None; self.kill_requested = False
        what = "index order buttons and index auto-trades" if self.book == "index" else "scalp auto-trades"
        self.notify_fn(f"▶️ Auto-trading resumed (STOP undone) - {what} are on again.", self.mode == "live")
        return True, f"Resumed: {what} are on again."

    def finish(self, max_s=90):
        """End of day: keep working until nothing is open (called by the engine after 15:15 exits)."""
        t0 = time.time()
        while self.active() and time.time() - t0 < max_s:
            for p in self.active():
                if p.state == "OPEN": self._start_exit(p, "end of day")
            self.tick(self.clock()); time.sleep(2)
        for p in self.active():
            self.say(p, "⚠️ MANUAL CHECK NEEDED in Kite: position may still be open at end of day", important=True)
        try: self.capital_day_report()
        except Exception as ex: print(f"[auto {self.book}] capital report: {ex}")
        self.back_to_shadow("market closed")

    def _recover(self):
        """Live start-up: an MIS option position from an earlier run today (our tagged orders) is taken over again:
        its stop order is kept (or a new -20% stop placed) and it is trailed and closed by 15:15 like any other."""
        try:
            book = self.broker.orders()
            ours = {o["tradingsymbol"] for o in book.values() if str(o.get("tag") or "").startswith("IS")}
            for pos in self.broker.positions():
                if pos.get("product") == "MIS" and pos["tradingsymbol"] in ours and int(pos.get("quantity") or 0) > 0:
                    sym = f"{pos['exchange']}:{pos['tradingsymbol']}"
                    p = Position(0, None, "resumed", "", sym, int(pos["quantity"]), 20, 10, 6, source="manual")
                    p.fill = float(pos.get("average_price") or 0); p.filled = p.qty; p.level, p.best = -20.0, 0.0
                    p.id = self._new_row(p); p.state = "OPEN"
                    self._save(p, status="open", entry=p.fill)
                    for o in book.values():
                        if o["tradingsymbol"] == pos["tradingsymbol"] and o["status"] in ("TRIGGER PENDING", "OPEN") \
                                and o["transaction_type"] == "SELL" and str(o.get("tag") or "").startswith("IS"):
                            p.sl_id, p.sl_trigger = o["order_id"], float(o.get("trigger_price") or 0)
                            p.level = (p.sl_trigger / p.fill - 1) * 100 if p.fill and p.sl_trigger else -20.0
                    self.positions.append(p)
                    if p.sl_id is None: self._place_sl(p)
                    self.say(p, f"found an open position after a restart ({p.qty} @ ₹{p.fill:.2f}) - managing it again "
                                f"(stop ₹{p.sl_trigger or 0:.2f}, trail 10/6, out by 15:15)", important=True)
        except KiteError as ex:
            self.halt(f"could not read Kite positions at start ({ex})")

    # ------------------------------------------------------------ manual orders (dashboard / Telegram buttons)
    def can_take(self):
        return self.mode != "off" and not self.halted

    def find(self, trade_id, leg):
        """Latest position for an alert's option line (any state)."""
        for p in reversed(self.positions):
            if p.trade_id == trade_id and p.leg == leg: return p
        return None

    def _funds(self):
        """Free money in Kite (live only); None when unknown - then Kite itself decides."""
        if self.mode != "live" or not hasattr(self.broker, "funds"): return None
        try:
            return self.broker.funds()
        except Exception as ex:
            print(f"[auto] funds check: {ex}"); return None

    def manual_take(self, t, leg_key, now):
        """'Take order' on one option line of an alert. Returns (ok, message)."""
        with self.lock:
            if self.mode == "off": return False, "Order buttons are off (Mode = off in the auto-trading settings)."
            if self.halted: return False, f"Orders are stopped for today: {self.halted}"
            if t.status != "open": return False, "This alert has already closed - its set-up is over."
            if now.hour * 60 + now.minute >= 15 * 60 + 5: return False, "Too late in the day (after 15:05)."
            old = self.find(t.id, leg_key)
            if old is not None and old.state in ACTIVE: return False, "You already have an order on this line."
            if leg_key.startswith("B:"):
                b = next((x for x in t.budget if x.label == leg_key[2:] and x.status == "open" and not getattr(x, "silent", False)), None)
                if b is None: return False, "This budget line is no longer open."
                leg, (stop, step, gap) = b.leg, (b.stop, b.step, b.gap)
                base_lots = getattr(b, "lots", 1)
            else:
                leg = t.legs.get(leg_key)
                if leg is None: return False, "Unknown option line."
                stop, step, gap = t.stop, t.step, t.gap
                base_lots = 1
            own = getattr(t, "own_exit", False) and not leg_key.startswith("B:")
            if not own:
                tr = self.cfg.get("manual_trail") or [step, gap]  # quick trail for your orders; the stop stays the alert's
                step, gap = float(tr[0]), float(tr[1])
            ltp, bid, ask = self.quote(leg.symbol)
            ref = ask or ltp
            if not ref: return False, "No live price for this option right now."
            lots = max(1, min(int(self.cfg.get("manual_lots", 1) or 1), 10))
            qty = leg.lot * lots
            price = rnd(ref * (1 + self.cfg["entry_buffer_pct"] / 100), up=True)
            cash = self._funds()
            if cash is not None and price * qty > cash:
                return False, f"Not enough money in Kite: this order needs about ₹{price * qty:,.0f}, ₹{cash:,.0f} is free."
            p = Position(0, t.id, t.strategy.id, t.index, leg.symbol, qty, stop, step, gap,
                         trade_exits(t)[1] if own else getattr(t.strategy, "premium_target", None),
                         source="manual", leg=leg_key, ladder=trade_exits(t)[0] if own else None)
            p.id = self._new_row(p)
            self.positions.append(p)
            oid = self._place(p, "BUY", "LIMIT", price, tag="E1")
            if oid is None:
                p.state = "MISSED"; self._save(p, status="rejected", reason="buy order not accepted")
                return False, "Kite did not accept the buy order (see messages)."
            p.buy_id, p.buy_tries, p.t_state = oid, 1, time.time()
            self.say(p, f"BUY {qty} ({lots * base_lots} lot{'s' if lots * base_lots > 1 else ''}) @ limit ₹{price:.2f} (ask ₹{ask:.2f}) · MIS · your order on {t.index} {t.strategy.id} {leg_key}. "
                        f"Stop −{stop:.0f}%, trail at +{step:.0f}% → +{step - gap:.0f}%, closes with the alert's own exits",
                     important=True)
            return True, f"Buy order sent: {qty} × {leg.symbol.split(':')[1]} @ ₹{price:.2f}" + (" (SHADOW - simulated)" if self.mode != "live" else "")

    def manual_close(self, pos_id):
        with self.lock:
            p = next((x for x in self.positions if x.id == pos_id), None)
            if p is None or p.state not in ACTIVE: return False, "No open order with that number."
            if p.state in ("ENTRY", "CANCEL_ENTRY"):
                self._cancel(p, p.buy_id); p.state, p.t_state = "CANCEL_ENTRY", time.time()
                return True, "Cancelling the buy order."
            if p.state == "OPEN": self._start_exit(p, "closed by you")
            return True, "Closing: stop order cancelled, then sold at the bid."

    def manual_close_all(self):
        n = 0
        for p in [x for x in self.active() if x.source == "manual"]:
            ok, _ = self.manual_close(p.id); n += ok
        return n

    def lines(self):
        """Dashboard: state of every manual/auto position by (trade id, line)."""
        out = {}
        with self.lock:
            for p in self.positions:
                if p.trade_id is None: continue
                ltp = self.price(p.symbol) or 0
                pct = (ltp - p.fill) / p.fill * 100 if p.fill and p.state in ("OPEN", "EXITING") else None
                out[f"{p.trade_id}|{p.leg}"] = {"id": p.id, "source": p.source, "state": p.state, "qty": p.filled or p.qty, "fill": p.fill,
                                                "stop": p.sl_trigger, "level": p.level, "now": ltp, "pnl": None if pct is None else round(pct, 1),
                                                "exit": p.exit_price, "reason": p.exit_reason,
                                                "rs": round((p.exit_price - p.fill) * p.filled - 60, 0) if p.state == "CLOSED" else None}
        return out

    # ------------------------------------------------------------ dashboard
    def status(self):
        return {"book": self.book, "mode": self.mode, "halted": self.halted, "strategies": self.cfg["strategies"], "indices": self.cfg["indices"],
                "max_daily_loss": self.cfg["max_daily_loss"], "max_trades": self.cfg["max_trades"], "entries": self.entries,
                "realised": round(self.realised, 2), "realised_manual": round(self.realised_manual, 2), "static_ip": self.cfg["static_ip"], "allowed_ips": self.allowed_ips(),
                "manual_lots": self.cfg.get("manual_lots", 1), "can_take": self.can_take(), "can_resume": bool(self.halted) and (self.halted == "STOP button pressed" or "insufficient funds" in self.halted.lower()), "warn_move": self.cfg.get("manual_warn_move_pct", 10),
                "capital": self._capital_safe(),
                "ip_now": self._ip[1], "open": [{"id": p.id, "source": p.source, "symbol": p.tsym, "state": p.state, "fill": p.fill, "stop": p.sl_trigger,
                                                  "now": self.price(p.symbol), "pnl_pct": round(((self.price(p.symbol) or p.fill) / p.fill - 1) * 100, 1) if p.fill else None,
                                                  "pnl_rs": round(((self.price(p.symbol) or p.fill) - p.fill) * p.filled, 0) if p.fill else None,
                                                  "level": p.level, "best": p.best} for p in self.active()]}
