import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb')); L=pd.read_pickle(f'{SP}/live_paths.pkl')
fN=F['NIFTY']; dmap={pd.Timestamp(x):i for i,x in enumerate(fN.days)}
def trail_idx(r,stop,step,gap):
    lvl=-stop; best=-1e9
    for j,x in enumerate(r[1:],1):
        if x<=lvl: return j, x
        best=max(best,x); n=(np.floor(best/step)*step-gap) if best>=step else -stop; lvl=max(lvl,n)
    return len(r)-1, r[-1]
rows=[]
for x in L.itertuples():
    d=dmap.get(pd.Timestamp(x.date))
    if d is None: continue
    o,h,l,c,mins=fN.minute_data(d); k=int(x.entry_k); kx=int(x.exit_k)
    if len(c)<=kx: continue
    st,sp,g=x.exits; jm,_=trail_idx(x.path,st,sp,g)          # main (ITM) exit index on its own path
    main_trail = jm < len(x.path)-1                           # main left by premium stop/trail before the set-up ended
    day=pd.Timestamp(fN.days[d]); call=x.direction>0; vx=fN.vix_at(d,k,fN.vix0[d] if np.isfinite(fN.vix0[d]) else 15)
    seg=c[k:kx+1]; atm=round(seg[0]/50)*50; nw=x.strategy!='A3'
    for lo,hi in [(100,150),(50,100)]:
        K=None
        for j in range(-4,40):      # nearest to ATM inside the band, ITM side allowed
            KK=atm+j*50 if call else atm-j*50
            p0=OM.premium_path('NIFTY',day,k,seg[:1],vx,call,'ATM',nw,0.5,1.05,strike=KK)[0][0]
            if lo<=p0<=hi and (K is None or abs(KK-seg[0])<abs(K-seg[0])): K=KK
        if K is None: continue
        p,_=OM.premium_path('NIFTY',day,k,seg,vx,call,'ATM',nw,0.5,1.05,strike=K)
        e=p[0]*1.003; r=(p*0.997-e)/e*100
        jb,rb=trail_idx(r,30,10,6)
        res={'band':f'{lo}-{hi}','p0':p[0],'win_main': x.ret0>0 if hasattr(x,'ret0') else None}
        res['independent']=rb
        # V1: budget closes when main closes (whichever first)
        res['close_with_main']= rb if jb<=jm else r[min(jm,len(r)-1)]
        # V2: when main exits by its trail/stop, budget stop tightens to -10% (or keeps its level if higher)
        if jb<=jm or not main_trail: res['tighten_-10']=rb
        else:
            lvl=-30; best=-1e9; out=None
            for j,v in enumerate(r[1:],1):
                if j>=jm: lvl=max(lvl,-10)
                if v<=lvl: out=v; break
                best=max(best,v); n=(np.floor(best/10)*10-6) if best>=10 else -30; lvl=max(lvl,n)
            res['tighten_-10']= r[-1] if out is None else out
        rows.append(res)
R=pd.DataFrame(rows)
for b,g in R.groupby('band'):
    for v in ['independent','close_with_main','tighten_-10']:
        rs=g[v]/100*g.p0*65-60
        print(f"{b} {v:16s} n {len(g)} win {(rs>0).mean()*100:5.1f}% avg ₹{rs.mean():5.0f} ret/cost {rs.sum()/(g.p0*65).sum()*100:4.1f}%")
