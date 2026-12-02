import sys, pickle, numpy as np, pandas as pd
sys.path.insert(0,'../scripts'); import study2 as s
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
D=pickle.load(open(f'{SP}/D5.pkl','rb')); dates=D.dates; SPLIT=dates[int(len(dates)*0.6)]; ND=len(dates)
def path_exit(r, target, stop, step, gap, strict):
    rr=r[1:]; lvl=-stop; best=-1e9
    for v in rr:
        if v>=target: return target
        if v<=lvl: return v if strict else (lvl if lvl>=0 else min(v,lvl))
        best=max(best,v)
        if step and best>=step: lvl=max(lvl, np.floor(best/step)*step-gap)
    return rr[-1] if len(rr) else 0
cache={}
def run(sig, cap, ex, strict):
    pk=s.pick(sig,cap) if len(sig) else sig
    out=[]
    for tr in pk.itertuples():
        key=(tr.row,tr.t,tr.call)
        if key not in cache: cache[key]=s.premium_path(D,tr.row,tr.t,tr.call)
        prem=cache[key]
        if not np.all(np.isfinite(prem)) or prem[0]<=0: continue
        e=prem[0]*1.005; r=(prem*0.995-e)/e*100; ret=path_exit(r,*ex,strict)
        spot=D.prev_close[tr.row]*(1+D.C[tr.row,tr.t]/100); lot=D.lot[tr.row] if np.isfinite(D.lot[tr.row]) else 0
        cost=prem[0]/100*spot*lot
        out.append((tr.date,tr.sym,ret,ret/100*cost-60,cost))
    return pd.DataFrame(out,columns=['date','sym','ret','rs','cost'])
def summ(lab,r):
    if len(r)==0: print(lab,'none'); return
    i,o=r[r.date<SPLIT],r[r.date>=SPLIT]; yr=r.groupby(r.date.str[:4]).rs.sum()
    print(f"{lab:58s} n {len(r):5d} /day {len(r)/ND:4.2f} days {r.date.nunique()/ND*100:4.0f}% win {(r.rs>0).mean()*100:5.1f} (in {(i.rs>0).mean()*100:4.1f}/out {(o.rs>0).mean()*100:4.1f}) avg ₹{r.rs.mean():6.0f} out ₹{o.rs.mean():6.0f} yrs+ {(yr>0).sum()}/{len(yr)} cost ₹{r.cost.median():6.0f}")
base=dict(first=45,last=90,chg=2.5,rv=4.0,breadth=75,dist=0.5)
V={
 'v10 R1 A (chg2.5 rv4 br75, top4)':(base,4),
 'v6-like (chg2.5 rv3 no breadth, top4)':(dict(base,rv=3.0,breadth=0),4),
 'mid: rv3 br65 top4':(dict(base,rv=3.0,breadth=65),4),
 'mid: rv3.5 br70 top4':(dict(base,rv=3.5,breadth=70),4),
 'R1 B (chg3 rv3.5 br60 10:15-11:00)':(dict(first=60,last=105,chg=3.0,rv=3.5,breadth=60,dist=0.5),4),
 'R1 A until 11:00':(dict(base,last=105),4),
}
for strict in (False,True):
    print('\n=== exits', 'STRICT fills (minute price)' if strict else 'stop-level fills', '===')
    for lab,(rule,cap) in V.items():
        sig=s.signals(D,rule); summ(lab, run(sig,cap,(60,22,10,6),strict))
