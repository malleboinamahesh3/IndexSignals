import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb'))
L=pd.read_pickle(f'{SP}/live_paths.pkl')
LOT={'NIFTY':65,'SENSEX':25}
nd=len(F['NIFTY'].days); split=int(nd*0.6)
def trail(r,stop,step,gap):
    te=OM.trail_exit(r,stop,step,gap); return te[0] if te else r[-1]
recs=[]
for x in L.itertuples():
    f=F[x.index]; d=int(x.d); k=int(x.entry_k); kx=int(x.exit_k)
    o,h,l,c,mins=f.minute_data(d); day=pd.Timestamp(f.days[d]); call=x.direction>0
    vx=f.vix_at(d,k,f.vix0[d] if np.isfinite(f.vix0[d]) else 15)
    gp = x.strategy=='A3'
    seg=c[k:kx+1]; step=OM.STEP[x.index]; atm=round(seg[0]/step)*step
    out={'strategy':x.strategy,'index':x.index,'d':d,'date':x.date}
    for name,cap in [('ITM',None),('ATM',None),('<=100',100),('<=50',50),('<=25',25)]:
        if name=='ITM': K=atm-step if call else atm+step
        elif name=='ATM': K=atm
        else:
            K=atm
            for j in range(0,80):
                K=atm+j*step if call else atm-j*step
                p0=OM.premium_path(x.index,day,k,seg[:1],vx,call,'ATM',not gp,0.5,1.05,strike=K)[0][0]
                if p0<=cap: break
        p,_=OM.premium_path(x.index,day,k,seg,vx,call,'ATM',not gp,0.5,1.05,strike=K)
        if len(p)<2 or p[0]<=0.5: out[name+'_ok']=False; continue
        e=p[0]*1.003; r=(p*(1-0.003)-e)/e*100
        out[name+'_ok']=True; out[name+'_p0']=p[0]; out[name+'_otm']=abs(K-seg[0]); out[name+'_peak']=r[1:].max()
        for ex in [(20,8,5),(30,10,6),(40,20,12),(50,25,15)]:
            ret=trail(r,*ex); out[f'{name}_{ex}']=ret
    recs.append(out)
R=pd.DataFrame(recs); R.to_pickle(f'{SP}/otm.pkl')
for name in ['ITM','ATM','<=100','<=50','<=25']:
    ok=R[R[name+'_ok']==True]
    lot=ok['index'].map(LOT)
    print(f"\n{name}: avg premium ₹{ok[name+'_p0'].mean():.0f} (NIFTY ₹{ok[ok['index']=='NIFTY'][name+'_p0'].mean():.0f}, SENSEX ₹{ok[ok['index']=='SENSEX'][name+'_p0'].mean():.0f}), "
          f"avg distance from spot NIFTY {ok[ok['index']=='NIFTY'][name+'_otm'].mean():.0f} / SENSEX {ok[ok['index']=='SENSEX'][name+'_otm'].mean():.0f} pts, cost/lot NIFTY ₹{(ok[ok['index']=='NIFTY'][name+'_p0']*65).mean():.0f} SENSEX ₹{(ok[ok['index']=='SENSEX'][name+'_p0']*25).mean():.0f}; reached +100%: {(ok[name+'_peak']>=100).mean()*100:.0f}%")
    for ex in [(20,8,5),(30,10,6),(40,20,12),(50,25,15)]:
        ret=ok[f'{name}_{ex}']; rs=ret/100*ok[name+'_p0']*lot-60; late=ok.d>=split
        print(f"   exits {ex}: win {(rs>0).mean()*100:5.1f}%  avg return {ret.mean():6.1f}%  avg ₹/lot {rs.mean():6.0f}  return on cost {(rs.sum()/(ok[name+'_p0']*lot).sum())*100:6.1f}%  last40% win {(rs[late]>0).mean()*100:5.1f} avg ₹ {rs[late].mean():5.0f}")
