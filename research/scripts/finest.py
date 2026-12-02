import sys, pickle; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import backtest as BT, indicators as I
from indexsignals.strategies.base import Strategy, Signal
SP=__import__('os').environ.get('RESEARCH_DATA', 'research_data')
F=pickle.load(open(f'{SP}/F_live.pkl','rb'))
nd=len(F['NIFTY'].days); split=int(nd*0.6)
def arrays(f, kind, tf):
    key=(kind,tf)
    if key in f.__dict__.setdefault('_fin',{}): return f._fin[key]
    c=f.ohlc(tf)[3]
    if kind=='SMA':
        a,b=I.sma(c,9),I.sma(c,21); L,S=I.cross_up(a,b),I.cross_dn(a,b)
    elif kind=='EMA_RSI':
        a,b=I.ema(c,9),I.ema(c,21); r=I.rsi(c,14); L=I.cross_up(a,b)&(r<70); S=I.cross_dn(a,b)&(r>30)
    elif kind in ('MACD','MACD_ST'):
        m,sg,_=I.macd(c); L,S=I.cross_up(m,sg),I.cross_dn(m,sg)
        if kind=='MACD_ST':
            o,h,l,cc=f.ohlc(tf); up,_=I.supertrend(h,l,cc,10,3.0); L=L&up; S=S&~up
    if tf==15:   # value on the last completed 15-min bar, acted on only when that bar is new
        mp=f.map15; ok=np.r_[False, mp[1:]!=mp[:-1]] & (mp>=0)
        L=np.where(ok, L[np.clip(mp,0,None)], False); S=np.where(ok, S[np.clip(mp,0,None)], False)
    f._fin[key]=(np.asarray(L,bool),np.asarray(S,bool)); return f._fin[key]
def make(kind, tf, exits):
    class X(Strategy):
        id=f"{kind}-{tf}m"; name=id; uses_minutes=False
        def entries(self, f, i):
            if not (5<=f.kclose[i]<=345): return []
            L,S=arrays(f,kind,tf); return [Signal(1,'L')] if L[i] else ([Signal(-1,'S')] if S[i] else [])
        def exit_now(self, f, i, pos):
            L,S=arrays(f,kind,tf); return S[i] if pos.direction>0 else L[i]
    x=X(); x.exits={'NIFTY':exits,'SENSEX':exits}; return x
rows=[]
for kind in ['SMA','EMA_RSI','MACD','MACD_ST']:
  for tf in (5,15):
    for lab,ex in [('their style: opposite signal, 30% SL',(30,0,0)),('our exits: 20% SL + trail 8/5',(20,8,5))]:
      s=make(kind,tf,ex); T=pd.concat([BT.run(s,F[n]) for n in ('NIFTY','SENSEX')])
      late=T[T.d>=split]; yr=T.groupby(T.date.str[:4]).rs.sum()
      rows.append(dict(strategy=kind,tf=tf,exits=lab,trades=len(T),per_day=round(len(T)/nd,2),win=round((T.rs>0).mean()*100,1),avg=round(T.rs.mean()),
                       last40_win=round((late.rs>0).mean()*100,1),last40_avg=round(late.rs.mean()),total=round(T.rs.sum()),years=f"{(yr>0).sum()}/{len(yr)}"))
      print(rows[-1],flush=True)
pd.DataFrame(rows).to_csv(f'{SP}/finest_bt.csv',index=False)
