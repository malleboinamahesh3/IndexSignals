import os, sys, pickle, time
S="/home/claude/indexsignals/research/scripts"; sys.path.insert(0,S); sys.path.insert(0,"/home/claude/indexsignals/app")
os.environ.setdefault("DHAN_DATA","/mnt/user-data/uploads/Documents/IndexSignals/dhan_data/combined")
import numpy as np, pandas as pd
import real_lab as R, finest_exits as FE
F=pickle.load(open("/home/claude/work/rd/F_live.pkl","rb"))
LOCKS={"lock 3 at +5, then +5":(((5,3),),5),
       "lock 5 at +10, then +5 (your example)":(((10,5),),5),
       "lock 5 at +8, then +5":(((8,5),),5),
       "lock 2 at +4, then +3":(((4,2),),3),
       "lock 10 at +15, then +5":(((15,10),),5),
       "fixed target +5":"T5","fixed target +10":"T10"}
STOPS=[10,15,20,25]
sids=["SC1","SC2","SC3","SC3T","SC3V","SC4","SC4T","SC5","SC6","SC7","SC7M","SC8"]
res=[]
for sym in ("NIFTY","SENSEX"):
    D=R.load(sym)
    for sid in sids:
        st,sg=FE.signals(sid,sym,F,D)
        vs={"app now":None}
        for sv in STOPS:
            for ln,lk in LOCKS.items():
                vs[f"stop {sv} | {ln}"]=(sv,None,lk[0]) if not isinstance(lk,str) else (sv,float(lk[1:]),None)
        for vn,v in vs.items():
            if v is not None and v[2] is not None:
                ln=vn.split("| ")[1]; step=LOCKS[ln][1]
                t=sim(st,sym,sg,D,v,step) if False else None
            t=FE.sim(st,sym,sg,D,v) if (v is None or v[2] is None) else None
            if t is None:
                # FE.sim forces step 5 with a ladder; handle custom step
                stop,target,ladder=v; step=LOCKS[vn.split("| ")[1]][1]
                rows=[]; busy=(None,-1)
                for day,k,s in sg:
                    if busy[0]==day and k<=busy[1]: continue
                    m0=k+1; fl=R.follow(D[day],"CALL" if s>0 else "PUT",m0)
                    if fl is None: continue
                    K,o,h,l,c=fl
                    if not (np.isfinite(o[m0]) or np.isfinite(c[m0])): continue
                    pct,j,why=R.trade(o,h,l,c,m0,stop,target,ladder,step)
                    e=o[m0] if np.isfinite(o[m0]) else c[m0]
                    rows.append(dict(day=day,pct=pct,why=why,mins=j-m0,rs=pct/100*e*(1+R.COST)*R.LOT[sym]-R.CHARGES)); busy=(day,j)
                t=pd.DataFrame(rows)
            if not len(t): continue
            yr=t.groupby(t.day.str[:4]).rs.mean()
            res.append(dict(var=vn,id=sid,sym=sym,n=len(t),win=(t.rs>0).mean()*100,avg=t.rs.mean(),total=t.rs.sum(),yrs=f"{(yr>0).sum()}/{len(yr)}",hold=t.mins.median()))
        print(sym,sid,flush=True)
        pd.DataFrame(res).to_csv("scalp_grid.csv",index=False)
