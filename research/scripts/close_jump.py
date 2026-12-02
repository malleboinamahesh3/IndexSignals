import sqlite3, pandas as pd, numpy as np
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
c=sqlite3.connect(f'{SP}/live.db')
for s in ['NIFTY','SENSEX']:
    d=pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{s}' and ts>='2024-01-01'",c,parse_dates=['ts']).set_index('ts')
    d['day']=d.index.normalize(); d['m']=d.index.hour*60+d.index.minute
    g=d.groupby('day')
    rows=[]
    for day,x in g:
        x=x.set_index('m')
        if 9*60+15 not in x.index or 15*60+14 not in x.index or 15*60+29 not in x.index: continue
        late=x.loc[15*60+16:15*60+28]
        frozen=len(late)>5 and (late.h-late.l).abs().max()<0.01
        rows.append(dict(day=day,frozen=frozen,o=x.loc[555,'o'],p1514=x.loc[914,'c'],p1500=x.loc[900,'c'],close=x.loc[929,'c'],hi=x.h.max(),lo=x.l.min()))
    r=pd.DataFrame(rows); r['rng20']=(r.hi-r.lo).rolling(20).mean().shift()
    r['move']=(r.p1514-r.o)/r.rng20; r['jump']=(r.close-r.p1514)/r.rng20; r['last15']=(r.p1514-r.p1500)/r.rng20
    fz=r[r.frozen]
    print(s,'frozen days',len(fz),'first',fz.day.min().date() if len(fz) else None,'of',len(r))
    z=fz.dropna()
    print(' mean |jump| x range',round(z.jump.abs().mean(),3),' jump same sign as day move %',round((np.sign(z.jump)==np.sign(z.move)).mean()*100,1))
    big=z[z.move.abs()>0.5]
    print(' days with |move|>0.5: n',len(big),'jump same dir %',round((np.sign(big.jump)==np.sign(big.move)).mean()*100,1),'avg signed jump',round((big.jump*np.sign(big.move)).mean(),3))
    print(z.tail(8)[['day','move','jump']].round(2).to_string())
