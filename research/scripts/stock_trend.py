exec(open('stock_more.py').read().split("A=dict(")[0])
import pickle, sys; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
F=pickle.load(open(f'{SP}/F_live.pkl','rb')); fN=F['NIFTY']
dr={str(pd.Timestamp(x).date()):fN.drng[i] for i,x in enumerate(fN.days)}
nrow={D.date[i]:i for i in np.flatnonzero(D.is_index) if D.sym[i]=='NIFTY 50'}
def trend_leader(thr=0.75, first=105, last=225, minchg=2.0, minrv=2.0, cap=1, rel=1.0):
    rows=[]
    byd=pd.Series(np.arange(len(D.date))).groupby(D.date)
    for d,idx in byd:
        if d not in nrow or not np.isfinite(dr.get(d,np.nan)): continue
        ni=nrow[d]; pc=D.prev_close[ni]; g=D.gap[ni]
        mv=(D.C[ni]-g)/100*pc/dr[d]          # NIFTY move from open in avg-range units
        idx=np.array([i for i in idx.values if not D.is_index[i]])
        if len(idx)==0: continue
        for t in range(first,last+1):
            m=mv[t]
            if not np.isfinite(m) or abs(m)<thr: continue
            sgn=np.sign(m); call=sgn>0
            c=D.C[idx,t]; rvv=np.nanmax(D.RV[idx,:61],axis=1)
            dist=(D.cumH[idx,t]-c)/(100+D.cumH[idx,t])*100 if call else (c-D.cumL[idx,t])/(100+D.cumL[idx,t])*100
            ok=(sgn*c>=minchg)&(rvv>=minrv)&(dist<=0.5)&(sgn*(c-D.C[ni,t])>=rel)
            if ok.any():
                k=idx[ok][np.argmax(sgn*c[ok])]; rows.append((k,t,call,d)); break
    sg=pd.DataFrame(rows,columns=['row','t','call','date']); sg['sym']=D.sym[sg.row]
    return sg.groupby('date').head(cap)
for kw in [dict(),dict(thr=1.0),dict(minchg=3.0),dict(rel=2.0),dict(first=75),dict(thr=1.0,rel=2.0),dict(minrv=3.0)]:
    summ(f'trend-day leader {kw}', run2(trend_leader(**kw),(60,22,10,6)))
