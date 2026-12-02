exec(open('stock_strikes_lib.py').read())
A=dict(first=45,last=90,chg=2.5,rv=4.0,breadth=75,dist=0.5,nifty=0.3); B=dict(first=60,last=105,chg=3.0,rv=3.5,breadth=60,dist=0.5)
pk=pd.concat([s.pick(s.signals(D,A),4), s.pick(s.signals(D,B),4)])
def peaks(j):
    pk_=[]
    for tr in pk.itertuples():
        p=ppath(tr.row,tr.t,tr.call,j)
        if not np.all(np.isfinite(p)) or p[0]<=0 or rupees(tr.row,tr.t,p[0])<0.5: continue
        r=(p*0.995-p[0]*1.005)/(p[0]*1.005)*100; pk_.append((r[1:].max(), r[-1]))
    a=np.array(pk_); return a
for j,lab in [(-1,'1 ITM'),(0,'ATM'),(2,'2 OTM'),(4,'4 OTM'),(6,'6 OTM')]:
    a=peaks(j)
    print(f"{lab:6s}: peak ≥+100% {(a[:,0]>=100).mean()*100:4.1f}%  ≥+300% {(a[:,0]>=300).mean()*100:4.1f}%  | held to 15:00: lost >50% {(a[:,1]<=-50).mean()*100:4.1f}%  ended in profit {(a[:,1]>0).mean()*100:4.1f}%")
print('--- exits for cheap strikes ---')
for j,lab in [(2,'2 OTM'),(4,'4 OTM')]:
    for ex in [(60,22,10,6),(999,30,20,10),(999,40,30,15),(999,50,50,25),(999,100,0,0)]:
        rep(f'{lab} exit {ex}', evaluate(pk,fixed(j),ex))
