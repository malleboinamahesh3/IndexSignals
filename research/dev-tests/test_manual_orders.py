"""Scenario tests for 'Take order' / 'Close order' (manual orders on index alerts) on the simulated exchange.
Run:  python research/dev-tests/test_manual_orders.py"""
import os, sys, tempfile, types
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
import indexsignals.autotrade as AT
from indexsignals.autotrade import AutoTrader, SimBroker
from indexsignals.kite import KiteError
AT.time.sleep = lambda s: None

ATM, ITM, BUD = "NFO:NIFTY26D0825600PE", "NFO:NIFTY26D0825650PE", "NFO:NIFTY26D0825400PE"
P = {ATM: 190.0, ITM: 218.0, BUD: 131.0}
CLOCK = {"t": datetime(2026, 12, 4, 11, 0)}
MSGS = []


def make(cfg=None, broker=None):
    s = {"auto": {"mode": "shadow", "entry_wait_s": 0, "exit_wait_s": 0, **(cfg or {})}}
    br = broker or SimBroker(lambda sym: P.get(sym))
    a = AutoTrader(s, lambda: CLOCK["t"], lambda text, tg: MSGS.append((text, tg)), lambda sym: P.get(sym),
                   lambda sym: (P[sym], round(P[sym] - 0.5, 2), round(P[sym] + 0.5, 2)), broker=br, db_path=tempfile.mktemp(suffix=".db"))
    return a, br


def alert(tid=10, status="open"):
    st = types.SimpleNamespace(id="N7", premium_target=None)
    L = lambda sym, lab: types.SimpleNamespace(symbol=sym, lot=65, label=lab)
    bud = types.SimpleNamespace(label="₹100–150", status="open", leg=L(BUD, "₹100–150"), stop=30, step=10, gap=6)
    return types.SimpleNamespace(id=tid, strategy=st, index="NIFTY", tier="live", status=status, legs={"ATM": L(ATM, "ATM"), "ITM": L(ITM, "ITM")},
                                 ref=None, stop=20, step=10, gap=6, budget=[bud])


def run(a, n=3):
    for _ in range(n): a.tick(CLOCK["t"])


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")
    if not cond: check.failed += 1
check.failed = 0

# M1 three lines at once, each with its own rule
a, br = make(); t = alert()
r = [a.manual_take(t, k, CLOCK["t"]) for k in ("ATM", "ITM", "B:₹100–150")]; run(a, 1)
ps = {p.leg: p for p in a.positions}
check("M1 three orders accepted", all(x[0] for x in r), str([x[1][:30] for x in r]))
check("M1 all open with exchange stops", all(p.state == "OPEN" and p.sl_id for p in ps.values()))
check("M1 ATM/ITM stop -20%, budget -30%", abs(ps["ATM"].sl_trigger / ps["ATM"].fill - 0.8) < 0.01 and abs(ps["B:₹100–150"].sl_trigger / ps["B:₹100–150"].fill - 0.7) < 0.01,
      f"{ps['ATM'].sl_trigger} / {ps['B:₹100–150'].sl_trigger}")

# M2 double click on the same line
ok, msg = a.manual_take(t, "ATM", CLOCK["t"])
check("M2 double click refused", not ok and "already" in msg, msg)

# M3 trail follows each line's own fill; Close order on one line
P[ATM] = 211.0; run(a, 1)
check("M3 quick trail: +10% best -> stop +8%", abs(ps["ATM"].sl_trigger - round(ps["ATM"].fill * 1.08 / 0.05) * 0.05) < 0.06, f"{ps['ATM'].sl_trigger}")
check("M3 your order keeps the alert's stop -20% / budget -30%, trail 5/2", ps["ITM"].stop == 20 and ps["B:₹100–150"].stop == 30 and ps["ATM"].step == 5 and ps["ATM"].gap == 2)
ok, msg = a.manual_close(ps["ATM"].id); run(a, 4)
check("M3 Close order closes only that line", ps["ATM"].state == "CLOSED" and ps["ATM"].exit_reason == "closed by you"
      and ps["ITM"].state == "OPEN", f"{ps['ATM'].exit_price}")

