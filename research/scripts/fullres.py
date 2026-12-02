import numpy as np, pandas as pd, math, sqlite3, time
from scipy.special import ndtr
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data'); OUT=f'{SP}/full'
syms=pd.read_csv(f'{OUT}/syms.csv').iloc[:,0].values; days=np.load(f'{OUT}/days.npy'); ND=len(days); NS=len(syms)
dstr=np.array([str(pd.Timestamp(int(d)*1440,unit='m').date()) for d in days])
c=np.load(f'{OUT}/c.npy',mmap_mode='r'); h=np.load(f'{OUT}/h.npy',mmap_mode='r'); l=np.load(f'{OUT}/l.npy',mmap_mode='r'); cv=np.load(f'{OUT}/cv.npy',mmap_mode='r')
op=np.load(f'{OUT}/open.npy')
uni=pd.read_csv(__import__('os').environ.get('INDEXSIGNALS_HOME', '..') + '/stocks/universe.csv').set_index('symbol')
LOT=uni.loc[syms,'lot'].values.astype(float); STEP=pd.to_numeric(uni.loc[syms,'step'],errors='coerce').values
t0=time.time()
# daily levels
dc=np.array(c[:,:,-1]); dh=np.nanmax(h,axis=2); dl=np.nanmin(l,axis=2)
pc=np.full_like(dc,np.nan); pc[:,1:]=dc[:,:-1]; ph=np.full_like(dc,np.nan); ph[:,1:]=dh[:,:-1]; pl=np.full_like(dc,np.nan); pl[:,1:]=dl[:,:-1]
tr=np.fmax(dh-dl, np.fmax(abs(dh-pc),abs(dl-pc))); atr=pd.DataFrame(tr.T).rolling(20,min_periods=10).mean().shift(1).values.T/pc*100
valid=np.isfinite(pc)&np.isfinite(op)&(pc>0)
C=((np.asarray(c)/pc[:,:,None])-1)*100; H=((np.asarray(h)/pc[:,:,None])-1)*100; L=((np.asarray(l)/pc[:,:,None])-1)*100
C=C.astype(np.float32); H=H.astype(np.float32); L=L.astype(np.float32)
GAP=(op/pc-1)*100
# relative volume vs same minute over prior 20 days
cvv=np.asarray(cv); RV=np.full(cvv.shape,np.nan,np.float32)
for s in range(NS):
    base=pd.DataFrame(cvv[s]).rolling(20,min_periods=10).mean().shift(1).values
    RV[s]=cvv[s]/np.where(base>0,base,np.nan)
del cvv
# breadth: % of stocks above prev close each minute
upm=np.nansum(C>0,axis=0); tot=np.sum(np.isfinite(C),axis=0); BR=(upm/np.maximum(tot,1)*100).astype(np.float32)   # (ND,360)
cumH=np.fmax.accumulate(np.nan_to_num(H,nan=-1e9),axis=2); cumL=np.fmin.accumulate(np.nan_to_num(L,nan=1e9),axis=2)
# NIFTY % from prev close per minute (from IndexSignals live db)
con=sqlite3.connect(f'{SP}/live.db'); n=pd.read_sql("select ts,c from bars_1m where sym='NIFTY'",con,parse_dates=['ts']).set_index('ts')
n['d']=n.index.normalize(); n['m']=n.index.hour*60+n.index.minute-(9*60+15)
last=n.groupby('d').c.last(); prevc=last.shift(1)
NF=np.full((ND,360),np.nan,np.float32); dmap={pd.Timestamp(str(x)):i for i,x in enumerate(dstr)}
for d,g in n[(n.m>=0)&(n.m<360)].groupby('d'):
    if d in dmap and np.isfinite(prevc.get(d,np.nan)):
        a=np.full(360,np.nan); a[g.m.values]=g.c.values; a=pd.Series(a).ffill().values; NF[dmap[d]]=(a/prevc[d]-1)*100
