import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import backtest as BT
from indexsignals.strategies.n2r_trend_day_rsi60 import N2R
from indexsignals.strategies.n3_momentum_burst import N3
from indexsignals.strategies.base import Signal
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb'))
nd=len(F['NIFTY'].days); split=int(nd*0.6)
def mk(base, mode, x, y=0.4):
    class V(base):
        id=f"{base.id}-{mode}{x}"
        def check(self, f, i, s):
            mo, mc = f.move_open, f.move_close
            if mode=='open': f.move_open = lambda i_, s_: mo(i_, s_)
            elif mode=='close': f.move_open = lambda i_, s_: mc(i_, s_) - x + 0.75
            elif mode=='either': f.move_open = lambda i_, s_: max(mo(i_, s_), 0.76 if (mc(i_, s_)>x and mo(i_, s_)>y) else -9)
            try: return super().check(f, i, s)
            finally: f.move_open = mo
    return V()
for base in (N2R, N3):
    for mode,x in [('open',0),('close',1.0),('close',1.25),('either',1.0),('either',1.25)]:
        s=mk(base,mode,x); T=pd.concat([BT.run(s,F[n]) for n in ('NIFTY','SENSEX')])
        late=T[T.d>=split]
        print(f"{s.id:16s} trades {len(T):4d} win {(T.rs>0).mean()*100:5.1f} avg {T.rs.mean():5.0f} | last40% n {len(late)} win {(late.rs>0).mean()*100:5.1f} avg {late.rs.mean():5.0f}", flush=True)
