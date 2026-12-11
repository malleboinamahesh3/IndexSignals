import sqlite3, pandas as pd, numpy as np
con=sqlite3.connect('/tmp/is.db')
t=pd.read_sql("select * from trades where status='closed'",con)
t['lotf']=np.where(t.idx=='SENSEX',20,65)
useitm=t.itm_entry.notna()
ent=np.where(useitm,t.itm_entry,t.atm_entry); ex=np.where(useitm,t.itm_exit,t.atm_exit)
t['rs']=(ex-ent)*t.lotf-60; t['pct']=(ex-ent)/ent*100
t['sec']=np.where(t.strategy.str.startswith('SC'),'scalp','index')
real=pd.read_csv('/home/claude/indexsignals/research/results/real_index_summary_2026-12-11.csv'); real=real[real.kind=='REAL'].set_index(['id','sym'])
def agg(x):
    return pd.Series({'tier':'/'.join(sorted(x.tier.unique())),'n':len(x),'days':x.day.nunique(),'win%':round((x.rs>0).mean()*100),
        'avg':round(x.rs.mean()),'total':round(x.rs.sum()),'best':round(x.rs.max()),'worst':round(x.rs.min())})
g=t.groupby(['sec','strategy','idx']).apply(agg).reset_index()
g['5yr_avg']=[real.rs.get((s,i),np.nan) for s,i in zip(g.strategy,g.idx)]
g['5yr_avg']=g['5yr_avg'].round()
pd.set_option('display.width',200)
for sec in ['index','scalp']:
    print(g[g.sec==sec].sort_values('total',ascending=False).to_string(index=False))
print('\nBY TIER'); print(t.groupby(['sec','tier']).rs.agg(n='size',win=lambda r:round((r>0).mean()*100),avg='mean',total='sum').round())
print('\nBY DAY live (non-confirm)'); print(t[t.tier=='live'].groupby('day').rs.agg(['count','sum']).round())
b=pd.read_sql("select * from budget where exit is not null",con)
print('\nBUDGET'); print(b.groupby(['label']).agg(n=('rs','size'),win=('rs',lambda r:round((r>0).mean()*100)),avg=('rs','mean'),total=('rs','sum')).round())
s=pd.read_sql("select * from stock_trades",con)
print('\nSTOCKS'); print(s[['day','strategy','tier','sym','leg','entry','exit','pnl','rs','exit_reason']].to_string())
t.to_csv('/home/claude/indexsignals/research/results/app_trades_since_start_2026-12-11.csv',index=False)
g.to_csv('/home/claude/indexsignals/research/results/app_by_strategy_2026-12-11.csv',index=False)