print('loaded',round(time.time()-t0),'s', NS,'stocks',ND,'days', dstr[0], dstr[-1], flush=True)
SPLIT=int(ND*0.6)
# ---------- option model (same as study: ITM 1 step, vol from ATR, 12 days to expiry)
def bs(spot,k,t,vol,call,r=0.065):
    t=np.maximum(t,1e-6); sq=vol*np.sqrt(t); d1=(np.log(spot/k)+(r+vol*vol/2)*t)/sq; d2=d1-sq
    return spot*ndtr(d1)-k*np.exp(-r*t)*ndtr(d2) if call else k*np.exp(-r*t)*ndtr(-d2)-spot*ndtr(-d1)
def prem_path(s,d,t,call,j=-1,end=345):
    spot=100+C[s,d,t:end+1].astype(float); st=STEP[s]/pc[s,d]*100 if np.isfinite(STEP[s]) else 1.0; st=min(max(st,0.25),5)
    atm=round(spot[0]/st)*st; k=atm+j*st if call else atm-j*st
    a=atr[s,d] if np.isfinite(atr[s,d]) else 2.5; vol=max(0.22,a/100*math.sqrt(250)*0.8)
    return bs(spot,k,(12-np.arange(len(spot))/375)/250,vol,call)
def path_exit(r,target,stop,step,gap):
    lvl=-stop; best=-1e9
    for v in r[1:]:
        if v>=target: return target
        if v<=lvl: return v
        best=max(best,v)
        if step and best>=step: lvl=max(lvl,np.floor(best/step)*step-gap)
    return r[-1] if len(r)>1 else 0
def trade(s,d,t,call,ex=(60,22,10,6),j=-1,end=345):
    p=prem_path(s,d,t,call,j,end)
    if len(p)<2 or not np.all(np.isfinite(p)) or p[0]<=0: return None
    e=p[0]*1.005; r=(p*0.995-e)/e*100; ret=path_exit(r,*ex)
    cost=p[0]/100*pc[s,d]*(1+C[s,d,t]/100)*LOT[s]
    return ret, ret/100*cost-60, cost
def run(sig, ex=(60,22,10,6), cap=4, end=345, j=-1):
    """sig: DataFrame s,d,t,call,score. Picks first-come then score, cap per day."""
    if len(sig)==0: return pd.DataFrame(columns=['d','sym','ret','rs','cost'])
    sig=sig.sort_values(['d','t','score'],ascending=[True,True,False]).groupby('d').head(cap)
    out=[]
    for x in sig.itertuples():
        r=trade(x.s,x.d,x.t,x.call,ex,j,end)
        if r: out.append((x.d,syms[x.s],x.t,*r))
    return pd.DataFrame(out,columns=['d','sym','t','ret','rs','cost'])
def summ(lab,r):
    if len(r)<20: print(f'{lab:60s} only {len(r)} trades'); return None
    i,o=r[r.d<SPLIT],r[r.d>=SPLIT]; yr=r.groupby(pd.Series(dstr[r.d.values]).str[:4].values).rs.sum()
    row=dict(n=len(r),per_day=len(r)/ND,days=r.d.nunique()/ND*100,win=(r.rs>0).mean()*100,win_in=(i.rs>0).mean()*100,win_out=(o.rs>0).mean()*100,
             avg=r.rs.mean(),avg_in=i.rs.mean(),avg_out=o.rs.mean(),yrs=(yr>0).sum(),nyrs=len(yr))
    print(f"{lab:60s} n {row['n']:5d} /day {row['per_day']:4.2f} days {row['days']:3.0f}% win {row['win']:5.1f} (in {row['win_in']:4.1f}/out {row['win_out']:4.1f}) avg ₹{row['avg']:5.0f} (in {row['avg_in']:5.0f}/out {row['avg_out']:5.0f}) yrs+ {row['yrs']}/{row['nyrs']}",flush=True)
    return row
def first_hit(mask, t_from, t_to):
    """mask (NS,ND,T) over columns t_from..t_to -> DataFrame of first minute per stock-day."""
    sub=mask[:,:,t_from:t_to+1]; anyh=sub.any(axis=2); s,d=np.nonzero(anyh)
    t=sub[s,d].argmax(axis=1)+t_from
    return s,d,t
