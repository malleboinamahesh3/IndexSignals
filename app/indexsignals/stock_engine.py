"""Stock-option alerts: live state of every F&O stock, strategies at each minute close, strike choice within the
budget, and each alert followed to its exit (main strike and high-risk runner strike, separately)."""
import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import numpy as np

from . import config
from .instruments import quote_name
from .stock_strategies import load_stock_strategies
from .stocks_live import StockBook, OPEN_M

DEFAULTS = {"enabled": True, "poll_seconds": 4, "budget_per_lot": 20000, "min_lot_cost": 5000,
            "runner": True, "runner_max_lot_cost": 10000, "main_max_spread_pct": 2.0, "runner_max_spread_pct": 3.0,
            "next_month_if_trading_days_left": 5, "exit_minute": 345}


# ---------------------------------------------------------------- option contracts for stocks
class StockOptions:
    def __init__(self, kite, today, names):
        self.kite, self.today, self.names = kite, today, set(names)
        self.by = {}          # (name, expiry, strike, type) -> row
        self.exp = {}         # name -> sorted expiries
        self.strikes = {}     # (name, expiry) -> sorted strikes

    def load(self):
        cache = os.path.join(config.ROOT, f"stock_instruments_{self.today:%Y%m%d}.json")
        rows = None
        if os.path.exists(cache):
            with open(cache, encoding="utf-8") as f: rows = json.load(f)
        if rows is None:
            rows = [{k: r[k] for k in ("tradingsymbol", "exchange", "name", "expiry", "strike", "instrument_type", "lot_size")}
                    for r in self.kite.instruments("NFO")
                    if r.get("segment") == "NFO-OPT" and r.get("name") in self.names]
            with open(cache, "w", encoding="utf-8") as f: json.dump(rows, f)
            for old in os.listdir(config.ROOT):
                if old.startswith("stock_instruments_") and old != os.path.basename(cache):
                    try: os.remove(os.path.join(config.ROOT, old))
                    except OSError: pass
        for r in rows:
            e = datetime.strptime(r["expiry"], "%Y-%m-%d").date()
            if e < self.today: continue
            k = float(r["strike"])
            self.by[(r["name"], e, k, r["instrument_type"])] = r
            self.exp.setdefault(r["name"], set()).add(e)
            self.strikes.setdefault((r["name"], e), set()).add(k)
        self.exp = {n: sorted(v) for n, v in self.exp.items()}
        self.strikes = {k: sorted(v) for k, v in self.strikes.items()}
        return self

    def expiry(self, name, roll_days):
        ex = self.exp.get(name, [])
        if not ex: return None
        e = ex[0]
        tdays = int(np.busday_count(self.today, e)) + 1
        if tdays <= roll_days and len(ex) > 1: e = ex[1]
        return e

    def ladder(self, name, e, spot, direction):
        """Strikes from 2 in-the-money to 6 out-of-the-money: list of (offset, strike) (offset -1 = 1 ITM, 0 = ATM)."""
        ks = self.strikes.get((name, e), [])
        if not ks: return []
        i = int(np.argmin([abs(k - spot) for k in ks]))
        out = []
        for off in range(-2, 7):
            j = i + off if direction > 0 else i - off
            if 0 <= j < len(ks): out.append((off, ks[j]))
        return out


# ---------------------------------------------------------------- trades
@dataclass
class SLeg:
    kind: str                 # "main" / "runner"
    symbol: str               # NFO:...
    strike: float
    lot: int
    entry: float
    target: float = None      # % (None = no target)
    stop: float = 22.0
    step: float = 10.0
    gap: float = 6.0
    last: float = None
    best: float = -1e9
    level: float = None
    status: str = "open"
    exit: float = None
    exit_reason: str = ""
    exit_time: datetime = None
    over_budget: bool = False

    def pnl(self, price=None):
        p = self.last if price is None else price
        return (p - self.entry) / self.entry * 100 if self.entry else 0.0

    def rs(self, price=None):
        p = self.last if price is None else price
        return (p - self.entry) * self.lot - 60


