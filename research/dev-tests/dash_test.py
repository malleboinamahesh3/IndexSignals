import os, sys, threading, time
from datetime import datetime, timedelta
sys.path.insert(0, 'tests'); sys.path.insert(0, '.')
from indexsignals import config
from fake_kite import FakeKiteOptions
config.ensure_folders()
for f in os.listdir(config.ROOT):
    if f.endswith('.db') or f.startswith('instruments_'): os.remove(os.path.join(config.ROOT, f))
clock = {'t': datetime(2026, 10, 23, 9, 14, 0, tzinfo=config.IST)}
kite = FakeKiteOptions(clock['t']); now = lambda: clock['t']; config.now_ist = now
from indexsignals.engine import Engine
from indexsignals.dashboard import create_app, serve
eng = Engine(kite, telegram=None, clock=now); eng.quote_pause = 0; eng.start()
while clock['t'] < datetime(2026, 10, 23, 11, 12, tzinfo=config.IST):
    kite.now = clock['t']; eng.tick(clock['t']); clock['t'] += timedelta(seconds=5)
app = create_app(eng)
threading.Thread(target=lambda: serve(app, 8765), daemon=True).start()
time.sleep(2)
from playwright.sync_api import sync_playwright
OUT = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1400, 'height': 1100})
    pg.goto('http://127.0.0.1:8765'); time.sleep(2); pg.screenshot(path=f'{OUT}/dash_today.png', full_page=True)
    pg.click('text=Strategies'); time.sleep(2); pg.screenshot(path=f'{OUT}/dash_strategies.png', full_page=True)
    pg.click('nav >> text=Chart'); time.sleep(3); pg.screenshot(path=f'{OUT}/dash_chart.png')
    pg.click('nav >> text=Backtest'); pg.select_option('#yrs', '1'); pg.click('#runbt')
    for _ in range(90):
        time.sleep(3)
        if 'Period' in pg.inner_text('#btstat') or 'Error' in pg.inner_text('#btstat'): break
    pg.screenshot(path=f'{OUT}/dash_backtest.png', full_page=True)
    pg.click('nav >> text=Settings'); time.sleep(1); pg.screenshot(path=f'{OUT}/dash_settings.png')
    b.close()
print('ok')
