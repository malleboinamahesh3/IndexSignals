exec(open('full_r1.py').read().split("A=r1(")[0])
for lab,args in [('R1A 10:00-10:45 (current window)',(2.5,4.0,75,0.3,45,90)),('R1A 09:30-10:45 (extended)',(2.5,4.0,75,0.3,15,90)),
                 ('R1A 09:30-10:45 ex 10/4',None),('R1B + NIFTY 0.3',(3.0,3.5,60,0.3,60,105)),('R1B 09:45-11:00',(3.0,3.5,60,None,30,105))]:
    if args is None: summ(lab, run(r1(2.5,4.0,75,0.3,15,90),(60,22,10,4))); continue
    summ(lab, run(r1(*args)))
# combined final set: R1A extended, then R1B only on days without an R1A alert
A=r1(2.5,4.0,75,0.3,15,90); rA=run(A)
B=r1(3.0,3.5,60,None,60,105); B=B[~B.d.isin(set(rA.d))]; rB=run(B)
summ('FINAL R1A (09:30-10:45)',rA); summ('FINAL R1B (days without R1A)',rB); allr=pd.concat([rA,rB]); summ('FINAL stock set combined',allr)
print('days with ≥1 stock alert: %.0f%%'%(allr.d.nunique()/ND*100))
rA.to_csv(f'{SP}/final_r1a.csv',index=False); rB.to_csv(f'{SP}/final_r1b.csv',index=False)