@dataclass
class STrade:
    id: int
    strategy: object
    tier: str
    sym: str
    direction: int
    reason: str
    signal_time: datetime
    spot: float
    chg: float
    expiry: date = None
    legs: list = field(default_factory=list)


class StockLedger:
    def __init__(self, path=None):
        self.path = path or config.DB_PATH
        con = sqlite3.connect(self.path, timeout=10)
        con.execute("""CREATE TABLE IF NOT EXISTS stock_trades (id INTEGER, leg TEXT, day TEXT, strategy TEXT, tier TEXT, sym TEXT,
            direction INTEGER, signal_time TEXT, reason TEXT, symbol TEXT, strike REAL, lot INTEGER, entry REAL, exit REAL,
            pnl REAL, rs REAL, exit_time TEXT, exit_reason TEXT, over_budget INTEGER, PRIMARY KEY (id, leg))""")
        con.execute("CREATE TABLE IF NOT EXISTS stock_bars (day TEXT, minute INTEGER, sym TEXT, last REAL, high REAL, low REAL, volume REAL, PRIMARY KEY (day, minute, sym))")
        con.execute("CREATE TABLE IF NOT EXISTS stock_breadth (day TEXT, minute INTEGER, breadth REAL, PRIMARY KEY (day, minute))")
        con.commit(); con.close()

    def _con(self): return sqlite3.connect(self.path, timeout=10)

    def next_id(self):
        con = self._con(); r = con.execute("SELECT COALESCE(MAX(id), 0) FROM stock_trades").fetchone()[0]; con.close()
        return int(r) + 1

    def save(self, t):
        con = self._con()
        for l in t.legs:
            done = l.status != "open"
            con.execute("INSERT OR REPLACE INTO stock_trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (t.id, l.kind, t.signal_time.strftime("%Y-%m-%d"), t.strategy.id, t.tier, t.sym, t.direction,
                         t.signal_time.strftime("%H:%M:%S"), t.reason, l.symbol, l.strike, l.lot, l.entry,
                         l.exit if done else None, l.pnl(l.exit) if done else None, l.rs(l.exit) if done else None,
                         l.exit_time.strftime("%H:%M:%S") if done and l.exit_time else None, l.exit_reason or None, int(l.over_budget)))
        con.commit(); con.close()

    def record_minute(self, day, minute, book):
        con = self._con()
        con.executemany("INSERT OR REPLACE INTO stock_bars VALUES (?,?,?,?,?,?,?)",
                        [(day, minute, s.sym, s.last, s.high, s.low, s.volume) for s in book.stocks.values() if s.ok])
        con.execute("INSERT OR REPLACE INTO stock_breadth VALUES (?,?,?)", (day, minute, book.breadth_now))
        con.commit(); con.close()