# M4 the alert's own exits: trailing stop of the alert is NOT copied, index stop IS
a.on_trade_exit(t, CLOCK["t"], "trailing stop (+4% locked)"); run(a, 1)
check("M4 alert trailing stop not copied", ps["ITM"].state == "OPEN")
t.status = "closed"; a.on_trade_exit(t, CLOCK["t"], "index stop 25,620.0"); run(a, 4)
check("M4 alert index stop closes my lines", ps["ITM"].state == "CLOSED" and ps["B:₹100–150"].state == "CLOSED", ps["ITM"].exit_reason)

# M5 alert already closed -> button refused
ok, msg = a.manual_take(t, "ATM", CLOCK["t"])
check("M5 closed alert refused", not ok, msg)

# M6 rejection (funds) -> message only, no halt; scalps still allowed
a, br = make(); t = alert(11)
br.fail_next["place"] = KiteError(400, "InputException", "Insufficient funds. Required margin is 14,170.00")
ok, msg = a.manual_take(t, "ITM", CLOCK["t"])
check("M6 rejected order reported, not halted", not ok and a.halted is None, msg)
check("M6 told on Telegram-level message", any("Insufficient funds" in m[0] for m in MSGS))
ok, msg = a.manual_take(t, "ATM", CLOCK["t"])
check("M6 next click works", ok, msg)

# M7 scalp auto still runs while my orders are open (one-at-a-time is for scalps only)
run(a, 1)
sc = types.SimpleNamespace(id=12, strategy=types.SimpleNamespace(id="SC1", premium_target=None), index="NIFTY",
                           legs={"ATM": types.SimpleNamespace(symbol=ITM, lot=65)}, ref=None, stop=20, step=10, gap=6)
a.on_signal(sc, CLOCK["t"])
check("M7 scalp entry not blocked by my order", any(p.source == "auto" for p in a.positions))

# M8 daily loss limit (scalps) does not block my buttons
a, br = make({"max_daily_loss": 100}); a.realised = -500; a.halted = None; t = alert(13)
ok, msg = a.manual_take(t, "ATM", CLOCK["t"])
check("M8 scalp loss limit does not block buttons", ok, msg)

# M9 STOP button closes my orders and blocks new ones
run(a, 1); a.kill(); run(a, 4)
check("M9 STOP closes my order", a.positions[0].state == "CLOSED")
ok, msg = a.manual_take(t, "ITM", CLOCK["t"])
check("M9 buttons blocked after STOP", not ok, msg)

# M10 Close all
a, br = make(); t = alert(14)
for k in ("ATM", "ITM"): a.manual_take(t, k, CLOCK["t"])
run(a, 1); n = a.manual_close_all(); run(a, 4)
check("M10 close all", n == 2 and all(p.state == "CLOSED" for p in a.positions))

# M11 cancel while buying
a, br = make(); t = alert(15)
orig = br.place
br.place = lambda **prm: orig(**({**prm, "price": 1.0} if prm["transaction_type"] == "BUY" else prm))   # buy not filling
a.manual_take(t, "ATM", CLOCK["t"]); p = a.positions[0]
ok, msg = a.manual_close(p.id); run(a, 2)
check("M11 cancel a pending buy", p.state == "MISSED", msg)

# M12 after 15:05 refused; mode off refused
CLOCK["t"] = datetime(2026, 12, 4, 15, 6); a, br = make(); ok, msg = a.manual_take(alert(16), "ATM", CLOCK["t"])
check("M12 after 15:05 refused", not ok, msg); CLOCK["t"] = datetime(2026, 12, 4, 11, 0)
a, br = make({"mode": "off"}); ok, msg = a.manual_take(alert(17), "ATM", CLOCK["t"])
check("M12 mode off refused", not ok, msg)

# M13 lots setting
a, br = make({"manual_lots": 2}); a.manual_take(alert(18), "ATM", CLOCK["t"]); run(a, 1)
check("M13 two lots = 130 qty", a.positions[0].filled == 130, str(a.positions[0].filled))

