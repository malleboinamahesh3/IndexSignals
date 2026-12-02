exec(open('stock_more.py').read().split("A=dict(")[0])
import math
def ppath(i,t,call,j,end=345):
    """premium in % of spot units; j = strikes out of the money (-1 = 1 ITM, 0 = ATM, 1.. OTM)."""
    spot=100+D.C[i,t:end+1].astype(float); st=D.step_pct[i]; st=1.0 if not np.isfinite(st) else min(max(st,0.25),5)
    s0=spot[0]; atm=round(s0/st)*st
    k=atm+j*st if call else atm-j*st
    atr=D.atr[i] if np.isfinite(D.atr[i]) else 2.5; vol=max(0.22,atr/100*math.sqrt(250)*s.VOL_FACTOR)
    tt=(s.DTE-np.arange(len(spot))/375)/250
    return s.bs(spot,k,tt,vol,call)
def rupees(i,t,p): return p/100*D.prev_close[i]*(1+D.C[i,t]/100)   # % of spot -> rupees per share
def user_band(lot):
    if lot<=100: return (30,100)
    if 500<=lot<=1000: return (10,60)
    if 1000<lot<=1500: return (5,25)
    return None
def evaluate(pk, chooser, ex=(60,22,10,6)):
    out=[]
    for tr in pk.itertuples():
        i,t,c=tr.row,tr.t,tr.call; lot=D.lot[i]
        if not np.isfinite(lot): continue
        j=chooser(i,t,c,lot)
        if j is None: continue
        p=ppath(i,t,c,j)
        if not np.all(np.isfinite(p)) or p[0]<=0: continue
        prs=rupees(i,t,p[0])
        if prs<0.5: continue
        e=p[0]*1.005; r=(p*0.995-e)/e*100; ret=path_exit(r,*ex,True); cost=prs*lot
        out.append((tr.date,tr.sym,ret,ret/100*cost-60,cost,j,prs))
    return pd.DataFrame(out,columns=['date','sym','ret','rs','cost','j','prem'])
def fixed(j): return lambda i,t,c,lot: j
def band_rule(i,t,c,lot):
    b=user_band(lot)
    if b is None: return None
    for j in range(-2,15):
        pr=rupees(i,t,ppath(i,t,c,j,end=t)[0])
        if b[0]<=pr<=b[1]: return j
    return None
def cost_rule(maxc,minc=0):
    def f(i,t,c,lot):
        for j in range(-1,15):
            cst=rupees(i,t,ppath(i,t,c,j,end=t)[0])*lot
            if cst<=maxc: return j if cst>=minc else None
        return None
    return f
def rep(lab,r):
    if len(r)==0: print(lab,'none'); return
    i,o=r[r.date<SPLIT],r[r.date>=SPLIT]; yr=r.groupby(r.date.str[:4]).rs.sum()
    print(f"{lab:44s} n {len(r):4d} win {(r.rs>0).mean()*100:5.1f} (in {(i.rs>0).mean()*100:4.1f}/out {(o.rs>0).mean()*100:4.1f}) avg ₹{r.rs.mean():6.0f} ret/cost {r.rs.sum()/r.cost.sum()*100:5.1f}% median cost ₹{r.cost.median():6.0f} strikes OTM {r.j.median():.0f} yrs+ {(yr>0).sum()}/{len(yr)}")
A=dict(first=45,last=90,chg=2.5,rv=4.0,breadth=75,dist=0.5,nifty=0.3); B=dict(first=60,last=105,chg=3.0,rv=3.5,breadth=60,dist=0.5)
pk=pd.concat([s.pick(s.signals(D,A),4), s.pick(s.signals(D,B),4)])
for lab,ch in [('1 ITM (current)',fixed(-1)),('ATM',fixed(0)),('1 OTM',fixed(1)),('2 OTM',fixed(2)),('3 OTM',fixed(3)),
               ('your bands (lots it covers)',band_rule),('cheapest near ATM with lot cost ≤ ₹20k',cost_rule(20000)),
               ('lot cost ≤ ₹10k',cost_rule(10000)),('lot cost ≤ ₹6k',cost_rule(6000))]:
    rep(lab, evaluate(pk,ch))
# your bands: which stocks are covered
lots=pd.Series(D.lot[pk.row.values]); print('alerts whose lot size your bands cover:', round(lots.apply(lambda x: user_band(x) is not None if np.isfinite(x) else False).mean()*100),'%')