# ---------------------------------------------------------------- engine
class StockEngine:
    def __init__(self, kite, clock, settings, notify, db_path=None, log=print):
        self.kite, self.clock, self.notify, self.log = kite, clock, notify, log
        self.cfg = {**DEFAULTS, **settings.get("stocks", {})}
        self.strategies = load_stock_strategies(settings)
        self.book = StockBook(kite, clock, log)
        self.ledger = StockLedger(db_path)
        self.options = None
        self.trades = []
        self.fired = set()                  # (strategy, sym)
        self.count = {}                     # strategy -> alerts today
        self.last_poll = 0.0
        self.done_minute = None
        self.option_ltp = {}
        self.ready = False
        self.quote_pause = 1.0

    def start(self):
        self.book.load()
        if not self.book.stocks: return
        self.options = StockOptions(self.kite, self.clock().date(), self.book.stocks.keys()).load()
        for s in self.strategies: s.book = self.book
        self.ready = True
        b = self.book
        wl_p = sum(1 for s in self.book.stocks.values() if s.lv and s.lv["downtrend"] and s.lv["close"] <= s.lv["lo20"] * 1.03)
        self.log(f"  Stock context: yesterday {b.prev_breadth or 0:.0f}% of stocks closed up, {b.downtrend_share or 0:.0f}% in downtrends; "
                 f"S-WLP watchlist {wl_p} stocks")
        live = [s.id for s in self.strategies if s.tier == "live"]; paper = [s.id for s in self.strategies if s.tier == "paper"]
        self.log(f"  Stock strategies - real alerts: {', '.join(live)} | paper: {', '.join(paper)}")

    # ---- prices
    def leg_symbols(self):
        return {l.symbol for t in self.trades for l in t.legs if l.status == "open"}

    def on_prices(self, prices, now):
        for t in self.trades:
            for l in t.legs:
                if l.status == "open" and l.symbol in prices:
                    l.last = prices[l.symbol]
                    self._manage_leg(t, l, now)

    # ---- loop
    def tick(self, now, nifty_chg):
        if not self.ready: return
        m = now.hour * 60 + now.minute - OPEN_M
        if m < 0 or m > 376: return
        if time.time() - self.last_poll >= self.cfg["poll_seconds"]:
            self.last_poll = time.time()
            prev_minute = m - 1
            self.book.poll(now)
            # the first poll in a new minute stands for the close of the minute before it
            if self.done_minute is None:
                self.done_minute = prev_minute            # started late: no alerts for minutes already gone
            elif prev_minute > self.done_minute:
                self.done_minute = prev_minute
                self._on_minute(prev_minute, now, nifty_chg)
        if m >= self.cfg["exit_minute"]:
            for t in self.trades:
                for l in t.legs:
                    if l.status == "open": self._exit_leg(t, l, now, "15:00 time exit")

    def _on_minute(self, minute, now, nifty_chg):
        day = now.strftime("%Y-%m-%d")
        try: self.ledger.record_minute(day, minute, self.book)
        except Exception as ex: self.log(f"[stocks] recording: {ex}")
        breadth = self.book.breadth_now
        taken_today = {(t.sym) for t in self.trades if t.tier == "live"}
        for s in self.strategies:
            if not (s.first <= minute <= s.last): continue
            if self.count.get(s.id, 0) >= s.cap: continue
            hits = []
            for st in self.book.stocks.values():
                if not st.ok or (s.id, st.sym) in self.fired: continue
                d, why = s.check(st, minute, breadth, nifty_chg)
                if d: hits.append((st.rv(minute), st, d, why))
            hits.sort(key=lambda x: -x[0])
            for rv, st, d, why in hits:
                if self.count.get(s.id, 0) >= s.cap: break
                if s.tier == "live" and st.sym in taken_today: continue     # one real alert per stock a day
                self.fired.add((s.id, st.sym))
                self.count[s.id] = self.count.get(s.id, 0) + 1
                try:
                    self._enter(s, st, d, why, now)
                except Exception as ex:
                    self.log(f"[stocks] entry {st.sym}: {type(ex).__name__}: {ex}")
                if s.tier == "live": taken_today.add(st.sym)

    # ---- entries
    def _quotes(self, names):
        q = self.kite.quote(names); time.sleep(self.quote_pause); return q

    def _enter(self, s, st, d, why, now):
        e = self.options.expiry(st.sym, self.cfg["next_month_if_trading_days_left"])
        lad = self.options.ladder(st.sym, e, st.last, d) if e else []
        typ = "CE" if d > 0 else "PE"
        rows = [(off, k, self.options.by.get((st.sym, e, k, typ))) for off, k in lad]
        rows = [(off, k, r) for off, k, r in rows if r]
        info = []
        if rows:
            q = self._quotes([quote_name(r) for _, _, r in rows])
            for off, k, r in rows:
                x = q.get(quote_name(r), {}); depth = x.get("depth", {})
                bid = float((depth.get("buy") or [{}])[0].get("price") or 0); ask = float((depth.get("sell") or [{}])[0].get("price") or 0)
                ltp = float(x.get("last_price") or 0); oi = float(x.get("oi") or 0); vol = float(x.get("volume") or 0)
                px = ask if ask > 0 else ltp
                spread = (ask - bid) / ((ask + bid) / 2) * 100 if bid > 0 and ask > 0 else 99.0
                lot = int(float(r["lot_size"]))
                info.append(dict(off=off, strike=k, sym=quote_name(r), px=px, ltp=ltp, spread=spread, oi=oi, vol=vol, lot=lot, cost=px * lot))
        cfg = self.cfg
        liquid = lambda x, mx: x["px"] > 0 and x["spread"] <= mx and x["oi"] > 0 and x["vol"] > 0
        main = None; over = False
        for off in (-1, 0, 1, 2):
            x = next((i for i in info if i["off"] == off), None)
            if x and liquid(x, cfg["main_max_spread_pct"]) and cfg["min_lot_cost"] <= x["cost"] <= cfg["budget_per_lot"]:
                main = x; break
        if main is None:          # nothing within budget: the proven 1-in-the-money strike, marked above budget
            for off in (-1, 0):
                x = next((i for i in info if i["off"] == off), None)
                if x and liquid(x, cfg["main_max_spread_pct"]): main, over = x, True; break
        runner = None
        if cfg["runner"]:
            for off in range(2, 7):
                x = next((i for i in info if i["off"] == off), None)
                if x and (main is None or x["strike"] != main["strike"]) and liquid(x, cfg["runner_max_spread_pct"]) \
                        and cfg["min_lot_cost"] <= x["cost"] <= cfg["runner_max_lot_cost"]:
                    runner = x; break
        tid = self.ledger.next_id()
        t = STrade(tid, s, s.tier, st.sym, d, why, now, st.last, st.chg(), e)
        mt, ms, mstep, mgap = s.main_exit
        if main:
            t.legs.append(SLeg("main", main["sym"], main["strike"], main["lot"], main["px"], mt, ms, mstep, mgap,
                               last=main["ltp"] or main["px"], level=-ms, over_budget=over))
        if runner:
            rt, rs_, rstep, rgap = s.runner_exit
            t.legs.append(SLeg("runner", runner["sym"], runner["strike"], runner["lot"], runner["px"], rt, rs_, rstep, rgap,
                               last=runner["ltp"] or runner["px"], level=-rs_))
        self.trades.append(t)
        self.ledger.save(t)
        self.notify(None, self._entry_text(t, main, runner), live=(s.tier == "live"), kind="stock_entry")

    def _entry_text(self, t, main, runner):
        side = "🟢 BUY CALL" if t.direction > 0 else "🔴 BUY PUT"
        lines = [f"📈 STOCK · <b>{side} — {t.sym}</b> | {t.strategy.id} {t.strategy.name}", f"Why: {__import__('html').escape(t.reason or '', quote=False)}"]
        for l, x in ((next((l for l in t.legs if l.kind == "main"), None), main), (next((l for l in t.legs if l.kind == "runner"), None), runner)):
            if l is None: continue
            nm = l.symbol.split(":")[1]
            if l.kind == "main":
                tgt = f", target ₹{l.entry * (1 + l.target / 100):.2f} (+{l.target:.0f}%)" if l.target else ""
                lines.append(f"💰 Main: <b>{nm}</b> @ ₹{l.entry:.2f} · lot {l.lot} = ₹{l.entry * l.lot:,.0f} → stop ₹{l.entry * (1 - l.stop / 100):.2f} (−{l.stop:.0f}%){tgt}")
                lines.append(f"   Trail: at +{l.step:.0f}% move stop to +{l.step - l.gap:.0f}%, then every +{l.step:.0f}% · spread {x['spread']:.1f}%")
                if l.over_budget:
                    lines.append(f"   ⚠️ above your ₹{self.cfg['budget_per_lot']:,.0f} budget (no liquid strike within it)")
            else:
                lines.append(f"🎯 Runner (high risk, wins ~50%, rare big moves): <b>{nm}</b> @ ₹{l.entry:.2f} · lot {l.lot} = ₹{l.entry * l.lot:,.0f} "
                             f"→ stop ₹{l.entry * (1 - l.stop / 100):.2f} (−{l.stop:.0f}%), trail at +{l.step:.0f}% → +{l.step - l.gap:.0f}%")
        if not t.legs:
            lines.append("No liquid option strike found for this stock right now - watch only.")
        elif runner is None and self.cfg["runner"]:
            lines.append("🎯 Runner: no liquid strike between ₹5,000 and ₹10,000 per lot.")
        lines.append(f"{t.sym} {t.spot:,.2f} ({t.chg:+.1f}%) at {t.signal_time:%H:%M} · expiry {t.expiry:%d-%b} · exit by 15:00" if t.expiry else
                     f"{t.sym} {t.spot:,.2f} ({t.chg:+.1f}%) at {t.signal_time:%H:%M}")
        return "\n".join(lines)

    # ---- exits
    def _manage_leg(self, t, l, now):
        pct = l.pnl(); l.best = max(l.best, pct)
        if l.target and pct >= l.target:
            self._exit_leg(t, l, now, f"target +{l.target:.0f}% reached"); return
        new = (np.floor(l.best / l.step) * l.step - l.gap) if l.best >= l.step else -l.stop
        if new > l.level:
            l.level = new
            self.notify(None, f"📈 STOCK · 🔼 <b>MOVE STOP</b> — {t.sym} {'main' if l.kind == 'main' else 'runner'} {l.symbol.split(':')[1]} ({t.strategy.id})\n"
                              f"Profit reached +{l.best:.0f}%. New stop ₹{l.entry * (1 + l.level / 100):.2f} (entry +{l.level:.0f}%, now ₹{l.last:.2f})",
                        live=(t.tier == "live"), kind="stock_move")
        if pct <= l.level:
            self._exit_leg(t, l, now, "stop hit" if l.level < 0 else f"trailing stop (+{l.level:.0f}% locked)")

    def _exit_leg(self, t, l, now, reason):
        if l.status != "open": return
        l.status, l.exit_reason, l.exit_time, l.exit = "closed", reason, now, l.last
        self.ledger.save(t)
        p = l.pnl(l.exit)
        self.notify(None, f"📈 STOCK · {'✅' if p > 0 else '⛔'} <b>EXIT</b> — {t.sym} {l.kind} {l.symbol.split(':')[1]} ({t.strategy.id}): {reason}\n"
                          f"₹{l.entry:.2f} → ₹{l.exit:.2f} ({p:+.1f}%, ₹{l.rs(l.exit):+,.0f}/lot)", live=(t.tier == "live"), kind="stock_exit")

    def end_of_day(self, now):
        for t in self.trades:
            for l in t.legs:
                if l.status == "open": self._exit_leg(t, l, now, "end of day")
        live = [t for t in self.trades if t.tier == "live"]
        if not live: return "Stocks: no real alerts today."
        out = []
        for kind in ("main", "runner"):
            ls = [l for t in live for l in t.legs if l.kind == kind]
            if ls:
                out.append(f"{kind} {len(ls)} trades, {sum(1 for l in ls if l.pnl(l.exit) > 0)} won, ₹{sum(l.rs(l.exit) for l in ls):+,.0f} per lot")
        return f"Stocks: {len(live)} real alerts · " + " · ".join(out)

    # ---- dashboard
    def snapshot(self, now):
        m = now.hour * 60 + now.minute - OPEN_M
        rows = []
        for t in self.trades:
            rows.append({"id": t.id, "strategy": t.strategy.id, "name": t.strategy.name, "tier": t.tier, "sym": t.sym,
                         "side": "CALL" if t.direction > 0 else "PUT", "time": t.signal_time.strftime("%H:%M"), "reason": t.reason,
                         "legs": [{"kind": l.kind, "symbol": l.symbol.split(":")[1], "lot": l.lot, "entry": l.entry, "now": l.last,
                                   "exit": l.exit, "status": l.status, "pnl": round(l.pnl(l.exit if l.status != "open" else None), 1),
                                   "cost": round(l.entry * l.lot), "over_budget": l.over_budget, "exit_reason": l.exit_reason} for l in t.legs]})
        return {"ready": self.ready, "breadth": round(self.book.breadth_now, 1), "movers": self.book.movers(m) if self.ready else [],
                "trades": rows, "budget": self.cfg["budget_per_lot"], "stocks": len(self.book.stocks)}
