import os, sys, pickle, copy, time
S="/home/claude/indexsignals/research/scripts"; sys.path.insert(0,S); sys.path.insert(0,"/home/claude/indexsignals/app")
os.environ.setdefault("DHAN_DATA","/mnt/user-data/uploads/Documents/IndexSignals/dhan_data/combined")
import numpy as np, pandas as pd
import real_lab as R, real_index as RI
from indexsignals import backtest as BT, optionmodel as OM
from indexsignals.strategies import load_all
from indexsignals.strategies.base import trail_level
F=pickle.load(open("/home/claude/work/rd/F_live.pkl","rb"))
for sym in ("NIFTY","SENSEX"): RI.D_ALL[sym]=R.load(sym)
def make(stop, ladder, step):
    def te(r, _s, _st, _g):
        rr=r[1:]; best=-1e9
        for j,x in enumerate(rr):
            lv=-stop if best<-1e8 else trail_level(best,stop,step,0,ladder)
            if x<=lv: return (float(min(x,lv) if lv<0 else lv), j+1, "stop" if lv<0 else "trail")
            best=max(best,x)
        return None
    return te
LOCKS={"now (+8→+3, every +8)":None,
       "lock 5 at +10, then +5 (your example)":(((10,5),),5),
       "lock 5 at +8, then +5":(((8,5),),5),
       "lock 3 at +6, then +5":(((6,3),),5),
       "lock 10 at +15, then +5":(((15,10),),5),
       "lock 10 at +20, then +10":(((20,10),),10),
       "lock 5 at +10, then +10":(((10,5),),10)}
STOPS=[None,15,20,25,30]
strats=[x for x in load_all() if not x.id.startswith(("SC","EX","IX"))]
res=[]; trades={}
for sv in STOPS:
  for ln,lk in LOCKS.items():
    if sv is None and lk is not None: continue
    for s in strats:
      for sym in s.indices:
        f=F[sym]; first=min(RI.D_ALL[sym])
        sd=max(21,next((i for i,x in enumerate(f.days) if str(pd.Timestamp(x).date())>=first),21))
        if hasattr(f,"memory"): f.memory={}
        st0,stp0,g0=s.exit_rule(sym)
        if sv is None: fn=OM.trail_exit; vname="app now (stop "+str(st0)+")"
        elif lk is None: fn=(lambda a,b,c,d,sv=sv,stp0=stp0,g0=g0: OM.trail_exit(a,sv,stp0,g0)); vname=f"stop {sv} | {ln}"
        else: fn=make(sv,lk[0],lk[1]); vname=f"stop {sv} | {ln}"
        class V(RI.RealOM): pass
        V.trail_exit=staticmethod(fn); BT.OM=V
        t=BT.run(copy.deepcopy(s),f,start_day=sd)
        if not len(t): continue
        yr=t.groupby(t.date.str[:4]).rs.sum()
        res.append(dict(var=vname,stop=sv or st0,lock=ln if sv else "app now",id=s.id,sym=sym,tier=s.tier(sym),n=len(t),win=(t.rs>0).mean()*100,avg=t.rs.mean(),total=t.rs.sum(),yrs=f"{(yr>0).sum()}/{len(yr)}"))
    print(sv,ln,flush=True)
    pd.DataFrame(res).to_csv("index_grid.csv",index=False)
