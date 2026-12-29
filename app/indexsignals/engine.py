"""Live engine: turns closed candles into alerts and follows every trade to its exit.

Every few seconds (tick):
  1. live prices of NIFTY, SENSEX, VIX and of every option being followed (one Kite call)
  2. open trades: premium stop and step trail on the in-the-money leg (as tested) -> MOVE STOP / EXIT messages
  3. a few seconds after each minute closes: exact 1-minute candles from Kite, the Frame is rebuilt, and
       - minute strategies (Oops) are checked, index stops/targets are checked on that minute
       - when a 5-minute candle closed: strategy exits, then strategy entries
       - 15:15: everything still open is closed
Real ('live') strategies send Telegram messages; 'paper' ones are only recorded (dashboard + ledger).
"""
import copy
import html
import json
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import pandas as pd

from . import config
from .frame import Frame
from .instruments import Options, quote_name
from .market import Market, OPEN_MIN
from .strategies import load_all
from .strategies.base import trail_level, trail_text, scalp_exit_plan, uses_scalp_exit, scalp_exit_text

ARROW = {1: "🟢 BUY CALL", -1: "🔴 BUY PUT"}


CF_DEFAULT = {"on": True, "index": "NIFTY", "voters": ["N1", "N4", "N9", "N2R", "A5"], "specialists": ["A1", "N8"],
              "need": 2, "window": 30, "max_open": 2, "tier": "paper"}


@dataclass
class Leg:
    label: str
    symbol: str          # e.g. NFO:NIFTY25D0225800CE
    strike: float
    entry: float
    lot: int
    last: float = 0.0
    exit: float = 0.0


@dataclass
class BudgetLeg:
    """Low-price NIFTY option shown with each real alert (its own stop and trail, tracked separately)."""
    label: str           # "₹100–150" / "₹50–100"
    leg: Leg
    stop: float = 30.0
    step: float = 10.0
    gap: float = 6.0
    best: float = -1e9
    level: float = -30.0
    status: str = "open"
    exit_reason: str = ""
    exit_time: datetime = None
    ladder: tuple = None   # 🎯 legs follow the alert's own exits (ladder / fixed target)
    target: float = None
    silent: bool = False   # ATM-ref: recorded for comparison only (no Telegram, no alert line, no order button)

    def pnl(self, price=None):
        p = self.leg.last if price is None else price
        return (p - self.leg.entry) / self.leg.entry * 100 if self.leg.entry else 0.0


@dataclass
class Trade:
    id: int
    strategy: object
    index: str
    tier: str
    direction: int
    label: str
    reason: str
    k0: int
    signal_time: datetime
    spot: float
    expiry: object
    legs: dict
    stop: float
    step: float
    gap: float
    index_stop: float = None
    index_target: float = None
    stop_on_close: bool = False
    best: float = -1e9
    level: float = None          # current stop level in % of entry (negative = loss allowed)
    status: str = "open"
    exit_reason: str = ""
    exit_time: datetime = None
    i0: int = None
    extra: dict = field(default_factory=dict)
    budget: list = field(default_factory=list)
    ladder: tuple = None         # exits in force for this trade (strategy's own, or your live-scalp settings)
    target: float = None
    own_exit: bool = False       # True = your live-scalp stop / lock settings

    @property
    def ref(self):
        return self.legs.get("ITM") or self.legs.get("ATM")

    def pnl(self, leg, price=None):
        p = leg.last if price is None else price
        return (p - leg.entry) / leg.entry * 100 if leg.entry else 0.0


