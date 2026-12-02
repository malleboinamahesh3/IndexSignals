"""Replay a day through the live engine; at each new real index alert 'click' Take order on every option line via the dashboard API."""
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
kite = FakeKiteOptions(clock['t']); now = lambda: clock['t']; config.now_ist = now
from indexsignals.engine import Engine
from indexsignals.dashboard import create_app
eng = Engine(kite, telegram=None, clock=now); eng.quote_pause = 0; eng.start()
eng.auto.cfg.update(entry_wait_s=0, exit_wait_s=0)
web = create_app(eng).test_client()
clicked, results = set(), []
while clock['t'].hour * 60 + clock['t'].minute <= 15 * 60 + 32:
    kite.now = clock['t']; eng.tick(clock['t']); clock['t'] += timedelta(seconds=5)
    st = web.get('/api/state').get_json()
    for t in st['open']:
        if t['tier'] != 'live' or t['id'] in clicked: continue
        clicked.add(t['id'])
        for l in t['legs']:
            r = web.post('/api/order/take', json={'trade_id': t['id'], 'leg': l['key']}).get_json()
            results.append((t['time'], t['strategy'], t['index'], l['key'], r['ok'], r['msg'][:60]))
        r2 = web.post('/api/order/take', json={'trade_id': t['id'], 'leg': t['legs'][0]['key']}).get_json()
        results.append(('dup', t['strategy'], t['index'], t['legs'][0]['key'], r2['ok'], r2['msg'][:60]))
eng.end_of_day()
for r in results: print(r)
import sqlite3, pandas as pd
con = sqlite3.connect(config.DB_PATH); pd.set_option('display.width', 250)
print(pd.read_sql("select source, strategy, idx, leg, qty, entry, exit, pnl_pct, pnl_rs, status, reason, entry_time, exit_time from auto_positions order by id", con).to_string())
st = web.get('/api/state').get_json(); print('lines with pos info:', sum(1 for t in st['today'] for l in t['legs'] if l.get('pos')))
