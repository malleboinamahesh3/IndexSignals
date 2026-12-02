import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb')); L=pd.read_pickle(f'{SP}/live_paths.pkl')
L=L[L['index']=='SENSEX']; f=F['NIFTY']; dmap={pd.Timestamp(x):i for i,x in enumerate(f.days)}
out=[]
for x in L.itertuples():
    d=dmap.get(pd.Timestamp(x.date)); 
    if d is None: continue
    o,h,l,c,mins=f.minute_data(d); k=int(x.entry_k); kx=int(x.exit_k)
    if len(c)<=kx: continue
    day=pd.Timestamp(f.days[d]); call=x.direction>0; vx=f.vix_at(d,k,f.vix0[d] if np.isfinite(f.vix0[d]) else 15)
    seg=c[k:kx+1]; atm=round(seg[0]/50)*50
    for cap in (50,100):
        for j in range(60):
            K=atm+j*50 if call else atm-j*50
            if OM.premium_path('NIFTY',day,k,seg[:1],vx,call,'ATM',True,0.5,1.05,strike=K)[0][0]<=cap: break
        p,_=OM.premium_path('NIFTY',day,k,seg,vx,call,'ATM',True,0.5,1.05,strike=K)
        e=p[0]*1.003; r=(p*0.997-e)/e*100; te=OM.trail_exit(r,30,10,6); ret=te[0] if te else r[-1]
        out.append((cap,p[0],ret,ret/100*p[0]*65-60))
R=pd.DataFrame(out,columns=['cap','p0','ret','rs'])
for cap,g in R.groupby('cap'): print(f"SENSEX alert -> NIFTY <=₹{cap}: n {len(g)} win {(g.rs>0).mean()*100:.1f}% avg ₹{g.rs.mean():.0f} cost ₹{(g.p0*65).mean():.0f} ret/cost {g.rs.sum()/(g.p0*65).sum()*100:.1f}%")
