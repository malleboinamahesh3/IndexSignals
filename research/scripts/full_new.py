exec(open('fullres.py').read())
PH=(ph/pc-1)*100; PL=(pl/pc-1)*100
def mk(call, sl, cond):
    pass
def collect(maskfn, t_from, t_to, score):
    out=[]
    for call in (True,False):
        m=maskfn(call, slice(t_from,t_to+1)) & valid[:,:,None]
        s,d,t=first_hit(m,0,t_to-t_from); t=t+t_from
        out.append(pd.DataFrame(dict(s=s,d=d,t=t,call=call,score=score(s,d,t))))
    return pd.concat(out)
rvs=lambda s,d,t: RV[s,d,t]
res={}
def go(lab,sig,cap=2,ex=(60,22,10,6)):
    res[lab]=summ(lab,run(sig,ex,cap))
# ---- S1 / S2 opening-range breakout on stocks in play
for orng in (5,15):
    hiR=np.nanmax(H[:,:,:orng],axis=2); loR=np.nanmin(L[:,:,:orng],axis=2); rvR=RV[:,:,orng-1]; dirR=C[:,:,orng-1]-GAP
    for rvmin in (2.0,3.0,5.0):
        for flt in ('none','breadth60','nifty0.2'):
            def f(call,sl,orng=orng,rvmin=rvmin,flt=flt):
                g=1 if call else -1
                m=(C[:,:,sl]>hiR[:,:,None]) if call else (C[:,:,sl]<loR[:,:,None])
                m&=(rvR>=rvmin)[:,:,None]&((g*dirR)>0)[:,:,None]
                if flt=='breadth60': m&=(BR[None,:,sl]>=60) if call else (BR[None,:,sl]<=40)
                if flt=='nifty0.2': m&=(g*NF[None,:,sl]>=0.2)
                return m
            go(f'ORB{orng} rv{rvmin} {flt}', collect(f,orng,60,lambda s,d,t,r=rvR: r[s,d]))
# ---- S3 gap and go
for gmin in (1.5,2.5):
    for rvmin in (2.0,3.0):
        hi15=np.nanmax(H[:,:,:15],axis=2); lo15=np.nanmin(L[:,:,:15],axis=2)
        def f(call,sl,gmin=gmin,rvmin=rvmin):
            g=1 if call else -1
            m=((g*GAP)>=gmin)[:,:,None]&((g*(C[:,:,14]-GAP))>0)[:,:,None]&(RV[:,:,14]>=rvmin)[:,:,None]
            m&=(C[:,:,sl]>hi15[:,:,None]) if call else (C[:,:,sl]<lo15[:,:,None])
            return m
        go(f'Gap&Go gap{gmin} rv{rvmin}', collect(f,15,75,rvs))
# ---- S5 early R1 (09:30-10:00)
for chg,rv,br in ((2.0,4.0,70),(2.5,4.0,75),(2.0,3.0,65)):
    def f(call,sl,chg=chg,rv=rv,br=br):
        g=1 if call else -1
        m=(g*C[:,:,sl]>=chg)&((C[:,:,sl]>PH[:,:,None]) if call else (C[:,:,sl]<PL[:,:,None]))
        ext=cumH[:,:,sl] if call else cumL[:,:,sl]; m&=(np.abs(ext-C[:,:,sl])/(100+ext)*100<=0.5)&(RV[:,:,sl]>=rv)
        m&=(BR[None,:,sl]>=br) if call else (BR[None,:,sl]<=100-br); m&=(g*NF[None,:,sl]>=0.3)
        return m
    go(f'Early R1 09:30-10:00 chg{chg} rv{rv} br{br}', collect(f,15,44,rvs))
# ---- S4 afternoon continuation 13:00-14:00
for chg,rv,br in ((3.0,2.0,60),(4.0,2.0,60),(3.0,3.0,70)):
    def f(call,sl,chg=chg,rv=rv,br=br):
        g=1 if call else -1
        m=(g*C[:,:,sl]>=chg); ext=cumH[:,:,sl] if call else cumL[:,:,sl]
        m&=(np.abs(ext-C[:,:,sl])/(100+ext)*100<=0.3)&(RV[:,:,sl]>=rv)
        m&=(BR[None,:,sl]>=br) if call else (BR[None,:,sl]<=100-br); m&=(g*NF[None,:,sl]>=0.3)
        return m
    go(f'Afternoon cont 13:00-14:00 chg{chg} rv{rv} br{br}', collect(f,225,285,rvs))
pd.DataFrame(res).T.to_csv(f'{SP}/full_new.csv')
