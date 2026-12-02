import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb'))
for n,f in F.items():
    d=len(f.days)-1; idx=np.flatnonzero(f.day==d)
    print(n,'avg range',round(f.drng[d],1),'open',f.d_open[d],'prev close',f.pc[d],'prev_dir',f.prev_dir[d],'nr4',f.nr4[d],'pc_pos',round(f.pc_pos[d],2))
    for i in idx[::3]:
        print(f"{pd.Timestamp(f.t[i]):%H:%M} c={f.c[i]:.1f} move={f.move_open(i,1):.2f} rsi={f.rsi()[i]:.0f} chop={f.chop()[i]:.0f} fromext={f.from_extreme(i,1):.2f} vwapatr={f.vwap_atr(i,1):.1f} vixchg={f.vix[i]-f.vix0[d]:.2f}")
