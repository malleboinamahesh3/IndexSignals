import sqlite3, pandas as pd, numpy as np
c=sqlite3.connect('/tmp/is14.db')
t=pd.read_sql("select * from trades where status='closed' and strategy in ('SC7M','SC3V','SC7','SC3')",c,parse_dates=['signal_time'])
L={'NIFTY':65,'SENSEX':20}
def leg(r):
    if pd.notna(r.itm_entry) and pd.notna(r.itm_exit): return r.itm_entry,r.itm_exit
    return r.atm_entry,r.atm_exit
t[['e','x']]=t.apply(lambda r: pd.Series(leg(r)),axis=1)
t['rs']=(t.x-t.e)*t.idx.map(L)-60; t['pct']=(t.x/t.e-1)*100
t=t[t.strategy.isin(['SC7M','SC3V'])].copy()
bars={}
for s in ('NIFTY','SENSEX'):
    b=pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{s}' and ts>='2026-11-25' order by ts",c,parse_dates=['ts']).set_index('ts')
    bars[s]=b
def feats(r):
    b=bars[r.idx]; ts=r.signal_time.floor('min')
    pre=b.loc[ts-pd.Timedelta(minutes=30):ts-pd.Timedelta(minutes=1)]
    if len(pre)<20: return pd.Series({'mv30':np.nan,'agree5':np.nan,'agree15':np.nan})
    mv=(pre.c.iloc[-1]-pre.c.iloc[0])/pre.c.iloc[0]*100*r.direction        # move in OUR direction, % of index
    day=b.loc[str(ts.date())]; day=day.loc[:ts-pd.Timedelta(minutes=1)]
    hist=b.loc[ts-pd.Timedelta(days=10):ts-pd.Timedelta(minutes=1)]
    out={'mv30':mv}
    for m,k in ((5,'agree5'),(15,'agree15')):
        cl=hist.c.resample(f'{m}min',label='right',closed='right').last().dropna()
        e=cl.ewm(span=20,adjust=False).mean()
        trend=np.sign(cl.iloc[-1]-e.iloc[-1]) if len(cl)>25 else 0
        slope=np.sign(e.iloc[-1]-e.iloc[-4]) if len(e)>5 else 0
        out[k]=1 if (trend==r.direction and slope==r.direction) else 0
    return pd.Series(out)
t=pd.concat([t,t.apply(feats,axis=1)],axis=1)
t.to_pickle('sc_feats.pkl')
print(t.groupby(['strategy','tier']).size(), t.day.min(), t.day.max(), t.day.nunique())
