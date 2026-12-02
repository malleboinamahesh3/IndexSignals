import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb'))
nd=len(F['NIFTY'].days); split=int(nd*0.6)
for SL in (40, 25):
  for n in ('NIFTY','SENSEX'):
    f=F[n]; res=[]
    for d in range(21,len(f.days)):
        o,h,l,c,mins=f.minute_data(d)
        if len(c)<361: continue
        day=pd.Timestamp(f.days[d]); vix=f.vix_at(d,15,f.vix0[d] if np.isfinite(f.vix0[d]) else 15)
        k=15; tot=0
        ce,ks=OM.premium_path(n,day,k,c[k:361],vix,True,'ATM',False,0.5,1.05)
        pe,_=OM.premium_path(n,day,k,c[k:361],vix,False,'ATM',False,0.5,1.05,strike=ks)
        for p in (ce,pe):
            sold=p[0]*(1-0.003); hit=np.flatnonzero(p>=sold*(1+SL/100))
            back=(sold*(1+SL/100) if len(hit) else p[-1])*(1+0.003)
            tot+= (sold-back)*OM.LOT[n]
        res.append((d,str(day.date()),tot-120))
    R=pd.DataFrame(res,columns=['d','date','rs']); late=R[R.d>=split]; yr=R.groupby(R.date.str[:4]).rs.sum()
    print(f"SL {SL}% {n}: days {len(R)} win {(R.rs>0).mean()*100:.1f}% avg {R.rs.mean():.0f} worst {R.rs.min():.0f} best {R.rs.max():.0f} | last40% win {(late.rs>0).mean()*100:.1f} avg {late.rs.mean():.0f} | years {(yr>0).sum()}/{len(yr)}")
