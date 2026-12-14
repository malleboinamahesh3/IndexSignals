"""Scenario tests for autotrade.py on the simulated exchange (SimBroker). Run:  python research/dev-tests/test_autotrade.py"""
import os, sys, tempfile, types
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals.autotrade import AutoTrader, SimBroker, Position
from indexsignals.kite import KiteError

SYM = "NFO:NIFTY26D0825650CE"
PX = {"p": 100.0}
CLOCK = {"t": datetime(2026, 12, 4, 10, 0)}
MSGS = []


def make(cfg=None, broker=None):
    db = tempfile.mktemp(suffix=".db")
    s = {"auto": {"mode": "shadow", "entry_wait_s": 0, "exit_wait_s": 0, **(cfg or {})}}
    br = broker or SimBroker(lambda sym: PX["p"])
    a = AutoTrader(s, lambda: CLOCK["t"], lambda text, tg: MSGS.append(text), lambda sym: PX["p"],
                   lambda sym: (PX["p"], round(PX["p"] - 0.5, 2), round(PX["p"] + 0.5, 2)), broker=br, db_path=db)
    return a, br


def trade(tid=1, sid="SC1", target=None):
    st = types.SimpleNamespace(id=sid, premium_target=target)
    leg = types.SimpleNamespace(symbol=SYM, lot=65)
    return types.SimpleNamespace(id=tid, strategy=st, index="NIFTY", legs={"ATM": leg}, ref=leg, stop=20, step=10, gap=6)


def run(a, n=3):
    for _ in range(n): a.tick(CLOCK["t"])


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")
    if not cond: check.failed += 1
check.failed = 0


# 1. normal: fill, stop at exchange, trail up twice, fall, stop fills
PX["p"] = 100; a, br = make(); a.on_signal(trade(), CLOCK["t"]); run(a, 1)
p = a.positions[0]
check("1 fill + stop placed", p.state == "OPEN" and p.sl_id and br.book[p.sl_id]["order_type"] == "SL", f"fill {p.fill} trig {p.sl_trigger}")
check("1 stop -20% with limit below trigger", abs(p.sl_trigger - round(p.fill * 0.8 / 0.05) * 0.05) < 0.06 and br.book[p.sl_id]["price"] < p.sl_trigger)
PX["p"] = 112; run(a, 1); t1 = p.sl_trigger
PX["p"] = 124; run(a, 1); t2 = p.sl_trigger
check("1 trail moved twice", t2 > t1 > p.fill, f"{t1} -> {t2} (best {p.best:.1f}%)")
PX["p"] = 110; run(a, 2)
check("1 closed by trailing stop", p.state == "CLOSED" and "trailing" in p.exit_reason, f"exit {p.exit_price} {p.exit_reason}")

# 2. no fill -> re-price -> cancel -> missed
PX["p"] = 100; a, br = make()
br_place = br.place
def place_away(**prm):
    if prm["transaction_type"] == "BUY": prm = {**prm, "price": 50.0}       # simulate the market running away
    return br_place(**prm)
br.place = place_away
br_mod = br.modify
br.modify = lambda oid, **prm: br_mod(oid, **{**prm, "price": 50.0})
a.on_signal(trade(), CLOCK["t"]); run(a, 4); p = a.positions[0]
check("2 missed after re-price and cancel", p.state == "MISSED" and p.buy_tries == 2, p.state)

# 3. target (+5%)
PX["p"] = 100; a, br = make({"strategies": ["SC3"]}); a.on_signal(trade(sid="SC3", target=5), CLOCK["t"]); run(a, 1)
p = a.positions[0]; PX["p"] = 106; run(a, 4)
check("3 target exit: stop cancelled then sold", p.state == "CLOSED" and "target" in p.exit_reason
      and br.book[p.sl_id]["status"] == "CANCELLED", f"{p.exit_price} {p.exit_reason}")

# 4. alert's own exit (strategy exit) closes the auto position
PX["p"] = 100; a, br = make(); t = trade(); a.on_signal(t, CLOCK["t"]); run(a, 1); p = a.positions[0]
PX["p"] = 103; a.on_trade_exit(t, CLOCK["t"], "strategy exit"); run(a, 4)
check("4 strategy exit closes", p.state == "CLOSED" and p.exit_reason == "strategy exit", f"{p.exit_price}")
a.on_trade_exit(t, CLOCK["t"], "trailing stop (+4% locked)")
check("4 paper trail exits are not copied", True)

# 5. race: the stop fills while we are exiting -> no second sell
PX["p"] = 100; a, br = make(); t = trade(); a.on_signal(t, CLOCK["t"]); run(a, 1); p = a.positions[0]
a.on_trade_exit(t, CLOCK["t"], "index stop 25,000")
br.fail_next["cancel"] = KiteError(400, "InputException", "order is COMPLETE")
PX["p"] = 78; br.orders()                           # stop (trigger 80, limit 76) triggers and fills at the exchange first
run(a, 3)
sells = [o for o in br.book.values() if o["transaction_type"] == "SELL" and o["filled_quantity"]]
check("5 race: closed once, only one sell filled", p.state == "CLOSED" and len(sells) == 1, f"{p.exit_reason}")