# M14 restart in live mode: open position + its stop order are taken over, not closed
class LiveSim(SimBroker):
    live = True
    def positions(self): return [{"product": "MIS", "exchange": "NFO", "tradingsymbol": ITM.split(":")[1], "quantity": 65, "average_price": 210.0}]
br = LiveSim(lambda sym: P.get(sym)); P[ITM] = 215.0
br.place(exchange="NFO", tradingsymbol=ITM.split(":")[1], transaction_type="SELL", quantity=65, product="MIS", order_type="SL",
         price=159.6, trigger_price=168.0, validity="DAY", tag="IS7S1")
a, _ = make({"mode": "live", "live_day": "2026-12-04", "static_ip": "1.2.3.4"}, broker=br)
p = a.positions[0] if a.positions else None
check("M14 restart resumes the position", p is not None and p.state == "OPEN" and p.sl_id == "SIM1" and abs(p.level + 20) < 0.1,
      f"{p and p.state} level {p and round(p.level, 1)}")
a._ip = (AT.time.time(), "1.2.3.4"); P[ITM] = 235.0; a.tick(CLOCK["t"])
check("M14 resumed position trails", p.sl_trigger > 168, f"stop {p.sl_trigger}")


# M15 Resume after STOP button; no resume after a safety stop
a, br = make(); a.kill(); ok, msg = a.manual_take(alert(30), "ATM", CLOCK["t"])
check("M15 STOP blocks", not ok)
ok, msg = a.resume(); ok2, _ = a.manual_take(alert(30), "ATM", CLOCK["t"])
check("M15 Resume re-enables", ok and ok2 and a.halted is None, msg)
a.halted = "daily loss limit ₹2,000 reached"; ok, msg = a.resume()
check("M15 safety stop cannot be resumed", not ok and a.halted.startswith("daily"), msg)


# M16 settings apply at once: shadow -> live -> shadow without restart; mode can't change with a position open
class FK:                      # minimal Kite for KiteBroker
    def orders(self): return []
    def positions(self): return {"net": []}
a, br = make(); a.kite = FK()
a.manual_take(alert(40), "ATM", CLOCK["t"]); run(a, 1)
pos40 = [x for x in a.positions if x.trade_id == 40][0]
ok, msg = a.apply({"mode": "live", "static_ip": "122.175.38.165, 223.230.2.93"})
check("M16 shadow -> live closes the SIMULATED position first (14-Dec)", a.mode == "live" and pos40.state == "CLOSED"
      and "switched SHADOW" in (pos40.exit_reason or ""), msg)
a.apply({"mode": "shadow"})
AT.requests.get = lambda *x, **k: types.SimpleNamespace(text="223.230.2.93")
ok, msg = a.apply({"mode": "live", "static_ip": "122.175.38.165, 223.230.2.93"})
check("M16 shadow -> live at once, IP checked", ok and a.mode == "live" and isinstance(a.broker, AT.KiteBroker) and "registered" in msg, msg)
ok, msg = a.apply({"mode": "shadow"})
check("M16 live -> shadow at once", ok and a.mode == "shadow" and isinstance(a.broker, SimBroker), msg)
ok, msg = a.apply({"mode": "live", "static_ip": ""})
check("M16 live without IP blocked", not ok and a.halted and "static IP" in a.halted, msg)
ok, msg = a.apply({"mode": "off"}); okt, _ = a.manual_take(alert(41), "ATM", CLOCK["t"])
check("M16 off at once: buttons refuse", ok and a.mode == "off" and not okt, msg)


# M17 (04-Dec bug) a loss-limit stop from SHADOW must not block LIVE; raising the limit re-checks it; STOP without a position doesn't latch
a, br = make({"max_daily_loss": 2000}); a.kite = FK()
a.realised = -2069; a.halt("daily loss limit ₹2,000 reached")
ok, msg = a.apply({"mode": "live", "static_ip": "223.230.2.93"})
check("M17 shadow loss stop cleared when switching to live", ok and a.mode == "live" and a.halted is None, f"{a.halted} / {msg}")
a, br = make({"max_daily_loss": 2000}); a.realised = -2069; a.halt("daily loss limit ₹2,000 reached")
ok, msg = a.apply({"max_daily_loss": 5000})
check("M17 higher limit re-checks the stop", a.halted is None, msg)
a, br = make(); m = a.kill(); a.resume(); a.manual_take(alert(50), "ATM", CLOCK["t"]); run(a, 2)
check("M17 STOP without a position does not close the next one", a.positions[-1].state == "OPEN" and "no open position" in m, m)


