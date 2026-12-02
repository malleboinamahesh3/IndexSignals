exec(open('fullres.py').read())
def r1(chg,rv,br,nifty,t_from,t_to,dist=0.5):
    out=[]
    for call in (True,False):
        g=1 if call else -1
        sl=slice(t_from,t_to+1)
        Cs=C[:,:,sl]; ext=(cumH[:,:,sl] if call else cumL[:,:,sl])
        m=(g*Cs>=chg)&((Cs>ph[:,:,None]/pc[:,:,None]*100-100) if call else (Cs<pl[:,:,None]/pc[:,:,None]*100-100))
        m&=(np.abs(ext-Cs)/(100+ext)*100<=dist)&(RV[:,:,sl]>=rv)
        b=BR[None,:,sl]; m&=(b>=br) if call else (b<=100-br)
        if nifty is not None: m&=(g*NF[None,:,sl]>=nifty)
        m&=valid[:,:,None]
        s,d,t=first_hit(m,0,t_to-t_from); t=t+t_from
        out.append(pd.DataFrame(dict(s=s,d=d,t=t,call=call,score=RV[s,d,t])))
    return pd.concat(out)
A=r1(2.5,4.0,75,0.3,45,90); summ('R1A (+NIFTY 0.3) full data', run(A))
A0=r1(2.5,4.0,75,None,45,90); summ('R1A (no NIFTY filter) full data', run(A0))
B=r1(3.0,3.5,60,None,60,105); summ('R1B full data (all days)', run(B))
