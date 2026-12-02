import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
T=pd.concat([pd.read_pickle(f'{SP}/paths_{i}.pkl') for i in (0,1)]).reset_index(drop=True)
LIVE={('A1','NIFTY'),('A1','SENSEX'),('A2','SENSEX'),('A3','NIFTY'),('A4','SENSEX'),('A5','NIFTY'),('A5','SENSEX')}|{(s,i) for s in ['N2R','N3','N5','N7','N8','N9'] for i in ['NIFTY','SENSEX']}
T['live']=[(a,b) in LIVE for a,b in zip(T.strategy,T['index'])]
F=pickle.load(open(f'{SP}/F_live.pkl','rb'))

def gen_exit(r, stop, lvl_fn, tp=None):
    rr=r[1:]; cm=-1e9
    lvl=-stop
    for j,x in enumerate(rr):
        if tp is not None and x>=tp: return tp, j+1
        if x<=lvl: return (min(x,lvl) if lvl<0 else lvl), j+1
        cm=max(cm,x); lvl=max(lvl, lvl_fn(cm))
    return r[-1], len(r)-1
def step_fn(step,gap): return lambda cm: (np.floor(cm/step)*step-gap) if cm>=step else -1e9
def cont_fn(step,gap): return lambda cm: (cm-gap) if cm>=step else -1e9
def frac_fn(step,gap,f,th): return lambda cm: max(step_fn(step,gap)(cm), cm*f if cm>=th else -1e9)
V={
 'current step trail': lambda st,sp,g: (step_fn(sp,g),None),
 'continuous (peak-gap)': lambda st,sp,g: (cont_fn(sp,g),None),
 'keep 70% of peak after +15%': lambda st,sp,g: (frac_fn(sp,g,0.70,15),None),
 'keep 75% of peak after +20%': lambda st,sp,g: (frac_fn(sp,g,0.75,20),None),
 'keep 80% of peak after +20%': lambda st,sp,g: (frac_fn(sp,g,0.80,20),None),
 'take profit +25%': lambda st,sp,g: (step_fn(sp,g),25),
 'take profit +40%': lambda st,sp,g: (step_fn(sp,g),40),
}
def evaluate(T, name):
    res=[]
    for r,(st,sp,g),p,sym in zip(T.path,T.exits,T.premium,T['index']):
        fn,tp=V[name](st,sp,g); ret,j=gen_exit(r,st,fn,tp)
        res.append((ret, ret/100*p*OM.LOT[sym]-60, r[1:].max() if len(r)>1 else 0))
    a=np.array(res); return a
L=T[T.live].reset_index(drop=True)
nd=len(F['NIFTY'].days); split=int(nd*0.6)
print('live trades', len(L))
for name in V:
    a=evaluate(L,name)
    w=a[:,1]>0; late=L.d>=split
    give=(a[:,2]-a[:,0])[w].mean()
    print(f"{name:32s} win {w.mean()*100:5.1f}%  avg Rs {a[:,1].mean():6.0f}  total Rs {a[:,1].sum():9.0f}  last40% win {w[late].mean()*100:5.1f} avg {a[late,1].mean():5.0f}  winners give back {give:4.1f} pts")
a=evaluate(L,'current step trail')
pk=a[:,2]; print('peak >= 25%:', (pk>=25).mean().round(3), ' peak>=40%', (pk>=40).mean().round(3))
L['ret0']=a[:,0]; L['peak']=pk; L.to_pickle(f'{SP}/live_paths.pkl')