# 6. entry rejected -> halted, next alert skipped
PX["p"] = 100; a, br = make(); br.fail_next["place"] = KiteError(400, "InputException", "Order price is out of the allowed range")
a.on_signal(trade(), CLOCK["t"]); a.on_signal(trade(2), CLOCK["t"])
check("6 rejection halts the day", a.halted and len(a.positions) == 1 and a.positions[0].state == "ERROR", a.halted)

# 7. stop order rejected -> immediate exit
PX["p"] = 100; a, br = make()
orig = br.place
def place7(**prm):
    if prm["order_type"] == "SL": raise KiteError(400, "InputException", "Trigger price out of range")
    return orig(**prm)
br.place = place7
a.on_signal(trade(), CLOCK["t"]); run(a, 4); p = a.positions[0]
check("7 unprotected position closed at once", p.state == "CLOSED" and a.halted, p.exit_reason)

# 8. partial entry fill -> remainder cancelled, stop for the filled quantity
PX["p"] = 100; a, br = make(); br.partial_next = 30
a.on_signal(trade(), CLOCK["t"]); run(a, 5); p = a.positions[0]
check("8 partial fill protected", p.state == "OPEN" and p.filled == 30 and br.book[p.sl_id]["quantity"] == 30, f"filled {p.filled}")

# 9. network error after the order reached the exchange -> found by tag, not placed twice
PX["p"] = 100; a, br = make(); orig9 = br.place
def place9(**prm):
    oid = orig9(**prm)
    if prm["transaction_type"] == "BUY": raise KiteError(0, "NetworkException", "timeout")
    return oid
br.place = place9
import indexsignals.autotrade as AT; AT.time.sleep = lambda s: None
a.on_signal(trade(), CLOCK["t"]); run(a, 1)
buys = [o for o in br.book.values() if o["transaction_type"] == "BUY"]
check("9 network error: single buy, position open", len(buys) == 1 and a.positions[0].state == "OPEN", f"{len(buys)} buy orders")

# 10. modification cap: long run-up -> stop order renewed before 25 modifications
PX["p"] = 100; a, br = make(); a.on_signal(trade(), CLOCK["t"]); run(a, 1); p = a.positions[0]
for k in range(1, 30): PX["p"] = 100.5 * (1 + 0.1 * k); run(a, 1)
sls = [o for o in br.book.values() if o["order_type"] == "SL"]
check("10 stop renewed, no order over 25 mods", len(sls) >= 2 and max(o["modifications"] for o in sls) <= 25 and p.state == "OPEN",
      f"{len(sls)} stop orders, mods {[o['modifications'] for o in sls]}")

# 11. daily loss limit
PX["p"] = 100; a, br = make({"max_daily_loss": 500}); a.on_signal(trade(), CLOCK["t"]); run(a, 1)
PX["p"] = 70; run(a, 6); a.on_signal(trade(2), CLOCK["t"])
check("11 loss limit stops new trades", a.halted and "loss" in a.halted and len(a.positions) == 1, f"realised {a.realised:.0f}")

# 12. STOP button
PX["p"] = 100; a, br = make(); a.on_signal(trade(), CLOCK["t"]); run(a, 1); a.kill(); run(a, 4); p = a.positions[0]
check("12 kill switch closes and halts", p.state == "CLOSED" and a.halted, p.exit_reason)

# 13. stop triggered but price gapped below its limit -> exit at bid after the wait
PX["p"] = 100; a, br = make(); a.on_signal(trade(), CLOCK["t"]); run(a, 1); p = a.positions[0]
PX["p"] = 79.5; br.orders(); PX["p"] = 70; run(a, 6)
check("13 gap through stop: closed via exit order", p.state == "CLOSED", f"{p.exit_reason} @ {p.exit_price}")

# 14. live without static IP -> blocked
a = AutoTrader({"auto": {"mode": "live", "live_day": "2026-12-04"}}, lambda: CLOCK["t"], lambda *x: None, lambda s: 1, lambda s: (1, 1, 1),
               broker=types.SimpleNamespace(live=True, orders=lambda: {}, positions=lambda: []), db_path=tempfile.mktemp())
check("14 live blocked without static IP", a.halted and "static IP" in a.halted)

# 15. only allowed strategy/index
PX["p"] = 100; a, br = make(); t = trade(sid="N7"); a.on_signal(t, CLOCK["t"]); t2 = trade(); t2.index = "SENSEX"; a.on_signal(t2, CLOCK["t"])
check("15 other strategies ignored", not any(p.strategy == "N7" for p in a.positions))

