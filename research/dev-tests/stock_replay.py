"""Replay one day through the live StockEngine with a fake Kite built from the 5-year stock files."""
import os, sys, shutil, math, time as _t
from datetime import datetime, timedelta, date
import numpy as np, pandas as pd, sqlite3
DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-11-30"
SP = __import__('os').environ.get('RESEARCH_DATA', 'research_data')
SRC = __import__('os').environ.get('INDEXSIGNALS_HOME', '..') + '/stocks'
H = f'{SP}/ishome_stock_{DAY}'
os.environ['INDEXSIGNALS_HOME'] = H
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
from scipy.special import ndtr
D0 = int(pd.Timestamp(DAY).value // 60_000_000_000 // 1440)
uni = pd.read_csv(f'{SRC}/universe.csv')
# test home: stock files cut before the replay day; keep the day itself for the fake feed
if not os.path.exists(f'{H}/stocks/universe.csv'):
    os.makedirs(f'{H}/stocks', exist_ok=True); shutil.copy(f'{SRC}/universe.csv', f'{H}/stocks/universe.csv')
    for s in uni.symbol:
        z = np.load(f'{SRC}/{s}.npz'); keep = z['t'] // 1440 < D0
        np.savez_compressed(f'{H}/stocks/{s}.npz', **{k: z[k][keep] for k in z.files})
feed = {}
for s in uni.symbol:
    z = np.load(f'{SRC}/{s}.npz'); t = z['t']; sel = t // 1440 == D0
    prev = t // 1440 < D0
    if sel.sum() == 0 or prev.sum() == 0: continue
    m = t[sel] % 1440 - 555
    feed[s] = dict(m=m, o=z['o'][sel], h=z['h'][sel], l=z['l'][sel], c=z['c'][sel], v=np.cumsum(z['v'][sel]), pc=float(z['c'][prev][-1]))

from indexsignals import config
config.ensure_folders()
CLOCK = {'t': datetime.fromisoformat(DAY + 'T09:15:00')}
STEP = dict(zip(uni.symbol, pd.to_numeric(uni.step, errors='coerce'))); LOTS = dict(zip(uni.symbol, uni.lot))


def bs(S, K, T, v, call, r=0.065):
    sq = v * math.sqrt(T); d1 = (math.log(S / K) + (r + v * v / 2) * T) / sq; d2 = d1 - sq
    return S * ndtr(d1) - K * math.exp(-r * T) * ndtr(d2) if call else K * math.exp(-r * T) * ndtr(-d2) - S * ndtr(-d1)


class FakeStockKite:
    def __init__(self):
        self.exp = [date(2026, 12, 29), date(2027, 1, 26)]
        self.opts = {}

    def _spot(self, s):
        f = feed[s]; m = (CLOCK['t'].hour * 60 + CLOCK['t'].minute) - 555
        i = np.searchsorted(f['m'], m, side='right') - 1   # last completed or current minute
        return f, max(i, 0)

    def quote(self, names):
        out = {}
        for n in names:
            ex, sym = n.split(':', 1)
            if ex == 'NSE' and sym in feed:
                f, i = self._spot(sym)
                out[n] = {'last_price': float(f['c'][i]), 'volume': float(f['v'][i]),
                          'ohlc': {'open': float(f['o'][0]), 'high': float(f['h'][:i + 1].max()), 'low': float(f['l'][:i + 1].min()), 'close': f['pc']}}
            elif ex == 'NFO' and sym in self.opts:
                name, e, k, typ = self.opts[sym]; f, i = self._spot(name); S = float(f['c'][i])
                T = max((e - CLOCK['t'].date()).days, 1) / 365; p = max(bs(S, k, T, 0.35, typ == 'CE'), 0.05)
                out[n] = {'last_price': p, 'oi': 1000, 'volume': 500,
                          'depth': {'buy': [{'price': round(p * 0.995, 2)}], 'sell': [{'price': round(p * 1.005, 2)}]}}
        return out

    def ltp(self, names):
        return {n: v['last_price'] for n, v in self.quote(names).items()}

    def instruments(self, exchange):
        rows = []
        for s in feed:
            st = STEP.get(s); spot = feed[s]['pc']
            if not np.isfinite(st): continue
            base = round(spot / st) * st
            for e in self.exp:
                for j in range(-15, 16):
                    k = base + j * st
                    for typ in ('CE', 'PE'):
                        ts = f"{s}{e:%y%b}{k:g}{typ}".upper()
                        self.opts[ts] = (s, e, k, typ)
                        rows.append({'tradingsymbol': ts, 'exchange': 'NFO', 'name': s, 'expiry': e.isoformat(), 'strike': k,
                                     'instrument_type': typ, 'lot_size': LOTS[s], 'segment': 'NFO-OPT'})
        return rows

    def historical(self, *a, **k): return []


# NIFTY % change per minute for the day (from IndexSignals' own database)
con = sqlite3.connect(f'{SP}/live.db'); n = pd.read_sql("select ts,c from bars_1m where sym='NIFTY'", con, parse_dates=['ts']).set_index('ts').c
pcN = n[n.index < DAY].iloc[-1]; nd = n[(n.index >= DAY) & (n.index < pd.Timestamp(DAY) + pd.Timedelta(days=1))]
def nifty_chg(now):
    x = nd[nd.index <= now.replace(second=0)]
    return float((x.iloc[-1] / pcN - 1) * 100) if len(x) else None

from indexsignals.stock_engine import StockEngine
msgs = []
def notify(trade, text, live, kind): msgs.append((CLOCK['t'], live, text)); print(f"[{CLOCK['t']:%H:%M:%S}] {'' if live else '(paper) '}{text}\n")
kite = FakeStockKite()
se = StockEngine(kite, lambda: CLOCK['t'], {}, notify); se.quote_pause = 0
se.start()
_real = _t.time
while CLOCK['t'].hour * 60 + CLOCK['t'].minute <= 15 * 60 + 2:
    now = CLOCK['t']
    se.last_poll = 0           # poll every simulated step
    prices = kite.ltp(sorted(se.leg_symbols()))
    se.on_prices(prices, now)
    se.tick(now, nifty_chg(now))
    CLOCK['t'] = now + timedelta(seconds=20)
print(se.end_of_day(CLOCK['t']))

if os.environ.get("DASH"):
    import threading, types
    from indexsignals import dashboard
    CLOCK['t'] = datetime.fromisoformat(DAY + 'T10:40:00')
    from indexsignals.strategies import load_all
    eng = types.SimpleNamespace(strategies=load_all({}), stocks=se, messages=[(t, ('stock_entry' if 'BUY' in x else 'stock_exit'), x, live) for t, live, x in msgs])
    app = dashboard.create_app(eng)
    dashboard.config.now_ist = lambda: CLOCK['t']
    th = threading.Thread(target=lambda: app.run(port=8799), daemon=True); th.start(); _t.sleep(2)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1400, "height": 1700})
        pg.goto("http://127.0.0.1:8799/"); _t.sleep(1.5)
        pg.click("text=📈 Stocks"); _t.sleep(2.5)
        pg.screenshot(path=f"{SP}/shots/stocks_{DAY}.png", full_page=True); b.close()
    print("shot saved")
