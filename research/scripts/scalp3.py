import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM, indicators as I
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb')); LOT={'NIFTY':65,'SENSEX':25}
def run_exit(r, tgt, stop, step=0, gap=0, own=None):
    lvl=-stop; best=-1e9
    for j,v in enumerate(r[1:],1):
        if v>=tgt: return tgt,j
        if v<=lvl: return v,j
        if own is not None and own(j): return v,j
        best=max(best,v)
        if step and best>=step: lvl=max(lvl,np.floor(best/step)*step-gap)
    return r[-1],len(r)-1
def ema(x,n): return pd.Series(x).ewm(span=n,adjust=False).mean().values
def rsi(c,n=14):
    d=np.diff(c,prepend=c[0]); up=pd.Series(np.clip(d,0,None)).ewm(alpha=1/n,adjust=False).mean(); dn=pd.Series(np.clip(-d,0,None)).ewm(alpha=1/n,adjust=False).mean()
    return (100-100/(1+up/dn.replace(0,1e-9))).values
def agg(c,h,l,n):   # n-minute candles from 1-minute (close at minute n-1, 2n-1, ...)
    k=len(c)//n; return c[n-1::n][:k], np.array([h[i*n:(i+1)*n].max() for i in range(k)]), np.array([l[i*n:(i+1)*n].min() for i in range(k)])
def simulate(sym, signal_fn, exit_cfg, first=5, last=345):
    f=F[sym]; res=[]
    for d in range(21,len(f.days)):
        o,h,l,c,mins=f.minute_data(d)
        if len(c)<361: continue
        ctx=signal_fn(f,d,o,h,l,c)
        if ctx is None: continue
        sig, own_exit = ctx
        day=pd.Timestamp(f.days[d]); vx=f.vix_at(d,15,f.vix0[d] if np.isfinite(f.vix0[d]) else 15)
        busy=-1
        for k in range(first,last+1):
            if k<=busy or sig[k]==0: continue
            call=sig[k]>0
            p,_=OM.premium_path(sym,day,k+1,c[k+1:361],vx,call,'ATM',True,0.5,1.05)
            if len(p)<2: continue
            e=p[0]*1.003; rr=(p*0.997-e)/e*100
            own=(lambda j,k=k,call=call: own_exit(k+1+j,call)) if own_exit else None
            v,j=run_exit(rr,*exit_cfg,own=own); busy=k+1+j
            res.append((d,v/100*p[0]*LOT[sym]-60,j))
    return pd.DataFrame(res,columns=['d','rs','mins'])
def report(lab,sym,r,nd):
    if len(r)<30: print(f'{lab:52s} {sym}: {len(r)} trades'); return
    sp=int(nd*0.6); i,o=r[r.d<sp],r[r.d>=sp]
    print(f'{lab:52s} {sym}: {len(r)/(nd-21):4.1f}/day  hold {r.mins.median():3.0f}m  win {(r.rs>0).mean()*100:5.1f}% (in {(i.rs>0).mean()*100:4.1f}/out {(o.rs>0).mean()*100:4.1f})  avg ₹{r.rs.mean():5.0f} (in {i.rs.mean():5.0f}/out {o.rs.mean():5.0f})',flush=True)

# ---- S2 VWAP-proxy + MACD (1-min), exit on MACD reversal
def s2(f,d,o,h,l,c):
    tp=(h+l+c)/3; vw=np.cumsum(tp)/np.arange(1,len(tp)+1); m,sg,_=I.macd(c); x=np.r_[0,np.diff(np.sign(m-sg))]
    sig=np.where((x>0)&(c>vw),1,np.where((x<0)&(c<vw),-1,0)); flip=np.sign(m-sg)
    return sig, (lambda t,call: t<len(flip) and ((flip[t]<0) if call else (flip[t]>0)))
# ---- S3 Bollinger + RSI reversal (1-min), exit at middle band
def s3(f,d,o,h,l,c):
    mid,up,lo=I.bollinger(c,20,2.0) if hasattr(I,'bollinger') else (None,None,None)
    r=rsi(c); sig=np.zeros(len(c),int)
    for k in range(21,len(c)):
        if c[k-1]<lo[k-1] and r[k-1]<30 and r[k]>=30: sig[k]=1
        if c[k-1]>up[k-1] and r[k-1]>70 and r[k]<=70: sig[k]=-1
    return sig, (lambda t,call: t<len(c) and ((c[t]>=mid[t]) if call else (c[t]<=mid[t])))
# ---- S4 trend-day pullback scalp (our edge): day move >= thr x avg range; 1-min pullback to EMA20 then close back above EMA9
def s4factory(thr=0.75):
    def s4(f,d,o,h,l,c):
        rng=f.drng[d]
        if not np.isfinite(rng) or rng<=0: return None
        mv=(c-c[0])/rng; e9,e20=ema(c,9),ema(c,20); sig=np.zeros(len(c),int)
        for k in range(21,len(c)):
            if mv[k]>=thr and l[k-1]<=e20[k-1] and c[k]>e9[k] and c[k-1]<=e9[k-1]: sig[k]=1
            if mv[k]<=-thr and h[k-1]>=e20[k-1] and c[k]<e9[k] and c[k-1]>=e9[k-1]: sig[k]=-1
        return sig, None
    return s4
# ---- S6 Supertrend(5,2) on 3-min candles (micro-trend), exit on flip
def s6(f,d,o,h,l,c):
    c3,h3,l3=agg(c,h,l,3); up,_=I.supertrend(h3,l3,c3,5,2.0); x=np.r_[0,np.diff(up.astype(int))]
    sig=np.zeros(len(c),int); st=np.zeros(len(c))
    for i in range(len(c3)):
        t=i*3+2
        if t<len(c): sig[t]=1 if x[i]>0 else (-1 if x[i]<0 else 0); st[t:]=1 if up[i] else -1
    return sig, (lambda t,call: t<len(st) and ((st[t]<0) if call else (st[t]>0)))
# ---- S7 trend-day breakout scalp: on trend day, 1-min close breaks the last 15-min high (low)
def s7(f,d,o,h,l,c):
    rng=f.drng[d]
    if not np.isfinite(rng) or rng<=0: return None
    mv=(c-c[0])/rng; sig=np.zeros(len(c),int)
    for k in range(16,len(c)):
        if mv[k]>=0.75 and c[k]>h[k-15:k].max(): sig[k]=1
        if mv[k]<=-0.75 and c[k]<l[k-15:k].min(): sig[k]=-1
    return sig, None
for sym in ('NIFTY','SENSEX'):
    nd=len(F[sym].days)
    report('S2 VWAP + MACD, exit on MACD flip, stop -10%',sym,simulate(sym,s2,(999,10)),nd)
    report('S3 Bollinger+RSI reversal, exit mid band, stop -10%',sym,simulate(sym,s3,(999,10)),nd)
    report('S6 Supertrend(5,2) 3-min, exit on flip, stop -15%',sym,simulate(sym,s6,(999,15)),nd)
    for ex,lab in (((10,10),'target +10% stop -10%'),((999,15,8,4),'stop -15% trail 8/4'),((999,20,10,6),'stop -20% trail 10/6')):
        report(f'S4 trend-day pullback scalp, {lab}',sym,simulate(sym,s4factory(),ex),nd)
        report(f'S7 trend-day 15-min breakout scalp, {lab}',sym,simulate(sym,s7,ex),nd)