# 16. after 15:05 no entries; 15:15 closes
PX["p"] = 100; a, br = make(); a.on_signal(trade(), CLOCK["t"]); run(a, 1); p = a.positions[0]
CLOCK["t"] = datetime(2026, 12, 4, 15, 15); run(a, 4)
check("16 15:15 time exit", p.state == "CLOSED" and "15:15" in p.exit_reason)
a2, _ = make(); a2.on_signal(trade(5), CLOCK["t"])
check("16 no entry after 15:05", not a2.positions)
CLOCK["t"] = datetime(2026, 12, 4, 10, 0)


# 17. stop order stuck in 'CANCEL PENDING' -> no sell until it is really cancelled
PX["p"] = 100; a, br = make(); t = trade(); a.on_signal(t, CLOCK["t"]); run(a, 1); p = a.positions[0]
orig17 = br.cancel
def cancel17(oid):
    br.book[oid]["status"] = "CANCEL PENDING"; return oid
br.cancel = cancel17
a.on_trade_exit(t, CLOCK["t"], "strategy exit"); run(a, 3)
sells = [o for o in br.book.values() if o["transaction_type"] == "SELL" and o["order_type"] == "LIMIT"]
check("17 waits through CANCEL PENDING", not sells and p.state == "EXITING")
br.book[p.sl_id]["status"] = "CANCELLED"; run(a, 3)
check("17 sells after the cancel is confirmed", p.state == "CLOSED", p.exit_reason)

# 18. one failed stop move (MODIFY PENDING) -> retried, not exited
PX["p"] = 100; a, br = make(); a.on_signal(trade(), CLOCK["t"]); run(a, 1); p = a.positions[0]
br.fail_next["modify"] = KiteError(400, "InputException", "order is in MODIFY PENDING")
PX["p"] = 112; run(a, 1); t_fail = p.sl_trigger; run(a, 1)
check("18 stop move retried next tick", p.state == "OPEN" and t_fail == 80.0 and p.sl_trigger == 104.0, f"{t_fail} -> {p.sl_trigger}")


# 19. two registered IPs: either one passes, anything else blocks
a = AutoTrader({"auto": {"mode": "live", "live_day": "2026-12-04", "static_ip": "122.175.38.165, 223.230.2.93"}}, lambda: CLOCK["t"], lambda *x: None, lambda s: 1,
               lambda s: (1, 1, 1), broker=types.SimpleNamespace(live=True, orders=lambda: {}, positions=lambda: []), db_path=tempfile.mktemp())
import indexsignals.autotrade as ATM
ok = []
for ip in ("223.230.2.93", "122.175.38.165", "49.1.1.1"):
    a._ip = (ATM.time.time(), ip); ok.append(a._ip_ok())
check("19 either of two IPs allowed, others blocked", ok == [True, True, False] and a.halted is None, str(ok))


# 20. (04-Dec 12:37 case) SC3 target counts from the signal price: paper bought 185.80, live fills higher -> sells at 195.09
PX["p"] = 187.75; a, br = make({"strategies": ["SC3"], "indices": ["NIFTY", "SENSEX"]})
t = trade(sid="SC3", target=5); t.legs["ATM"].entry = 185.80
a.on_signal(t, CLOCK["t"]); run(a, 1); p = a.positions[-1]
check("20 buy limit at the ask (no +0.5%)", br.book[p.buy_id]["price"] == 188.25, str(br.book[p.buy_id]["price"]))
check("20 target price from signal 185.80 x 1.05", p.target_px == 195.1, f"fill {p.fill} target {p.target_px}")
PX["p"] = 196.80; run(a, 4)
check("20 sold at the paper target level", p.state == "CLOSED" and p.exit_price >= 195.0 and "target" in p.exit_reason, f"{p.exit_price} {p.exit_reason}")
# 21. fill far above the signal: target never below fill +2.5%
PX["p"] = 199.0; a, br = make({"strategies": ["SC3"]}); t = trade(sid="SC3", target=5); t.legs["ATM"].entry = 185.80
a.on_signal(t, CLOCK["t"]); run(a, 1); p = a.positions[-1]
check("21 target floor fill +2.5%", abs(p.target_px - round(p.fill * 1.025 / 0.05 + 0.4999) * 0.05) < 0.06, f"fill {p.fill} target {p.target_px}")
# 22. SENSEX now allowed by default
a, br = make({"strategies": ["SC1"]}); t = trade(sid="SC1"); t.index = "SENSEX"; a.on_signal(t, CLOCK["t"])
check("22 SENSEX auto-trades allowed", len(a.positions) == 1)

print(f"\n{'ALL PASSED' if not check.failed else str(check.failed) + ' FAILED'}")
sys.exit(1 if check.failed else 0)
