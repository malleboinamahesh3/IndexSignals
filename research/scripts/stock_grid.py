exec(open('stock_rules.py').read().split("base=dict")[0])
import itertools
rows=[]
for rv,br,nf,gm,mx,chg in itertools.product([3.0,4.0],[0,60,75],[None,0.3,0.6],[None,1.5],[99,5.0],[2.0,2.5]):
    rule=dict(first=45,last=90,chg=chg,rv=rv,breadth=br,dist=0.5,maxchg=mx)
    if nf is not None: rule['nifty']=nf
    if gm is not None: rule['gapmax']=gm
    sig=s.signals(D,rule)
    r=run(sig,4,(60,22,10,6),True)
    if len(r)<300: continue
    i,o=r[r.date<SPLIT],r[r.date>=SPLIT]; yr=r.groupby(r.date.str[:4]).rs.sum()
    rows.append(dict(rv=rv,br=br,nifty=nf,gapmax=gm,maxchg=mx,chg=chg,n=len(r),per_day=len(r)/ND,days=r.date.nunique()/ND*100,win=(r.rs>0).mean()*100,
      win_in=(i.rs>0).mean()*100,win_out=(o.rs>0).mean()*100,avg=r.rs.mean(),avg_in=i.rs.mean(),avg_out=o.rs.mean(),yrs=(yr>0).sum()))
R=pd.DataFrame(rows); R.to_csv(f'{SP}/stock_grid.csv',index=False)
pd.set_option('display.width',250)
R['score']=np.minimum(R.avg_in,R.avg_out)
print(R.sort_values('score',ascending=False).head(15).round(1).to_string())
print(R[R.per_day>=1.0].sort_values('score',ascending=False).head(10).round(1).to_string())
