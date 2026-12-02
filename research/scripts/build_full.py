"""Build per-stock-day minute matrices (09:15..15:14 = 360 cols) from the 5-year npz files."""
import numpy as np, pandas as pd, os, glob, csv
SRC=__import__('os').environ.get('INDEXSIGNALS_HOME', '..') + '/stocks'; OUT='research_data/full'
uni=pd.read_csv(f'{SRC}/universe.csv'); syms=[s for s in uni.symbol if os.path.exists(f'{SRC}/{s}.npz')]
NC=360
# common trading days = days present in many stocks
alld={}
for s in syms:
    t=np.load(f'{SRC}/{s}.npz')['t']; d=np.unique(t//1440); 
    for x in d: alld[x]=alld.get(x,0)+1
days=np.array(sorted(k for k,v in alld.items() if v>=100)); nd=len(days); dpos={d:i for i,d in enumerate(days)}
print('days',nd, pd.Timestamp(days[0]*1440,unit='m').date(), pd.Timestamp(days[-1]*1440,unit='m').date())
ns=len(syms); shape=(ns,nd,NC)
mm={k:np.lib.format.open_memmap(f'{OUT}/{k}.npy',mode='w+',dtype=np.float32,shape=shape) for k in ('c','h','l','cv')}
op=np.full((ns,nd),np.nan,np.float32)
for si,s in enumerate(syms):
    z=np.load(f'{SRC}/{s}.npz'); t=z['t']; d=t//1440; m=t%1440-(9*60+15)
    ok=(m>=0)&(m<NC)&np.isin(d,days)
    di=np.array([dpos[x] for x in d[ok]]); mi=m[ok]
    for k in ('c','h','l'):
        a=np.full((nd,NC),np.nan,np.float32); a[di,mi]=z[k][ok]
        # forward fill missing minutes within a day
        df=pd.DataFrame(a.T).ffill().T.values; mm[k][si]=df
    v=np.zeros((nd,NC),np.float32); v[di,mi]=z['v'][ok]; mm['cv'][si]=np.cumsum(v,axis=1)
    o=np.full((nd,NC),np.nan,np.float32); o[di,mi]=z['o'][ok]; op[si]=o[:,0]
    if si%20==0: print(si,s,flush=True)
for k in mm: mm[k].flush()
np.save(f'{OUT}/open.npy',op); np.save(f'{OUT}/days.npy',days)
pd.Series(syms).to_csv(f'{OUT}/syms.csv',index=False)
print('done')