# M18 (04-Dec) money checks: skip when Kite has too little; a funds rejection doesn't stop the day; Resume allowed after it
class LiveFunds(SimBroker):
    live = True
    cash = 5000.0
    def funds(self): return self.cash
    def positions(self): return []
br = LiveFunds(lambda sym: P.get(sym)); P[ATM] = 190.0
a, _ = make({"mode": "live", "live_day": "2026-12-04", "static_ip": "1.2.3.4"}, broker=br); a._ip = (AT.time.time() + 1e6, "1.2.3.4")
ok, msg = a.manual_take(alert(60), "ATM", CLOCK["t"])
check("M18 button refuses when Kite money is short", not ok and "Not enough money" in msg, msg)
sc = types.SimpleNamespace(id=61, strategy=types.SimpleNamespace(id="SC1", premium_target=None), index="NIFTY",
                           legs={"ATM": types.SimpleNamespace(symbol=ATM, lot=65)}, ref=None, stop=20, step=10, gap=6)
a.on_signal(sc, CLOCK["t"])
check("M18 auto skips (no order sent, not halted)", not a.positions and a.halted is None)
br.cash = 1e9
br.fail_next["place"] = KiteError(400, "InputException", "Insufficient funds. Margin required: 23049.00. Margin available: 15012.00.")
a.on_signal(sc, CLOCK["t"])
check("M18 funds rejection on place: not halted", a.halted is None)
orig = br.place
def place_rej(**prm):
    oid = orig(**prm); br.book[oid].update(status="REJECTED", filled_quantity=0, average_price=0.0, status_message="Insufficient funds. Margin required: 23049.00."); return oid
br.place = place_rej; sc.id = 62
a.on_signal(sc, CLOCK["t"]); run(a, 1)
check("M18 funds rejection in order book: not halted", a.halted is None and a.positions[-1].state == "MISSED",
      f"halted={a.halted} states={[x.state for x in a.positions]} n={len(a.positions)}")
a.halted = "entry rejected: Insufficient funds. Margin required: 23049.00."
ok, msg = a.resume()
check("M18 Resume allowed after a funds stop (old halts)", ok and a.halted is None, msg)


# M19 (04-Dec) you close the position in the Kite app -> the app notices, cancels its stop, never sends another sell
class LivePos(SimBroker):
    live = True
    qty = 65
    def funds(self): return 1e9
    def positions(self): return [{"tradingsymbol": ATM.split(":")[1], "product": "MIS", "quantity": self.qty, "sell_price": 205.0 if self.qty == 0 else 0}]
br = LivePos(lambda sym: P.get(sym)); P[ATM] = 190.0
a, _ = make({"mode": "live", "live_day": "2026-12-04", "static_ip": "1.2.3.4"}, broker=br); a._ip = (AT.time.time() + 1e6, "1.2.3.4")
ok, msg = a.manual_take(alert(70), "ATM", CLOCK["t"]); run(a, 1); p = a.positions[-1]
check("M19 open with exchange stop", p.state == "OPEN" and br.book[p.sl_id]["status"] == "TRIGGER PENDING")
br.qty = 0; p.t_pos = 0; run(a, 2)                     # you exited in Kite (e.g. modified the stop to market / cancelled + sold)
sells = [o for o in br.book.values() if o["transaction_type"] == "SELL" and o["order_type"] != "SL"]
check("M19 closed outside: stop cancelled, no extra sell", p.state == "CLOSED" and p.exit_reason == "closed by you in Kite"
      and br.book[p.sl_id]["status"] == "CANCELLED" and not sells, f"{p.state} {p.exit_reason} price {p.exit_price}")
