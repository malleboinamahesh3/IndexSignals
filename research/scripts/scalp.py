import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb')); L=pd.read_pickle(f'{SP}/live_paths.pkl')
LOT={'NIFTY':65,'SENSEX':25}
def ex(r,tgt,stop,step=0,gap=0):
    lvl=-stop;best=-1e9
    for j,v in enumerate(r[1:],1):
        if v>=tgt: return tgt,j
        if v<=lvl: return v,j
        best=max(best,v)
        if step and best>=step: lvl=max(lvl,np.floor(best/step)*step-gap)
    return r[-1],len(r)-1
print('--- A) our real-alert set (4,140 trades) with different exits ---')
for lab,e in [('current trail',None),('target +5%, stop -20%',(5,20)),('target +5%, stop -10%',(5,10)),('target +5%, stop -5%',(5,5)),('target +10%, stop -10%',(10,10))]:
    out=[]
    for x in L.itertuples():
        st,sp,g=x.exits
        v,_=ex(x.path,999,st,sp,g) if e is None else ex(x.path,*e)
        out.append(v/100*x.premium*LOT[x.index]-60)
    a=np.array(out); print(f'{lab:24s} win {(a>0).mean()*100:5.1f}%  avg ₹{a.mean():5.0f}  total ₹{a.sum()/1e5:5.1f} lakh')
print('--- B) 1-min EMA 9/21 cross + RSI (their style), 09:30-15:00, one trade at a time ---')
def rsi(c,n=14):
    d=np.diff(c,prepend=c[0]); up=pd.Series(np.clip(d,0,None)).ewm(alpha=1/n,adjust=False).mean(); dn=pd.Series(np.clip(-d,0,None)).ewm(alpha=1/n,adjust=False).mean()
    return (100-100/(1+up/dn)).values
for sym in ('NIFTY','SENSEX'):
    f=F[sym]; nd=len(f.days)
    for kind in ('EMA','SMA'):
        for tgt,stop in ((5,5),(5,10),(5,20),(10,10)):
            res=[]
            for d in range(21,nd):
                o,h,l,c,mins=f.minute_data(d)
                if len(c)<360: continue
                cc=pd.Series(c)
                a,b=(cc.ewm(span=9,adjust=False).mean(),cc.ewm(span=21,adjust=False).mean()) if kind=='EMA' else (cc.rolling(9).mean(),cc.rolling(21).mean())
                sg=np.sign((a-b).values); x=np.r_[0,np.diff(sg)]; r=rsi(c)
                day=pd.Timestamp(f.days[d]); vx=f.vix_at(d,15,f.vix0[d] if np.isfinite(f.vix0[d]) else 15)
                k=15; busy=-1
                for k in range(15,346):
                    if k<=busy or x[k]==0: continue
                    call=x[k]>0
                    if kind=='EMA' and ((call and r[k]>=70) or ((not call) and r[k]<=30)): continue
                    p,_=OM.premium_path(sym,day,k+1,c[k+1:361],vx,call,'ATM',True,0.5,1.05)
                    if len(p)<2: continue
                    e=p[0]*1.003; rr=(p*0.997-e)/e*100; v,j=ex(rr,tgt,stop); busy=k+1+j
                    res.append(v/100*p[0]*LOT[sym]-60)
            a=np.array(res); print(f'{sym} {kind} target +{tgt}% stop -{stop}%: {len(a)/ (nd-21):4.1f} trades/day  win {(a>0).mean()*100:5.1f}%  avg ₹{a.mean():5.0f}')
