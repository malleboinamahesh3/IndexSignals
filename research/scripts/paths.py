import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import backtest as BT, optionmodel as OM
from indexsignals.strategies import load_all
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb'))
which = sys.argv[1]
S={s.id:s for s in load_all({})}
LIVE=[('A1','NIFTY'),('A1','SENSEX'),('A2','SENSEX'),('A2','NIFTY'),('A3','NIFTY'),('A4','SENSEX'),('A5','NIFTY'),('A5','SENSEX')]+[(s,i) for s in ['N2R','N3','N5','N7','N8','N9'] for i in ['NIFTY','SENSEX']]
LIVE=[x for j,x in enumerate(LIVE) if j%2==int(which)]
paths=[]
def rec(r, stop, step, gap):
    paths.append(np.asarray(r, float)); return None
OM.trail_exit = rec
out=[]
for sid,n in LIVE:
    paths.clear()
    t=BT.run(S[sid],F[n])
    assert len(t)==len(paths), (sid,n,len(t),len(paths))
    t['path']=list(paths); t['exits']=[S[sid].exit_rule(n)]*len(t)
    out.append(t); print(sid,n,len(t),flush=True)
pd.concat(out).to_pickle(f'{SP}/paths_{which}.pkl')
