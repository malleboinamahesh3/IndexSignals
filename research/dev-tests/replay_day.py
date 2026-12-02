"""Replays one past day through the LIVE engine with a simulated clock and modelled option prices."""
import os, sys, time
from datetime import datetime, timedelta
sys.path.insert(0, 'tests'); sys.path.insert(0, '.')
from indexsignals import config
from fake_kite import FakeKiteOptions
day = sys.argv[1] if len(sys.argv) > 1 else '2026-10-23'
config.ensure_folders()
for f in os.listdir(config.ROOT):
    if f.endswith('.db') or f.startswith('instruments_'): os.remove(os.path.join(config.ROOT, f))
y, m, d = map(int, day.split('-'))
clock = {'t': datetime(y, m, d, 9, 14, 0, tzinfo=config.IST)}
kite = FakeKiteOptions(clock['t'])
now = lambda: clock['t']
config.now_ist = now
from indexsignals.engine import Engine
eng = Engine(kite, telegram=None, clock=now)
eng.quote_pause = 0
eng.start()
t0 = time.time()
END = int(os.environ.get('REPLAY_END', 15 * 60 + 32))
while clock['t'].hour * 60 + clock['t'].minute <= END:
    kite.now = clock['t']
    eng.tick(clock['t'])
    clock['t'] += timedelta(seconds=5)
eng.end_of_day()
print('replay seconds', round(time.time() - t0))
import sqlite3, pandas as pd
con = sqlite3.connect(config.DB_PATH)
t = pd.read_sql("select strategy, idx, tier, direction, label, signal_time, itm_entry, itm_exit, round(itm_pnl,1) pnl, exit_time, exit_reason from trades order by id", con)
pd.set_option('display.width', 250); print(t.to_string())

print(pd.read_sql("select * from fibtest", con).to_string())

print(pd.read_sql("select * from budget", con).to_string())