# you cancel only the stop in Kite (position still open) -> app protects: places an exit (position still there)
br2 = LivePos(lambda sym: P.get(sym)); a, _ = make({"mode": "live", "live_day": "2026-12-04", "static_ip": "1.2.3.4"}, broker=br2); a._ip = (AT.time.time() + 1e6, "1.2.3.4")
a.manual_take(alert(71), "ATM", CLOCK["t"]); run(a, 1); p = a.positions[-1]
br2.book[p.sl_id]["status"] = "CANCELLED"; run(a, 3)
check("M19 stop cancelled in Kite, position open: app closes it safely", p.state == "CLOSED", p.exit_reason)


# M20 auto-trade exits = the paper alert's: scalps carry the ladder, SC3V keeps target and no trail, old 4/2 widened
from indexsignals.strategies import scalp as SCM
from indexsignals.strategies.base import trail_level, SCALP_LADDER
a, br = make({"strategies": ["SC1", "SC4", "SC3V", "OLD"]})
for n, (cls, want) in enumerate(((SCM.SC4, (10, 5, 2, SCALP_LADDER, None)), (SCM.SC1, (20, 5, 2, SCALP_LADDER, None)),
                                 (SCM.SC3V, (20, 0, 0, None, 5.0)))):
    s = cls(); st, sp, gp = s.exits["NIFTY"]
    t = types.SimpleNamespace(id=80 + n, strategy=s, index="NIFTY", legs={"ATM": types.SimpleNamespace(symbol=ATM, lot=65)},
                              ref=None, stop=st, step=sp, gap=gp)
    a.on_signal(t, CLOCK["t"]); run(a, 1); p = a.positions[-1]
    got = (p.stop, p.step, p.gap, p.ladder, p.target)
    check(f"M20 {s.id} live exits = paper", got == want, str(got))
    a.manual_close(p.id); p.state = "CLOSED"
t = types.SimpleNamespace(id=90, strategy=types.SimpleNamespace(id="OLD", premium_target=None), index="NIFTY",
                          legs={"ATM": types.SimpleNamespace(symbol=ATM, lot=65)}, ref=None, stop=10, step=4, gap=2)
a.on_signal(t, CLOCK["t"]); run(a, 1); p = a.positions[-1]
check("M20 old 4/2 trail still widened to 5/2", (p.step, p.gap, p.ladder) == (5.0, 2.0, None), f"{p.step}/{p.gap}")
a.manual_close(p.id); p.state = "CLOSED"

# M21 ladder levels: +5->3, +8->5, +10->8, +15->13, +20->18, +25->23, +30->28; below +5 the stop
L = [(0, -20), (4.9, -20), (5, 3), (7.9, 3), (8, 5), (9.99, 5), (10, 8), (14, 8), (15, 13), (19.9, 13), (20, 18), (24.9, 18),
     (25, 23), (31, 28)]
bad = [(b, w, trail_level(b, 20, 5, 2, SCALP_LADDER)) for b, w in L if trail_level(b, 20, 5, 2, SCALP_LADDER) != w]
check("M21 ladder levels", not bad, str(bad))
check("M21 SC4 stop -10 below +5", trail_level(3, 10, 5, 2, SCALP_LADDER) == -10)

# M22 live ladder: price walks 100 -> 108.5 -> 106 : stop moved to +5% (Rs105), exit as trailing stop
a, br = make({"strategies": ["SC1"]}); s = SCM.SC1()
t = types.SimpleNamespace(id=95, strategy=s, index="NIFTY", legs={"ATM": types.SimpleNamespace(symbol=ATM, lot=65)}, ref=None,
                          stop=20, step=5, gap=2)
P[ATM] = 100.0; a.on_signal(t, CLOCK["t"]); run(a, 2); p = a.positions[-1]
for px in (103, 105.5, 108.5): P[ATM] = px; run(a, 1)
lv = p.level; P[ATM] = 104.0; run(a, 4)
check("M22 ladder live: +8.5% -> stop at +5%, then exit", lv == 5 and p.state == "CLOSED" and "trailing" in p.exit_reason,
      f"level {lv} state {p.state} {p.exit_reason}")

print(f"\n{'ALL PASSED' if not check.failed else str(check.failed) + ' FAILED'}")
sys.exit(1 if check.failed else 0)
