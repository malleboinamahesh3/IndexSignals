"""Phase 2 check: run every plug-in through the app's backtester on the 5-year data and compare entries
with the research code that produced the study's numbers."""
import pickle, sys, time
import numpy as np, pandas as pd
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..', 'scripts')); sys.path.insert(0, '.')
import study2  # noqa
from indexsignals.frame import Frame
from indexsignals import backtest as BT
from indexsignals.strategies import load_all
SP = __import__('os').environ.get('RESEARCH_DATA', 'research_data')
mk = {n: pickle.load(open(f'{SP}/mk5_{n}.pkl', 'rb')) for n in ('NIFTY', 'SENSEX')}
vix = mk['NIFTY'].vix * 100; V = pd.DataFrame({'o': vix, 'h': vix, 'l': vix, 'c': vix})
t = time.time()
F = {n: Frame(n, mk[n].m, V) for n in mk}
F['NIFTY'].other = F['SENSEX']; F['SENSEX'].other = F['NIFTY']
print('frames built', round(time.time() - t), 's')
strategies = load_all({})
print('strategies loaded:', [s.id for s in strategies])
res = []; trades = []
for s in strategies:
    for n in s.indices:
        t = time.time()
        tr = BT.run(s, F[n]); trades.append(tr)
        sm = BT.summary(tr, len(F[n].days))
        res.append(dict(id=s.id, name=s.name, index=n, tier=s.tier(n), **sm, secs=round(time.time() - t)))
R = pd.DataFrame(res); pd.set_option('display.width', 250)
print(R.round(1).to_string())
T = pd.concat(trades); T.to_pickle(f'{SP}/app_bt_trades.pkl'); R.to_csv(f'{SP}/app_bt_summary.csv', index=False)
