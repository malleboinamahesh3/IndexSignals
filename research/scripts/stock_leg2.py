exec(open('stock_more.py').read().split("A=dict(")[0])
# Own idea: SECOND LEG. Stock was a strong mover by 11:00 (selection uses data up to 11:00 only), pulled back,
# then breaks to a new day high (low) between 11:15 and 13:30 with breadth/NIFTY on its side.
T11=105
def leg2(chg=2.0, rv=2.5, pull=0.6, last=255, br=60, nifty=None, cap=2):
    rows=[]
    c11=D.C[:,T11]; rv11=np.nanmax(D.RV[:,:61],axis=1); b11=D.breadth[:,60]; nf11=D.nifty[:,60]
    for call in (True,False):
        sgn=1 if call else -1
        ok=(~D.is_index)&(sgn*c11>=chg)&(rv11>=rv)&((b11>=br) if call else (b11<=100-br))
        if nifty is not None: ok&=(sgn*nf11>=nifty)
        for i in np.flatnonzero(ok):
            ext=(D.cumH[i,T11] if call else D.cumL[i,T11]); deep=ext; pulled=False
            for t in range(T11+1,last+1):
                x=D.C[i,t]
                if not np.isfinite(x): continue
                if call:
                    deep=min(deep,D.L[i,t]); 
                    if (ext-deep)/(100+ext)*100>=pull: pulled=True
                    if pulled and D.H[i,t]>ext and x>ext: rows.append((i,t,call)); break
                    ext=max(ext,D.H[i,t]) if not pulled else ext
                else:
                    deep=max(deep,D.H[i,t])
                    if (deep-ext)/(100+ext)*100>=pull: pulled=True
                    if pulled and D.L[i,t]<ext and x<ext: rows.append((i,t,call)); break
                    ext=min(ext,D.L[i,t]) if not pulled else ext
    sg=pd.DataFrame(rows,columns=['row','t','call']); sg['date']=D.date[sg.row]; sg['sym']=D.sym[sg.row]; sg['rv']=0
    sg=sg.sort_values(['date','t']).groupby('date').head(cap)
    return sg
for kw in [dict(),dict(pull=1.0),dict(chg=2.5,rv=3.0),dict(br=70),dict(nifty=0.3),dict(chg=2.5,rv=3.0,br=70,nifty=0.3),dict(pull=1.0,br=70,nifty=0.3)]:
    sg=leg2(**kw); summ(f'2nd leg {kw}', run2(sg,(60,22,10,6)))
