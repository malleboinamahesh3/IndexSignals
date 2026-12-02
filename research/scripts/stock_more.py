exec(open('stock_rules.py').read().split("base=dict")[0])
def run2(pk, ex, strict=True, end=345):
    out=[]
    for tr in pk.itertuples():
        prem=s.premium_path(D,tr.row,tr.t,tr.call,end=end)
        if not np.all(np.isfinite(prem)) or prem[0]<=0: continue
        e=prem[0]*1.005; r=(prem*0.995-e)/e*100; ret=path_exit(r,*ex,strict)
        spot=D.prev_close[tr.row]*(1+D.C[tr.row,tr.t]/100); lot=D.lot[tr.row] if np.isfinite(D.lot[tr.row]) else 0
        cost=prem[0]/100*spot*lot; out.append((tr.date,tr.sym,ret,ret/100*cost-60,cost))
    return pd.DataFrame(out,columns=['date','sym','ret','rs','cost'])
A=dict(first=45,last=90,chg=2.5,rv=4.0,breadth=75,dist=0.5,nifty=0.3)
B=dict(first=60,last=105,chg=3.0,rv=3.5,breadth=60,dist=0.5)
pkA=s.pick(s.signals(D,A),4); pkB=s.pick(s.signals(D,B),4)
print('--- E1 exits (strict fills) ---')
for lab,pk in (('A',pkA),('B',pkB)):
    for ex in [(60,22,10,6),(999,22,10,6),(60,22,8,5),(60,22,12,6),(60,22,15,8),(60,18,10,6),(60,30,10,6),(60,22,10,4)]:
        summ(f'R1{lab} exit {ex}', run2(pk,ex))
    for end in (225,285):
        summ(f'R1{lab} exit (60,22,10,6) time exit {"13:00" if end==225 else "14:00"}', run2(pk,(60,22,10,6),end=end))
print('--- E3 open-at-low/high filter ---')
lo15=np.nanmin(D.L[:,:15],axis=1); hi15=np.nanmax(D.H[:,:15],axis=1)
ol=(lo15>=D.gap-0.15); oh=(hi15<=D.gap+0.15)
for lab,pk in (('A',pkA),('B',pkB)):
    m=np.where(pk.call, ol[pk.row], oh[pk.row]); summ(f'R1{lab} + open at low/high', run2(pk[m],(60,22,10,6))); summ(f'R1{lab} NOT open at low/high', run2(pk[~m],(60,22,10,6)))
print('--- E4 rank by move/ATR instead of volume ---')
for lab,rule in (('A',A),('B',B)):
    sg=s.signals(D,rule); sg['rv']=sg.chg.abs()/np.maximum(D.atr[sg.row],0.5)
    summ(f'R1{lab} ranked by move/ATR', run2(s.pick(sg,4),(60,22,10,6)))
