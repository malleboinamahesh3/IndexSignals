import sys, os, pickle
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
os.environ['INDEXSIGNALS_HOME'] = 'research_data/ishome4'
import numpy as np, pandas as pd
from indexsignals import config
from indexsignals.market import Market, Store
from indexsignals.frame import Frame
from indexsignals import backtest as BT
from indexsignals.strategies import load_all
DB = 'research_data/live.db'
st = Store(DB)
mk = Market(None, settings=config.DEFAULTS, store=st)
now = pd.Timestamp('2026-11-30 16:00')
start = pd.Timestamp('2021-10-01')
data = {s: mk._clean(st.load(s, start), now) for s in ['NIFTY', 'SENSEX', 'VIX']}
F = {n: Frame(n, data[n], data['VIX']) for n in config.INDICES}
F['NIFTY'].other, F['SENSEX'].other = F['SENSEX'], F['NIFTY']
pickle.dump(F, open('research_data/F_live.pkl', 'wb'))
print({n: (len(F[n].days), F[n].days[-1]) for n in F})