class Ledger:
    def __init__(self, path=None):
        self.path = path or config.DB_PATH
        con = sqlite3.connect(self.path, timeout=10)
        con.execute("""CREATE TABLE IF NOT EXISTS trades (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, strategy TEXT, name TEXT,
            idx TEXT, tier TEXT, direction INTEGER, label TEXT, reason TEXT, signal_time TEXT, spot REAL, expiry TEXT,
            atm_symbol TEXT, atm_entry REAL, atm_exit REAL, itm_symbol TEXT, itm_entry REAL, itm_exit REAL,
            stop REAL, step REAL, gap REAL, status TEXT, exit_time TEXT, exit_reason TEXT, atm_pnl REAL, itm_pnl REAL,
            atm_rs REAL, itm_rs REAL, lot INTEGER)""")
        con.execute("CREATE TABLE IF NOT EXISTS events (ts TEXT, trade_id INTEGER, kind TEXT, text TEXT)")
        con.execute("""CREATE TABLE IF NOT EXISTS budget (trade_id INTEGER, label TEXT, day TEXT, strategy TEXT, idx TEXT, symbol TEXT,
            lot INTEGER, entry REAL, exit REAL, pnl REAL, rs REAL, entry_time TEXT, exit_time TEXT, exit_reason TEXT, PRIMARY KEY (trade_id, label))""")
        con.execute("""CREATE TABLE IF NOT EXISTS fibtest (trade_id INTEGER PRIMARY KEY, day TEXT, strategy TEXT, idx TEXT, tier TEXT,
            direction INTEGER, target REAL, hit_time TEXT, real_pnl REAL, fib_pnl REAL, fib_exit_time TEXT, fib_reason TEXT)""")
        con.commit(); con.close()

    def _con(self):
        return sqlite3.connect(self.path, timeout=10)

    def orphans(self):
        con = self._con()
        rows = con.execute("SELECT id, day, atm_symbol, atm_entry, itm_symbol, itm_entry, lot FROM trades WHERE status='open'").fetchall()
        con.close(); return rows

    def close_orphan(self, tid, when, reason, atm=None, itm=None):
        """atm / itm: (exit price, pnl %, rs) or None (no price known - the row only stops being 'open')."""
        a = atm or (None, None, None); i = itm or (None, None, None)
        con = self._con()
        con.execute("""UPDATE trades SET status='closed', exit_time=?, exit_reason=?, atm_exit=?, atm_pnl=?, atm_rs=?, itm_exit=?,
            itm_pnl=?, itm_rs=? WHERE id=?""", (when, reason, *a, *i, tid))
        con.commit(); con.close()

    def new(self, t):
        a, i = t.legs.get("ATM"), t.legs.get("ITM")
        con = self._con()
        cur = con.execute("""INSERT INTO trades (day, strategy, name, idx, tier, direction, label, reason, signal_time, spot, expiry,
            atm_symbol, atm_entry, itm_symbol, itm_entry, stop, step, gap, status, lot) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (t.signal_time.strftime("%Y-%m-%d"), t.strategy.id, t.strategy.name, t.index, t.tier, t.direction, t.label, t.reason,
             t.signal_time.strftime("%Y-%m-%d %H:%M:%S"), t.spot, str(t.expiry), a.symbol if a else None, a.entry if a else None,
             i.symbol if i else None, i.entry if i else None, t.stop, t.step, t.gap, "open", (a or i).lot))
        con.commit(); tid = cur.lastrowid; con.close()
        return tid

    def close(self, t):
        a, i = t.legs.get("ATM"), t.legs.get("ITM")
        f = lambda leg: (leg.exit, t.pnl(leg, leg.exit), (leg.exit - leg.entry) * leg.lot - 60) if leg else (None, None, None)
        (ae, ap, ar), (ie, ip, ir) = f(a), f(i)
        con = self._con()
        con.execute("""UPDATE trades SET status='closed', exit_time=?, exit_reason=?, atm_exit=?, atm_pnl=?, atm_rs=?, itm_exit=?, itm_pnl=?, itm_rs=?
            WHERE id=?""", (t.exit_time.strftime("%Y-%m-%d %H:%M:%S"), t.exit_reason, ae, ap, ar, ie, ip, ir, t.id))
        con.commit(); con.close()

    def budget(self, t, b):
        con = self._con()
        done = b.status != "open"
        con.execute("INSERT OR REPLACE INTO budget VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (t.id, b.label, t.signal_time.strftime("%Y-%m-%d"), t.strategy.id, t.index, b.leg.symbol, b.leg.lot, b.leg.entry,
                     b.leg.exit if done else None, b.pnl(b.leg.exit) if done else None,
                     (b.leg.exit - b.leg.entry) * b.leg.lot - 60 * getattr(b, "lots", 1) if done else None, t.signal_time.strftime("%H:%M:%S"),
                     b.exit_time.strftime("%H:%M:%S") if done and b.exit_time else None, b.exit_reason or None))
        con.commit(); con.close()

    def fibtest(self, t, fb):
        con = self._con()
        con.execute("INSERT OR REPLACE INTO fibtest VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (t.id, t.signal_time.strftime("%Y-%m-%d"), t.strategy.id, t.index, t.tier, t.direction, fb["target"],
                     fb["hit_time"].strftime("%H:%M:%S") if fb["hit_time"] else None, t.pnl(t.ref, t.ref.exit), fb["pnl"],
                     fb["exit_time"].strftime("%H:%M:%S") if fb["exit_time"] else None, fb["reason"]))
        con.commit(); con.close()

    def event(self, now, tid, kind, text):
        con = self._con()
        con.execute("INSERT INTO events VALUES (?,?,?,?)", (now.strftime("%Y-%m-%d %H:%M:%S"), tid, kind, text))
        con.commit(); con.close()


class Engine:
    def __init__(self, kite, telegram=None, settings=None, clock=None, ledger=None):
        self.kite = kite
        self.settings = settings or config.load_settings()
        self.clock = clock or config.now_ist
        self.market = Market(kite, self.settings, clock=self.clock)
        self.telegram = telegram
        self.ledger = ledger or Ledger()
        self._close_orphans()
        self.strategies = load_all(self.settings)
        eng = self.settings.get("engine", {})
        self.max_stopouts = int(eng.get("max_stopouts_per_day", 0))     # 0 = never pause (user's choice)
        self.max_spread = float(eng.get("max_spread_pct", 5.0))
        self.use_official_close = bool(eng.get("use_official_close", False))   # strategies: previous close = official close
        bud = self.settings.get("budget", {})
        self.budget_bands = [(float(a), float(b)) for a, b in bud.get("bands", [[100, 150], [50, 100]])]   # one budget line per price band
        self.budget_exit = tuple(float(x) for x in bud.get("exit", [30, 10, 6]))   # stop %, trail step %, trail gap %
        self.budget_on = bool(bud.get("enabled", True))
        # 11-Dec (user): SENSEX alerts everywhere (live, paper, scalps) use ONE strike priced ₹180–250 - the most
        # liquid, fastest-moving one (nearest the money inside the band) - instead of ATM/ITM (~₹600 for SENSEX).
        self.strike_band = {k: tuple(float(x) for x in v) for k, v in self.settings.get("strike_band", {"SENSEX": [180, 250]}).items() if v}
        self.cf = {**CF_DEFAULT, **(self.settings.get("confluence") or {})}
        self.cf_seen = {}                    # (index, day) -> [(minute, direction, voter id)]
        # 22-Dec (user): NIFTY alerts carry ONE strike - ATM only (no ITM line, no 🎯, no 💰 budget lines). Auto orders
        # then take the ATM leg (autotrade falls back to the alert's own leg when its "leg" setting is missing).
        self.atm_only = set(self.settings.get("atm_only_indices", ["NIFTY"]))
        sw = self.settings.get("sweet", {})            # 🎯 line: Finest-style premium band, own index, same-day expiry allowed
        self.sweet_on = bool(sw.get("enabled", True))
        self.sweet_band = tuple(float(x) for x in sw.get("band", [200, 320]))
        self.sweet_lots = {k: int(v) for k, v in sw.get("lots", {"NIFTY": 2, "SENSEX": 5}).items()}
        self.sweet_same_day = bool(sw.get("same_day_expiry", True))
        self.memory = {s: {} for s in config.INDICES}
        self.frames = {}
        self.trades = []           # all trades today (open and closed)
        self.done_k = {}           # index -> last minute processed
        self.stopouts = 0
        self.gap_marks = {}        # index -> {'strike':, 'CE': (symbol, p0), 'PE': (...)}
        self.option_ltp = {}
        self.lock = threading.Lock()
        self.messages = []         # recent messages (dashboard)
        self.options = None
        self.today = None
        self.quote_pause = 1.0
        self.ticker = None                                    # live price stream (ticker.py), started in start()
        self.ticker_mode = str(self.settings.get("ticker", {}).get("mode", "compare")).lower()
        self._t_rest = 0.0; self._t_auto = 0.0; self._cmp = {"n": 0, "diffs": [], "ages": [], "missing": 0, "t_report": time.time()}
        self.auto = None
        try:                                                  # automatic orders (off / shadow / live) - never breaks the alerts
            from .autotrade import AutoTrader
            self.auto = AutoTrader(self.settings, self.clock, self._auto_notify, self._auto_price, self._auto_quote, kite=kite,
                                   db_path=self.ledger.path)
        except Exception as ex:
            print(f"[auto] not started: {type(ex).__name__}: {ex}")
        self.auto_index = None
        try:                                                  # 13-Dec: separate automatic-orders book for INDEX strategies
            from .autotrade import AutoTrader
            self.auto_index = AutoTrader(self.settings, self.clock, lambda text, tg: self._auto_notify(text, tg, kind="index_auto"),
                                         self._auto_price, self._auto_quote, kite=kite, db_path=self.ledger.path,
                                         book="index", ip_source=self.auto)
        except Exception as ex:
            print(f"[auto index] not started: {type(ex).__name__}: {ex}")
        self.stocks = None
        if self.settings.get("stocks", {}).get("enabled", True):
            try:
                from .stock_engine import StockEngine
                self.stocks = StockEngine(kite, self.clock, self.settings, self._notify)
            except Exception as ex:
                print(f"[stocks] not started: {ex}")

    # ------------------------------------------------------------------ setup
    def start(self):
        self._t_start = time.time()
        print("Loading 1-minute history...")
        self.market.warmup()
        self.today = self.clock().date()
        self.options = Options(self.kite, self.today).load()
        if self.stocks is not None:
            def _start_stocks():
                try:
                    print("Loading F&O stocks in the background (index alerts are already running)...", flush=True)
                    self.stocks.start()
                except Exception as ex:
                    print(f"[stocks] start failed: {type(ex).__name__}: {ex}", flush=True); self.stocks.ready = False
            threading.Thread(target=_start_stocks, daemon=True, name="stocks-start").start()
        self._start_ticker()
        live = sorted({f"{s.id}" for s in self.strategies for i in s.indices if s.tier(i) == "live"})
        paper = sorted({f"{s.id}" for s in self.strategies for i in s.indices if s.tier(i) == "paper"})
        print(f"Strategies - real alerts: {', '.join(live)} | paper: {', '.join(paper)}")
        self._notify(None, f"▶️ IndexSignals started {self.clock():%d-%b %H:%M}. Real alerts: {', '.join(live)}.", live=True, kind="info")

    # ------------------------------------------------------------------ live price stream
    def _start_ticker(self):
        if self.ticker_mode not in ("compare", "on"): return
        tok = getattr(self.kite, "access_token", None)
        if not tok: return
        try:
            from .ticker import KiteTicker
            self.ticker = KiteTicker(self.kite.api_key, tok, log=lambda m: print(m, flush=True), on_order=self._on_order_update).start()
            idx = {config.INDICES[s]["quote"]: config.INDICES[s]["token"] for s in config.INDICES}
            idx[config.VIX["quote"]] = config.VIX["token"]
            self.ticker.want(idx)
            print(f"[ticker] live price stream: {self.ticker_mode} mode", flush=True)
            if self.ticker_mode == "on":
                threading.Thread(target=self._fast_loop, daemon=True, name="fast-orders").start()
        except Exception as ex:
            print(f"[ticker] not started: {type(ex).__name__}: {ex}", flush=True); self.ticker = None

    def _streaming(self):
        return self.ticker is not None and self.ticker_mode == "on" and self.ticker.healthy()

    def _on_order_update(self, d, received):
        """Kite order update (postback) - logged with the second it arrived, so it can be compared with the order book."""
        try:
            self.ledger.event(self.clock(), None, "ws_order",
                              f"{d.get('order_id')} {d.get('status')} {d.get('tradingsymbol')} filled {d.get('filled_quantity')} "
                              f"avg {d.get('average_price')} at {time.strftime('%H:%M:%S', time.localtime(received))}")
        except Exception:
            pass

    def _fast_loop(self):
        """'on' mode: real orders are managed every ~0.5 s with streamed prices, and at once when Kite reports an order update."""
        tk = self.ticker
        while True:
            hit = tk.order_event.wait(0.5)
            if hit: tk.order_event.clear()
            try:
                now = self.clock(); mins = now.hour * 60 + now.minute
                if mins < OPEN_MIN or mins > 15 * 60 + 31 or not any(a.active() for a in self._books()) or not tk.healthy():
                    continue
                for s in set().union(*[a.symbols() for a in self._books()]):
                    px = tk.price(s)
                    if px: self.option_ltp[s] = px
                if hit or time.time() - self._t_auto >= 1.0:
                    self._t_auto = time.time()
                    self._auto("tick", now)
            except Exception as ex:
                print(f"[fast] {type(ex).__name__}: {ex}", flush=True); time.sleep(2)

    def _compare_prices(self, prices, now):
        """'compare' mode: how fresh and how close the streamed prices are to the normal price calls."""
        c = self._cmp
        for name, px in prices.items():
            t = self.ticker.last.get(name)
            if not t or not px:
                c["missing"] += 1; continue
            c["n"] += 1
            c["diffs"].append(abs(t["ltp"] - px) / px * 100); c["ages"].append(time.time() - t["received"])
        c["diffs"] = c["diffs"][-5000:]; c["ages"] = c["ages"][-5000:]
        if time.time() - c["t_report"] >= 1800:
            c["t_report"] = time.time(); self._ticker_report(now)

    def ticker_summary(self):
        if self.ticker is None: return "live price stream: off"
        s = self.ticker.status(); c = self._cmp
        txt = (f"live price stream ({self.ticker_mode}): {'connected' if s['connected'] else 'NOT connected'}, {s['symbols']} symbols, "
               f"{s['ticks']} prices, {s['order_updates']} order updates, {s['reconnects']} reconnects")
        if c["n"]:
            d = np.array(c["diffs"]); a = np.array(c["ages"])
            txt += (f"; vs normal calls: same price {np.mean(d < 0.05) * 100:.0f}%, median diff {np.median(d):.2f}%, "
                    f"stream age median {np.median(a):.1f}s (max {a.max():.1f}s), {c['missing']} without stream price")
        if s["error"] and not s["connected"]: txt += f"; last problem: {s['error']}"
        return txt

    def _ticker_report(self, now):
        try:
            txt = self.ticker_summary(); print(f"[ticker] {txt}", flush=True); self.ledger.event(now, None, "ticker", txt)
        except Exception as ex:
            print(f"[ticker] report: {ex}", flush=True)

    # ------------------------------------------------------------------ messages
    def _notify(self, trade, text, live, kind):
        now = self.clock()
        if trade is not None and getattr(trade.strategy, "section", "index") == "scalp":
            kind = "scalp_" + kind; text = "⚡ SCALP · " + text.replace("🔷 INDEX · ", "")
        with self.lock:
            self.messages.append((now, kind, text, live))
            self.messages = self.messages[-300:]
        print(f"[{now:%H:%M:%S}] {'' if live else '(paper) '}{text}\n", flush=True)
        if trade is not None:
            self.ledger.event(now, trade.id, kind, text)
        if live and self.telegram is not None and self.telegram.ready:
            self.telegram.send(text)

    # ------------------------------------------------------------------ morning check (one Telegram message)
    def _health(self, now):
        ok, bad = [], []
        px = {s: self.market.ltp.get(s, (None, None)) for s in ("NIFTY", "SENSEX")}
        fresh = all(v[0] and v[1] and (now - v[1]).total_seconds() < 60 for v in px.values())
        (ok if fresh else bad).append("Kite prices " + " · ".join(f"{s} {v[0]:,.1f}" if v[0] else f"{s} –" for s, v in px.items()))
        m1 = self.market.m1.get("NIFTY")
        n_today = int((m1.index.normalize() == pd.Timestamp(now.date())).sum()) if m1 is not None and len(m1) else 0
        (ok if n_today >= 1 else bad).append(f"today's 1-min candles: {n_today}")
        if self.stocks is not None:
            if self.stocks.ready: ok.append(f"stocks: {len(self.stocks.book.stocks)} F&O stocks ready")
            else: bad.append("stocks section not ready yet (still loading or failed - see the app window)")
        for a in self._books():
            nm = "index auto orders" if a.book == "index" else "scalp auto orders"
            if a.mode == "live":
                ipok = a._ip_ok()
                (ok if ipok and not a.halted else bad).append(f"{nm} LIVE ({', '.join(a.cfg['strategies']) or 'no strategies'}, {a.cfg.get('lots', 1)} lot) - "
                                                               + (f"IP OK ({a._ip[1]})" if ipok else f"this PC is on IP {a._ip[1]}, registered: {', '.join(a.allowed_ips()) or '(none)'}")
                                                               + (f" - HALTED: {a.halted}" if a.halted else ""))
            else:
                ok.append(f"{nm}: {a.mode}")
        if self.ticker is not None:
            (ok if self.ticker.connected or self.ticker_mode != "on" else bad).append(self.ticker_summary())
        txt = ("✅ Morning check OK" if not bad else "⚠️ Morning check: PROBLEM") + f" {now:%H:%M}\n" + \
              "\n".join([f"⚠️ {x}" for x in bad] + [f"✔ {x}" for x in ok])
        self._notify(None, txt, live=True, kind="info")

    # ------------------------------------------------------------------ automatic orders: adapters
    def _auto_notify(self, text, telegram, kind="scalp_auto"):
        now = self.clock()
        with self.lock:
            self.messages.append((now, kind, text, telegram))
            self.messages = self.messages[-300:]
        print(f"[{now:%H:%M:%S}] {text}\n", flush=True)
        self.ledger.event(now, None, "auto", text)
        if telegram and self.telegram is not None and self.telegram.ready:
            self.telegram.send(text)

    def _auto_price(self, symbol):
        if self._streaming():
            px = self.ticker.price(symbol)
            if px: return px
        return self.option_ltp.get(symbol)

    def _auto_quote(self, symbol):
        if self._streaming():
            t = self.ticker.get(symbol, 2.0)
            if t and t["bid"] > 0 and t["ask"] > 0:
                self.option_ltp[symbol] = t["ltp"]
                return t["ltp"], t["bid"], t["ask"]
        q = self.kite.quote([symbol]).get(symbol, {})
        if self.ticker is not None and q.get("instrument_token"):
            self.ticker.want({symbol: q["instrument_token"]})
        depth = q.get("depth", {})
        bid = float((depth.get("buy") or [{}])[0].get("price") or 0); ask = float((depth.get("sell") or [{}])[0].get("price") or 0)
        ltp = float(q.get("last_price") or 0)
        if ltp: self.option_ltp[symbol] = ltp
        return ltp, bid, ask

    def _guard(self, name, fn, *a):
        """Run one part of the minute loop; an error is reported (once a minute) but never blocks the rest of the loop."""
        try:
            fn(*a)
        except Exception as ex:
            key = (name, type(ex).__name__, time.strftime("%H:%M"))
            if getattr(self, "_guard_last", None) != key:
                self._guard_last = key
                print(f"[{name}] {type(ex).__name__}: {ex}", flush=True)
                try: self.ledger.event(self.clock(), None, "error", f"{name}: {type(ex).__name__}: {ex}"[:300])
                except Exception: pass

    def _books(self):
        return [a for a in (self.auto, getattr(self, "auto_index", None)) if a is not None]

    def _close_orphans(self):
        """29-Dec: an alert still 'open' in the database belongs to an earlier copy of the app (closed, crashed or restarted -
        the engine keeps open alerts in memory only). Today's ones are closed at the current option price (marked 'app
        restarted'), older ones are closed without a price, so reviews and the dashboard never count them as open."""
        try:
            rows = self.ledger.orphans()
        except Exception as ex:
            print(f"[engine] orphan check failed: {ex}"); return
        if not rows: return
        now = self.clock(); today = now.strftime("%Y-%m-%d"); when = now.strftime("%Y-%m-%d %H:%M:%S")
        names = sorted({x for r in rows if r[1] == today for x in (r[2], r[4]) if x})
        ltp = {}
        if names:
            try: ltp = {k: v.get("last_price") for k, v in self.kite.quote(names).items()}
            except Exception as ex: print(f"[engine] orphan prices: {ex}")
        def leg(sym, entry, lot):
            px = ltp.get(sym) if sym else None
            if not px or not entry: return None
            return (px, round((px / entry - 1) * 100, 2), round((px - entry) * lot - 60, 2))
        n = 0
        for tid, day, asym, aent, isym, ient, lot in rows:
            if day == today:
                self.ledger.close_orphan(tid, when, "app restarted - closed at the restart price", leg(asym, aent, lot or 1), leg(isym, ient, lot or 1))
            else:
                self.ledger.close_orphan(tid, when, "app was stopped - no exit price")
            n += 1
        print(f"[engine] closed {n} alert(s) left open by an earlier copy of the app")

    def book_for(self, t):
        """Scalp alerts -> the scalp book, index alerts (incl. CF) -> the index book."""
        return self.auto if getattr(t.strategy, "section", "index") == "scalp" else getattr(self, "auto_index", None)

    def _auto(self, fn, *a):
        books = [self.book_for(a[0])] if fn in ("on_signal", "on_trade_exit") else self._books()
        for b in books:
            if b is None: continue
            try:
                getattr(b, fn)(*a)
            except Exception as ex:
                print(f"[auto {b.book}] {fn}: {type(ex).__name__}: {ex}", flush=True)

    # ------------------------------------------------------------------ main loop
    def run(self, stop_event=None):
        self.start()
        poll = self.settings["market"]["poll_seconds"]
        while not (stop_event and stop_event.is_set()):
            try:
                self.tick(self.clock())
            except Exception as ex:
                print(f"[engine] {type(ex).__name__}: {ex}", flush=True)
                time.sleep(5)
            now = self.clock()
            if now.hour * 60 + now.minute > 15 * 60 + 35:
                self.end_of_day(); break
            if self._market_closed_today(now):
                self._notify(None, f"⏸️ No trading on {now:%d-%b} (market holiday). IndexSignals stopped for today.", live=True, kind="info")
                break
            time.sleep(poll)

    def _market_closed_today(self, now):
        """True on an exchange holiday: by 09:35 Kite still has no candle for today."""
        if now.hour * 60 + now.minute < 9 * 60 + 35:
            return False
        m1 = self.market.m1.get("NIFTY")
        return m1 is None or len(m1) == 0 or m1.index[-1].date() != now.date()

    def tick(self, now):
        mins = now.hour * 60 + now.minute
        if mins < OPEN_MIN or mins > 15 * 60 + 31:
            return
        names = [self.market.quote_name(s) for s in self.market.SYMS]
        opts = {l.symbol for t in self.trades if t.status == "open" for l in t.legs.values()}
        opts |= {b.leg.symbol for t in self.trades for b in t.budget if b.status == "open"}
        if self.stocks is not None and self.stocks.ready:
            opts |= self.stocks.leg_symbols()
        for a in self._books():
            opts |= a.symbols()
        for m in self.gap_marks.values():
            opts |= {m["CE"][0], m["PE"][0]}
        allnames = names + sorted(opts)
        tk = self.ticker
        if tk is not None:
            toks = getattr(self.kite, "tokens", {})
            tk.want({n: toks.get(n) for n in allnames if toks.get(n)})
        streaming = self._streaming()
        if not streaming or time.time() - self._t_rest >= 5 or any(tk.price(n) is None for n in allnames):
            prices = self.kite.ltp(allnames); self._t_rest = time.time()      # normal price call (backup when streaming)
            if tk is not None and self.ticker_mode == "compare":
                self._compare_prices(prices, now)
        else:
            prices = {}
        if streaming:
            for n in allnames:
                px = tk.price(n)
                if px: prices[n] = px                                         # fresher than the normal call
        for s in self.market.SYMS:
            q = self.market.quote_name(s)
            if q in prices: self.market.ltp[s] = (prices[q], now)
        for o in opts:
            if o in prices: self.option_ltp[o] = prices[o]
        self._guard("premiums", self._manage_premiums, now)
        if not streaming: self._auto("tick", now)                             # streaming: the fast loop manages orders
        self._guard("budget", self._manage_budget, now)
        self._guard("gap marks", self._gap_marking, now)
        if self.stocks is not None and self.stocks.ready:
            try:
                self.stocks.on_prices(prices, now)
                self.stocks.tick(now, self._nifty_chg(now))
            except Exception as ex:
                print(f"[stocks] {type(ex).__name__}: {ex}", flush=True)
        if not getattr(self, "_health_sent", False) and mins >= 9 * 60 + 17 and time.time() - getattr(self, "_t_start", 0) >= 180:
            self._health_sent = True
            try: self._health(now)
            except Exception as ex: print(f"[health] {ex}")
        delay = self.settings["market"]["candle_fetch_delay_seconds"]
        key = (now.hour, now.minute)
        if now.second >= delay and getattr(self, "_last_refresh", None) != key:
            self._last_refresh = key
            self.market.refresh_today()
            self._on_new_minutes(now)

    def _nifty_chg(self, now):
        """NIFTY % change from the official previous close (falls back to the last candle of the previous day)."""
        ltp = self.market.ltp.get("NIFTY", (None,))[0]
        if ltp is None: return None
        pc = None
        if hasattr(self.market, "prev_official_close"):
            pc = self.market.prev_official_close("NIFTY", now.date())
        if not pc:
            m1 = self.market.m1.get("NIFTY")
            if m1 is not None and len(m1):
                prev = m1[m1.index.normalize() < pd.Timestamp(now.date())]
                pc = float(prev.c.iloc[-1]) if len(prev) else None
        return (ltp / pc - 1) * 100 if pc else None

    # ------------------------------------------------------------------ candles -> strategies
    def _rebuild(self):
        vix = self.market.m1.get("VIX")
        for s in config.INDICES:
            dcl = getattr(self.market, "day_close", {}).get(s) if self.use_official_close else None
            f = Frame(s, self.market.m1[s], vix, day_close=dcl)
            f.memory = self.memory[s]
            if self.stocks is not None and self.stocks.ready:      # breadth for the IX strategy (today only)
                book, today = self.stocks.book, self.today
                f.breadth = lambda d, k, f=f, book=book, today=today: book.breadth_at(k) if f.days[d].date() == today else None
            self.frames[s] = f
        self.frames["NIFTY"].other, self.frames["SENSEX"].other = self.frames["SENSEX"], self.frames["NIFTY"]

    def _on_new_minutes(self, now):
        self._rebuild()
        for sym, f in self.frames.items():
            d = len(f.days) - 1
            if f.days[d].date() != self.today: continue
            o, h, l, c, mins = f.minute_data(d)
            if sym not in self.done_k:
                # started after the open: run the rules over the minutes already gone, silently (no stale alerts),
                # so once-a-day set-ups that already happened are not alerted late
                self.done_k[sym] = int(mins[-1])
                for k in mins[:-1]:
                    for s_ in self.strategies:
                        if sym in s_.indices and s_.uses_minutes and not getattr(s_, "uses_option_prices", False):
                            s_.minute_entries(f, d, int(k))
                if len(mins) > 2:
                    self._notify(None, f"{sym}: started at {now:%H:%M}; set-ups before then are not alerted.", live=False, kind="info")
                continue
            last = self.done_k[sym]
            new_k = [int(k) for k in mins if k > last]
            if not new_k: continue
            self.done_k[sym] = new_k[-1]
            for k in new_k:
                self._index_exits(f, d, k, now)
                for s in self.strategies:
                    if sym in s.indices and s.uses_minutes and not getattr(s, "uses_option_prices", False):
                        for sig in s.minute_entries(f, d, k):
                            self._enter(s, f, sig, k, None, now)
            # 5-minute candles that closed among the new minutes
            bars = np.flatnonzero((f.day == d) & np.isin(f.kclose, new_k))
            for i in bars:
                k = int(f.kclose[i])
                for t in self._open(sym):
                    if t.i0 is not None and not (t.own_exit and getattr(t.strategy, "section", "index") != "scalp") \
                            and t.strategy.exit_now(f, i, t):
                        self._exit(t, now, "strategy exit")
                for s in self.strategies:
                    if sym in s.indices and not s.uses_minutes and s.first_k <= k <= s.last_k:
                        for sig in s.entries(f, i):
                            self._enter(s, f, sig, k, i, now)
            if new_k[-1] >= 360:
                for t in self._open(sym):
                    self._exit(t, now, "15:15 time exit")

    def _open(self, sym=None):
        return [t for t in self.trades if t.status == "open" and (sym is None or t.index == sym)]

    # ------------------------------------------------------------------ entries
    def _enter(self, s, f, sig, k, i, now):
        sym = f.sym; tier = s.tier(sym)
        if not getattr(s, "allow_stack", False) and any(t.strategy.id == s.id and t.index == sym and (t.direction == sig.direction or s.one_at_a_time) for t in self._open(sym)):
            return
        if self.max_stopouts and self.stopouts >= self.max_stopouts and tier == "live":
            tier = "paper"
        lead = None
        if tier == "live":
            lead = next((t for t in self._open(sym) if t.tier == "live" and t.direction == sig.direction
                         and getattr(t.strategy, "section", "index") == getattr(s, "section", "index")), None)
            if lead is not None:
                tier = "confirm"       # same index & direction already in a real trade: tracked, one short note only
        spot = self.market.ltp.get(sym, (float(f.c[-1]),))[0]
        if "strike" in sig.extra:
            typ = "CE" if sig.direction > 0 else "PE"
            exp = self.options.expiry_for(sym, False)
            atm = self.options.contract(sym, exp, sig.extra["strike"], typ)
            step = config.INDICES[sym]["step"]
            itm = self.options.contract(sym, exp, sig.extra["strike"] - step if sig.direction > 0 else sig.extra["strike"] + step, typ)
            contracts = {k_: v for k_, v in (("ATM", atm), ("ITM", itm)) if v}
        else:
            exp, contracts = self.options.pick(sym, spot, sig.direction, s.next_week_on_expiry)
        if sym in self.atm_only:
            contracts = {k_: v for k_, v in contracts.items() if k_ == "ATM"}
        if not contracts:
            print(f"[engine] no option contracts found for {sym} {exp}"); return
        band = self.strike_band.get(sym)
        atm_ref = contracts.get("ATM") if band else None      # the true ATM, kept silently to compare with the banded strike
        if band:
            c = self._band_contract(sym, exp, sig.direction, spot, band)
            if c is None:
                self._notify(None, f"Skipped {s.id} {sym}: no liquid {sym} strike priced ₹{band[0]:.0f}–{band[1]:.0f} right now", live=False, kind="skip")
                return
            contracts = {"ATM": c}
        names = {lab: quote_name(c) for lab, c in contracts.items()}
        q = self.kite.quote(list(names.values()))
        time.sleep(self.quote_pause)                     # Kite allows about one quote call per second
        legs = {}; spreads = []
        for lab, name in names.items():
            d = q.get(name, {})
            ltp = float(d.get("last_price") or 0)
            depth = d.get("depth", {})
            bid = float((depth.get("buy") or [{}])[0].get("price") or 0); ask = float((depth.get("sell") or [{}])[0].get("price") or 0)
            entry = ask if ask > 0 else ltp
            if entry <= 0: continue
            if bid > 0 and ask > 0: spreads.append((ask - bid) / ((ask + bid) / 2) * 100)
            shown = f"₹{band[0]:.0f}–{band[1]:.0f}" if band else lab
            legs[lab] = Leg(shown, name, float(contracts[lab]["strike"]), entry, int(float(contracts[lab].get("lot_size") or self.options.lot.get(sym, 1))), last=ltp or entry)
        if not legs: return
        spread = max(spreads) if spreads else 0.0
        if spread > self.max_spread:
            self._notify(None, f"Skipped {s.id} {sym}: option spread {spread:.1f}% too wide", live=False, kind="skip"); return
        stop, step, gap = s.exit_rule(sym)
        ladder, target, own = getattr(s, "trail_ladder", None), getattr(s, "premium_target", None), False
        if uses_scalp_exit(s):     # 14-Dec night: ALL scalps (live, paper, auto orders) follow your exits, except SC9 / EX1
            plan = scalp_exit_plan(self._scalp_exit_cfg())
            if plan: (stop, step, gap, ladder, target), own = plan, True
        if getattr(s, "section", "index") != "scalp":            # 13-Dec: ALL index trades (live, paper, CF) - your settings only
            plan = scalp_exit_plan(self._index_exit_cfg())
            if plan:
                (stop, step, gap, ladder, target), own = plan, True
                sig.index_stop = sig.index_target = None; sig.stop_on_close = False
        t = Trade(0, s, sym, tier, sig.direction, sig.label, sig.reason, k, now, spot, exp, legs, stop, step, gap,
                  sig.index_stop, sig.index_target, sig.stop_on_close, i0=i, extra=sig.extra, ladder=ladder, target=target, own_exit=own)
        t.level = -stop
        t.id = self.ledger.new(t)
        self.trades.append(t)
        for l in legs.values(): self.option_ltp[l.symbol] = l.last
        if tier == "live" and self.sweet_on and not band and sym not in self.atm_only:   # banded index: own strike is the cheap one
            try:
                self._pick_sweet(t, s)
            except Exception as ex:
                print(f"[sweet] {ex}")
        if tier == "live" and self.budget_on and not band and sym not in self.atm_only:
            try:
                self._pick_budget(t, s)
            except Exception as ex:
                print(f"[budget] {ex}")
        if band and atm_ref is not None:
            try:
                self._pick_atm_ref(t, atm_ref, exp)
            except Exception as ex:
                print(f"[atm-ref] {ex}")
        if tier == "confirm":
            self._notify(t, f"➕ {s.title} also agrees: {sym} {'CALL' if sig.direction > 0 else 'PUT'} "
                            f"(already in trade from {lead.strategy.id} at {lead.signal_time:%H:%M}). {html.escape(sig.reason, quote=False)}", live=True, kind="confirm")
        else:
            self._notify(t, self._entry_text(t, spread), live=(tier == "live"), kind="entry")
            self._auto("on_signal", t, now)
        if not getattr(s, "allow_stack", False):
            try:
                self._confluence(s, f, sig, k, i, now)
            except Exception as ex:
                print(f"[confluence] {type(ex).__name__}: {ex}", flush=True)

    def _band_contract(self, ix, exp, direction, spot, band):
        """The strike priced inside `band` (ask) that is nearest the money (moves fastest), with a spread within the
        limit and open interest; ties -> more volume. None if no strike qualifies."""
        step = config.INDICES[ix]["step"]; atm = round(spot / step) * step
        typ = "CE" if direction > 0 else "PE"
        cands = []
        for j in range(-3, 21):                      # 3 in-the-money .. 20 out-of-the-money
            k = atm + j * step if direction > 0 else atm - j * step
            c = self.options.contract(ix, exp, k, typ)
            if c: cands.append((k, c))
        if not cands: return None
        q = self.kite.quote([quote_name(c) for _, c in cands])
        time.sleep(self.quote_pause)
        lo, hi = band; ok = []
        for k, c in cands:
            d = q.get(quote_name(c), {}); depth = d.get("depth", {})
            bid = float((depth.get("buy") or [{}])[0].get("price") or 0); ask = float((depth.get("sell") or [{}])[0].get("price") or 0)
            px = ask if ask > 0 else float(d.get("last_price") or 0)
            spread = (ask - bid) / ((ask + bid) / 2) * 100 if bid > 0 and ask > 0 else 99.0
            if lo <= px <= hi and spread <= self.max_spread and float(d.get("oi") or 0) > 0:
                ok.append((abs(k - spot), -float(d.get("volume") or 0), c))
        return min(ok, key=lambda x: (x[0], x[1]))[2] if ok else None

    def _confluence(self, s, f, sig, k, i, now):
        """CF - Confluence (NIFTY): one combined alert when 2+ DIFFERENT voters (N1, N4, N9, N2R, A5) gave the same side
        within 30 minutes (this one included); the specialists A1 and N8 pass alone. At most 2 CF trades open. Each CF trade
        copies the triggering strategy's option, stop / trail and strategy exit. 5 yrs real prices: 841 trades, 69% won,
        Rs260/lot, 6/6 years. Tier from settings "confluence" (default paper)."""
        c = self.cf
        sym = f.sym
        if not c.get("on") or sym != c["index"]: return
        voters, spec = list(c["voters"]), list(c["specialists"])
        if s.id not in voters and s.id not in spec: return
        seen = self.cf_seen.setdefault((sym, now.date()), [])
        if s.id in voters:
            seen.append((int(k), sig.direction, s.id))
            agree = sorted({v for kk, dd, v in seen if dd == sig.direction and int(k) - kk <= int(c["window"])})
            if len(agree) < int(c["need"]): return
            why = f"{len(agree)} strategies agree ({' + '.join(agree)}) within {int(c['window'])} min"
        else:
            why = f"{s.id} on its own (pays alone on 5 yrs)"
        if sum(1 for t in self._open(sym) if t.strategy.id == "CF") >= int(c["max_open"]): return
        p = copy.copy(s)
        p.id, p.name, p.allow_stack, p.cf_trigger = "CF", "Confluence", True, s.id
        p.tiers = {sym: c.get("tier", "paper")}
        sig2 = copy.copy(sig)
        sig2.reason = f"{why}. Trigger {s.id}: {sig.reason}"
        self._enter(p, f, sig2, k, i, now)

    def _index_exit_cfg(self):
        """Index stop / lock settings: the index auto book's (dashboard Save applies at once), else settings.json."""
        a = getattr(self, "auto_index", None)
        if a is not None and getattr(a, "cfg", None) is not None: return a.cfg.get("index_exit")
        from .autotrade import INDEX_DEFAULTS
        return (self.settings.get("auto_index") or {}).get("index_exit", INDEX_DEFAULTS["index_exit"])

    def _scalp_auto_ids(self):
        """Scalp strategies ticked for automatic orders (their trades are real trades even when the alert itself is paper)."""
        a = getattr(self, "auto", None)
        cfg = a.cfg if a is not None and getattr(a, "cfg", None) is not None else (self.settings.get("auto") or {})
        return set(cfg.get("strategies") or [])

    def _scalp_exit_cfg(self):
        """Live-scalp stop / lock settings: the running auto-trader's (Save on the dashboard applies at once), else settings.json."""
        a = getattr(self, "auto", None)
        if a is not None and getattr(a, "cfg", None) is not None: return a.cfg.get("scalp_exit")
        return (self.settings.get("auto") or {}).get("scalp_exit")

    # ------------------------------------------------------------------ silent ATM reference (banded indices)
    def _pick_atm_ref(self, t, c, exp):
        """Background record of the ATM option for a banded alert: same entry time and the alert's own stop / trail /
        target on its own premium, closed with the alert. Never sent to Telegram, never shown on the alert, no orders."""
        name = quote_name(c)
        if name == t.ref.symbol: return
        d = self.kite.quote([name]).get(name, {})
        time.sleep(self.quote_pause)
        ltp = float(d.get("last_price") or 0)
        ask = float((d.get("depth", {}).get("sell") or [{}])[0].get("price") or 0)
        px = ask if ask > 0 else ltp
        if px <= 0: return
        leg = Leg("ATM-ref", name, float(c["strike"]), px, self.options.lot_for(t.index, exp), last=ltp or px)
        b = BudgetLeg("ATM-ref", leg, t.stop, t.step, t.gap, level=-t.stop, silent=True,
                      ladder=t.ladder, target=t.target)
        t.budget.append(b)
        self.option_ltp[name] = leg.last
        self.ledger.budget(t, b)

    # ------------------------------------------------------------------ 🎯 line: premium ₹200–320 like the Finest platform
    def _pick_sweet(self, t, s):
        """The alert's own index; nearest expiry INCLUDING today on expiry day (same-day options move fastest); the strike nearest
        to ATM whose ask is inside the band (in-the-money on expiry day, out-of-the-money for SENSEX on other days); lots sized for ₹30–50k (SENSEX 5, NIFTY 2). Tracked with the
        alert's own stop/trail so it compares directly with ATM/ITM."""
        ix = t.index
        spot = self.market.ltp.get(ix, (None,))[0]
        if spot is None: return
        exp = self.options.expiry_for(ix, not self.sweet_same_day)
        step = config.INDICES[ix]["step"]; atm = round(spot / step) * step
        typ = "CE" if t.direction > 0 else "PE"
        cands = []
        for j in range(-10, 12):                      # 10 out-of-the-money .. 11 in-the-money (SENSEX ATM is ~₹600 off expiry day)
            k = atm - j * step if t.direction > 0 else atm + j * step
            c = self.options.contract(ix, exp, k, typ)
            if c: cands.append((k, quote_name(c)))
        if not cands: return
        q = self.kite.quote([n for _, n in cands])
        time.sleep(self.quote_pause)
        lo, hi = self.sweet_band; mid = (lo + hi) / 2; ok = []
        for k, n in cands:
            d = q.get(n, {}); depth = d.get("depth", {})
            bid = float((depth.get("buy") or [{}])[0].get("price") or 0); ask = float((depth.get("sell") or [{}])[0].get("price") or 0)
            ltp = float(d.get("last_price") or 0); oi = float(d.get("oi") or 0)
            px = ask if ask > 0 else ltp
            spread = (ask - bid) / ((ask + bid) / 2) * 100 if bid > 0 and ask > 0 else 99.0
            if lo <= px <= hi and spread <= self.max_spread and oi > 0: ok.append((abs(k - spot), abs(px - mid), k, n, px, ltp))
        if not ok: return
        _, _, k, n, px, ltp = min(ok)                 # nearest to ATM inside the band
        lots = self.sweet_lots.get(ix, 1); lot = self.options.lot_for(ix, exp)
        leg = Leg(f"🎯 ₹{lo:.0f}–{hi:.0f}", n, float(k), px, lot * lots, last=ltp or px)
        b = BudgetLeg(leg.label, leg, t.stop, t.step, t.gap, level=-t.stop,
                      ladder=t.ladder, target=t.target)
        b.lots = lots; b.same_day = (exp == self.options.today)
        t.budget.append(b)
        self.option_ltp[n] = leg.last
        self.ledger.budget(t, b)

    # ------------------------------------------------------------------ budget options (low-price NIFTY strikes)
    def _pick_budget(self, t, s):
        """For each price band (₹100–150, ₹50–100): the NIFTY strike nearest to ATM whose ask is inside the band, with a spread within the limit and open interest. SENSEX alerts also use NIFTY (the two move together)."""
        ix = "NIFTY"
        held = next((o for o in self.trades if o is not t and o.direction == t.direction
                     and any(b.status == "open" and not b.silent and not b.label.startswith("🎯") for b in o.budget)), None)
        if held is not None:          # NIFTY and SENSEX alerts together: one budget trade, not two of the same option
            t.extra = {**(t.extra or {}), "budget_note": f"💰 Budget: already running from {held.index} {held.strategy.id} at {held.signal_time:%H:%M} (no new budget trade)"}
            return
        spot = self.market.ltp.get(ix, (None,))[0]
        if spot is None: return
        exp = self.options.expiry_for(ix, s.next_week_on_expiry)
        step = config.INDICES[ix]["step"]; atm = round(spot / step) * step
        typ = "CE" if t.direction > 0 else "PE"
        cands = []
        for j in range(-4, 25):          # a few in-the-money strikes too (near expiry even ATM can be under ₹100)
            k = atm + j * step if t.direction > 0 else atm - j * step
            c = self.options.contract(ix, exp, k, typ)
            if c: cands.append((k, quote_name(c)))
        if not cands: return
        q = self.kite.quote([n for _, n in cands])
        time.sleep(self.quote_pause)
        info = []
        for k, n in cands:
            d = q.get(n, {}); depth = d.get("depth", {})
            bid = float((depth.get("buy") or [{}])[0].get("price") or 0); ask = float((depth.get("sell") or [{}])[0].get("price") or 0)
            ltp = float(d.get("last_price") or 0); oi = float(d.get("oi") or 0)
            px = ask if ask > 0 else ltp
            spread = (ask - bid) / ((ask + bid) / 2) * 100 if bid > 0 and ask > 0 else 99.0
            info.append((k, n, px, ltp, spread, oi))
        stop, stp, gap = (t.stop, t.step, t.gap) if t.own_exit else self.budget_exit
        for lo, hi in sorted(self.budget_bands, reverse=True):
            # nearest to ATM whose price is inside the band (prices fall as strikes move out of the money)
            ok = [x for x in info if lo <= x[2] <= hi and x[4] <= self.max_spread and x[5] > 0]
            pick = min(ok, key=lambda x: abs(x[0] - spot)) if ok else None
            if pick is None: continue
            k, n, px, ltp, spread, oi = pick
            leg = Leg(f"₹{lo:.0f}–{hi:.0f}", n, float(k), px, self.options.lot_for(ix, exp), last=ltp or px)
            b = BudgetLeg(leg.label, leg, stop, stp, gap, level=-stop, ladder=t.ladder if t.own_exit else None)
            t.budget.append(b)
            self.option_ltp[n] = leg.last
            self.ledger.budget(t, b)

    def _budget_text(self, t):
        out = []
        for b in [x for x in t.budget if x.label.startswith("🎯") and not x.silent]:
            l = b.leg
            out.append(f"🎯 {b.label[2:]}{' (same-day expiry)' if getattr(b, 'same_day', False) else ''}: <b>{l.symbol.split(':')[1]}</b> @ ₹{l.entry:.2f} · "
                       f"{getattr(b, 'lots', 1)} lots = {l.lot} qty ≈ ₹{l.entry * l.lot:,.0f} → stop ₹{l.entry * (1 - b.stop / 100):.2f} (−{b.stop:.0f}%), same trail as above")
        bud = [x for x in t.budget if not x.label.startswith("🎯") and not x.silent]
        if not bud:
            note = (t.extra or {}).get("budget_note")
            return out + ([note] if note else [])
        for b in bud:
            l = b.leg
            out.append(f"💰 Budget {b.label}: <b>{l.symbol.split(':')[1]}</b> @ ₹{l.entry:.2f} (₹{l.entry * l.lot:,.0f}/lot) → stop ₹{l.entry * (1 - b.stop / 100):.2f} (−{b.stop:.0f}%)")
        b = bud[0]
        note = " · NIFTY option, moves with SENSEX" if t.index != "NIFTY" else ""
        out.append((f"Budget lines: same stop / lock as above{note}" if b.ladder else
                    f"Budget trail: at +{b.step:.0f}% move stop to +{b.step - b.gap:.0f}%, then every +{b.step:.0f}%{note}"))
        return out

    def _manage_budget(self, now):
        for t in self.trades:
            for b in t.budget:
                if b.status != "open": continue
                try:
                    if b.leg.symbol in self.option_ltp: b.leg.last = self.option_ltp[b.leg.symbol]
                    pct = b.pnl(); b.best = max(b.best, pct)
                    if b.target is not None and pct >= b.target:
                        self._budget_exit(t, b, now, f"target +{b.target:.0f}% reached"); continue
                    # 08-Dec fix: SC3 has step 0 (target only) -> the old "best / step" crashed every tick from 10:44
                    new = trail_level(b.best, b.stop, b.step, b.gap, b.ladder)
                    if new > b.level:
                        b.level = new
                        if not b.silent: self._notify(t, f"🔼 <b>MOVE STOP</b> — {'' if b.label.startswith('🎯') else 'Budget '}{b.label} {b.leg.symbol.split(':')[1]} ({t.index} {t.strategy.id})\n"
                                        f"Profit reached +{b.best:.0f}%. New stop ₹{b.leg.entry * (1 + b.level / 100):.2f} "
                                        f"(entry {'+' if b.level >= 0 else ''}{b.level:.0f}%, now ₹{b.leg.last:.2f})", live=True, kind="move")
                    if pct <= b.level:
                        self._budget_exit(t, b, now, "stop hit" if b.level < 0 else f"trailing stop (+{b.level:.0f}% locked)")
                except Exception as ex:
                    print(f"[budget] {t.index} {t.strategy.id} {b.label}: {type(ex).__name__}: {ex}", flush=True)

    def _budget_exit(self, t, b, now, reason):
        if b.status != "open": return
        b.status, b.exit_reason, b.exit_time = "closed", reason, now
        b.leg.exit = b.leg.last
        self.ledger.budget(t, b)
        lots = getattr(b, "lots", 1)
        p = b.pnl(b.leg.exit); rs = (b.leg.exit - b.leg.entry) * b.leg.lot - 60 * lots
        if b.silent:
            print(f"[atm-ref] {t.index} {t.strategy.id} {b.leg.symbol.split(':')[1]}: {reason} {p:+.1f}% ₹{rs:+,.0f}/lot", flush=True)
            return
        self._notify(t, f"{'✅' if p > 0 else '⛔'} <b>EXIT</b> — {'' if b.label.startswith('🎯') else 'Budget '}{b.label} {b.leg.symbol.split(':')[1]} ({t.index} {t.strategy.id}): {html.escape(reason, quote=False)}\n"
                        f"₹{b.leg.entry:.2f} → ₹{b.leg.exit:.2f} ({p:+.1f}%, ₹{rs:+,.0f}{f' for {lots} lots' if lots > 1 else '/lot'})", live=True, kind="exit")

    def _entry_text(self, t, spread):
        lab = f" [{t.label}]" if t.label and t.label != "normal" else (" [normal]" if t.label == "normal" else "")
        lines = [f"🔷 INDEX · <b>{ARROW[t.direction]} — {t.index}</b> | {t.strategy.title}{lab}",
                 f"Why: {html.escape(t.reason or '', quote=False)}"]
        for lab_ in ("ATM", "ITM"):
            l = t.legs.get(lab_)
            if l:
                lines.append(f"{l.label}: <b>{l.symbol.split(':')[1]}</b> @ ₹{l.entry:.2f} → stop ₹{l.entry * (1 - t.stop / 100):.2f} (−{t.stop:.0f}%)")
        tgt, lad = t.target, t.ladder
        if t.own_exit:
            lines.append(scalp_exit_text(t.stop, lad, t.step))
        elif t.step or lad:
            lines.append(trail_text(t.stop, t.step, t.gap, lad))
        if tgt is not None:
            lines.append(f"Target: +{tgt:.0f}% on the option (quick exit)")
        if t.index_stop is not None:
            lines.append(f"Idea fails if {t.index} {'closes ' if t.stop_on_close else ''}{'below' if t.direction > 0 else 'above'} {t.index_stop:,.1f}")
        lines += self._budget_text(t)
        lines.append(f"{t.index} {t.spot:,.1f} at {t.signal_time:%H:%M} · expiry {t.expiry:%d-%b} · lot {t.ref.lot} · spread {spread:.1f}% · exit by 15:15")
        return "\n".join(lines)

    # ------------------------------------------------------------------ trade management
    def _manage_premiums(self, now):
        for t in self._open():
            for l in t.legs.values():
                if l.symbol in self.option_ltp: l.last = self.option_ltp[l.symbol]
            ref = t.ref; pct = t.pnl(ref)
            t.best = max(t.best, pct)
            tgt = t.target
            if tgt is not None and pct >= tgt:
                self._exit(t, now, f"target +{tgt:.0f}% reached"); continue
            new_level = trail_level(t.best, t.stop, t.step, t.gap, t.ladder)
            if new_level > t.level:
                t.level = new_level
                txt = [f"🔼 <b>MOVE STOP</b> — {t.index} {t.strategy.id} ({'CALL' if t.direction > 0 else 'PUT'})",
                       f"Profit reached +{t.best:.0f}%. New stop = entry {'+' if t.level >= 0 else ''}{t.level:.0f}%:"]
                for lab in ("ATM", "ITM"):
                    l = t.legs.get(lab)
                    if l: txt.append(f"{l.label} {l.symbol.split(':')[1]}: stop ₹{l.entry * (1 + t.level / 100):.2f} (now ₹{l.last:.2f})")
                self._notify(t, "\n".join(txt), live=(t.tier == "live"), kind="move")
            if pct <= t.level:
                self._exit(t, now, "stop hit" if t.level < 0 else f"trailing stop (+{t.level:.0f}% locked)")

    def _index_exits(self, f, d, k, now):
        o, h, l, c, mins = f.minute_data(d)
        j = np.flatnonzero(mins == k)
        if not len(j): return
        j = j[0]
        for t in self._open(f.sym):
            if k <= t.k0: continue
            s = t.direction
            if t.index_stop is not None:
                px = c[j] if t.stop_on_close else (l[j] if s > 0 else h[j])
                if (s > 0 and px < t.index_stop) or (s < 0 and px > t.index_stop) or (not t.stop_on_close and px == t.index_stop):
                    self._exit(t, now, f"index stop {t.index_stop:,.1f}"); continue
            if t.index_target is not None:
                px = h[j] if s > 0 else l[j]
                if (s > 0 and px >= t.index_target) or (s < 0 and px <= t.index_target):
                    self._exit(t, now, f"index target {t.index_target:,.1f}")

    def _exit(self, t, now, reason):
        if t.status != "open": return
        t.status, t.exit_reason, t.exit_time = "closed", reason, now
        for l in t.legs.values(): l.exit = l.last
        for b in t.budget:                           # ATM-ref: also note its price at the alert's own exit (same exit time)
            if b.silent:
                try:
                    if b.leg.symbol in self.option_ltp: b.leg.last = self.option_ltp[b.leg.symbol]
                    self.ledger.event(now, t.id, "atmref", f"ATM-ref {b.leg.symbol.split(':')[1]} at alert exit: ₹{b.leg.entry:.2f} → ₹{b.leg.last:.2f} "
                                      f"({b.pnl():+.1f}%, ₹{(b.leg.last - b.leg.entry) * b.leg.lot - 60:+,.0f}/lot) · banded {t.ref.symbol.split(':')[1]} "
                                      f"{t.pnl(t.ref, t.ref.exit):+.1f}%, ₹{(t.ref.exit - t.ref.entry) * t.ref.lot - 60:+,.0f}/lot · {reason}")
                except Exception as ex:
                    print(f"[atm-ref] {ex}")
        if not (reason.startswith("stop hit") or reason.startswith("trailing stop")):
            for b in t.budget:                       # the set-up itself ended (strategy exit, index stop/target, 15:15)
                if b.leg.symbol in self.option_ltp: b.leg.last = self.option_ltp[b.leg.symbol]
                self._budget_exit(t, b, now, reason)
        if t.tier == "live" and ("stop hit" in reason or "index stop" in reason): self.stopouts += 1
        self._auto("on_trade_exit", t, now, reason)
        self.ledger.close(t)
        res = []
        for lab in ("ATM", "ITM"):
            l = t.legs.get(lab)
            if l: res.append(f"{l.label} {l.symbol.split(':')[1]}: ₹{l.entry:.2f} → ₹{l.exit:.2f} ({t.pnl(l, l.exit):+.1f}%, ₹{(l.exit - l.entry) * l.lot - 60:+,.0f}/lot)")
        icon = "✅" if t.pnl(t.ref, t.ref.exit) > 0 else "⛔"
        self._notify(t, f"{icon} <b>EXIT</b> — {t.index} {t.strategy.id} ({'CALL' if t.direction > 0 else 'PUT'}): {html.escape(reason, quote=False)}\n" + "\n".join(res),
                     live=(t.tier == "live"), kind="exit")

    # ------------------------------------------------------------------ gap play (needs option prices from 09:20)
    def _gap_marking(self, now):
        k = (now.hour * 60 + now.minute) - OPEN_MIN
        for s in self.strategies:
            if not getattr(s, "uses_option_prices", False): continue
            for sym in s.indices:
                f = self.frames.get(sym)
                if f is None: continue
                d = len(f.days) - 1
                if f.days[d].date() != self.today: continue
                if sym not in self.gap_marks and s.mark_k < k <= s.mark_k + 4:     # mark only between 09:21 and 09:24
                    o, h, l, c, mins = f.minute_data(d)
                    j = np.flatnonzero(mins == s.mark_k)
                    if not len(j): continue
                    step = config.INDICES[sym]["step"]; strike = round(c[j[0]] / step) * step
                    exp = self.options.expiry_for(sym, False)
                    ce, pe = self.options.contract(sym, exp, strike, "CE"), self.options.contract(sym, exp, strike, "PE")
                    if not (ce and pe): continue
                    q = self.kite.ltp([quote_name(ce), quote_name(pe)])
                    self.gap_marks[sym] = {"strike": strike, "CE": (quote_name(ce), q.get(quote_name(ce), 0)), "PE": (quote_name(pe), q.get(quote_name(pe), 0))}
                    self._notify(None, f"{s.id} {sym}: 09:20 marks {int(strike)} CE ₹{self.gap_marks[sym]['CE'][1]:.1f}, PE ₹{self.gap_marks[sym]['PE'][1]:.1f}", live=False, kind="info")
                m = self.gap_marks.get(sym)
                if not m or k > 345: continue
                f.option_marks = {d: {side: (m["strike"], m[side][1], self.option_ltp.get(m[side][0], m[side][1])) for side in ("CE", "PE")}}
                for sig in s.minute_entries(f, d, k):
                    self._enter(s, f, sig, k, None, now)

    # ------------------------------------------------------------------ end of day
    def end_of_day(self):
        for t in self._open():
            self._exit(t, self.clock(), "end of day")
        for t in self.trades:
            for b in t.budget:
                self._budget_exit(t, b, self.clock(), "end of day")
        self._auto("finish")
        if self.ticker is not None:
            self._ticker_report(self.clock()); self.ticker.stop()
        live = [t for t in self.trades if t.tier == "live"]
        if live:
            wins = sum(1 for t in live if t.pnl(t.ref, t.ref.exit) > 0)
            rs = sum((t.ref.exit - t.ref.entry) * t.ref.lot - 60 for t in live)
            txt = f"📊 Day summary {self.today:%d-%b}: {len(live)} real alerts, {wins} won, ITM result ₹{rs:+,.0f} per lot. Stop-outs today: {self.stopouts}."
            for lo, hi in sorted(self.budget_bands, reverse=True):
                lab = f"₹{lo:.0f}–{hi:.0f}"
                bs = [b for t in live for b in t.budget if b.label == lab and b.status != "open"]
                if bs:
                    bw = sum(1 for b in bs if b.pnl(b.leg.exit) > 0); brs = sum((b.leg.exit - b.leg.entry) * b.leg.lot - 60 for b in bs)
                    txt += f"\nBudget {lab}: {len(bs)} trades, {bw} won, ₹{brs:+,.0f} per lot."
            sw = [b for t in live for b in t.budget if b.label.startswith("🎯") and b.status != "open"]
            if sw:
                sww = sum(1 for b in sw if b.pnl(b.leg.exit) > 0)
                swr = sum((b.leg.exit - b.leg.entry) * b.leg.lot - 60 * getattr(b, "lots", 1) for b in sw)
                txt += f"\n🎯 ₹{self.sweet_band[0]:.0f}–{self.sweet_band[1]:.0f} line: {len(sw)} trades, {sww} won, ₹{swr:+,.0f} (at its lot size)."
        else:
            txt = f"📊 Day summary {self.today:%d-%b}: no real alerts today."
        if self.stocks is not None and self.stocks.ready:
            try: txt += "\n" + self.stocks.end_of_day(self.clock())
            except Exception as ex: print(f"[stocks] summary: {ex}")
        self._notify(None, txt, live=True, kind="summary")
        try:                                     # save the day's records; push to GitHub when this folder is a git clone
            from . import backup
            auto = self.settings.get("backup", {}).get("auto_push", True)
            threading.Thread(target=backup.run, kwargs={"push": bool(auto and backup.is_repo())}, daemon=True).start()
        except Exception as ex:
            print(f"[backup] {ex}")
