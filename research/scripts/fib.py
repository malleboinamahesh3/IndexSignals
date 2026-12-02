exec(open('exits.py').read().split("L=T[T.live]")[0])
L=T[T.live].reset_index(drop=True)
md={}
def mdata(n,d):
    if (n,d) not in md: md[(n,d)]=F[n].minute_data(d)
    return md[(n,d)]
rows=[]
for x in L.itertuples():
    o,h,l,c,mins=mdata(x.index,x.d); k=int(x.entry_k); s=x.direction
    if s<0: h,l=-l,-h   # mirror for puts
    A=int(np.argmin(l[:k+1])); B=A+int(np.argmax(h[A:k+1])); C=B+int(np.argmin(l[B:k+1]))
    leg=h[B]-l[A]; base=l[C]
    tg={'1.0':base+1.0*leg,'1.272':base+1.272*leg,'1.618':base+1.618*leg, 'retr1.272':l[A]+1.272*leg}
    r=x.path; hh=h[k:k+len(r)]
    st,sp,g=x.exits
    ret0,j0=gen_exit(r,st,step_fn(sp,g))
    res={'ret0':ret0,'leg_pts':leg*abs(1)}
    for nm,T_ in tg.items():
        hit=np.flatnonzero(hh[1:]>=T_)
        jt=hit[0]+1 if len(hit) else None
        res['hit_'+nm]= jt is not None and jt<=j0
        # (a) exit at target if reached before the normal exit
        res['tgt_'+nm]= r[jt] if (jt is not None and jt<=j0) else ret0
        # (b) at target, tighten to keep 85% of peak
        if jt is not None and jt<=j0:
            fn0=step_fn(sp,g)
            fn=lambda cm,jt=jt: 0
            # simulate: before jt normal; after jt stop=max(normal, 0.85*peak)
            rr=r[1:]; cm=-1e9; lvl=-st; out=None
            for j,v in enumerate(rr):
                if v<=lvl: out=(min(v,lvl) if lvl<0 else lvl); break
                cm=max(cm,v); lvl=max(lvl, fn0(cm), (cm*0.85 if j+1>=jt else -1e9))
            res['tight_'+nm]= r[-1] if out is None else out
        else: res['tight_'+nm]=ret0
    rows.append(res)
R=pd.DataFrame(rows)
LOT=np.array([OM.LOT[s] for s in L['index']]); P=L.premium.values
def rs(col): return R[col]/100*P*LOT-60
print('current: win %.1f avg %.0f' % ((rs('ret0')>0).mean()*100, rs('ret0').mean()))
for nm in ['1.0','1.272','1.618','retr1.272']:
    print(f"fib {nm:9s} target reached before normal exit {R['hit_'+nm].mean()*100:4.0f}% | exit at target: win {(rs('tgt_'+nm)>0).mean()*100:.1f} avg {rs('tgt_'+nm).mean():4.0f} | tighten at target: win {(rs('tight_'+nm)>0).mean()*100:.1f} avg {rs('tight_'+nm).mean():4.0f}")
