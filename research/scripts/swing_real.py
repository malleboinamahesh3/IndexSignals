"""Re-run the stock-option research trades on REAL Dhan option prices (Download-DhanStockOptions.bat).
Usage: python swing_real.py <IndexSignals folder>   (reads dhan_data/STOCKS and research/swing/model_trades.csv)
Fixed strike = Dhan's ATM strike at the entry minute; its price each minute is taken from whichever ATM+/-n series
had that strike (rolling data). Exits as the app: stop -22%, target +60%, trail +10 -> +4 every +10, out 15:00;
fills 0.5% worse each side + Rs60. Trades whose strike leaves the ATM+/-3 band are closed at the last known price."""
import sys, os, gzip, csv, pandas as pd, numpy as np
HOME = sys.argv[1] if len(sys.argv) > 1 else '.'
T = pd.read_csv(os.path.join(HOME, 'research', 'swing', 'model_trades.csv'))
LAD = [(s, s - 6) for s in range(10, 200, 10)]
def load(sym, date, side):
    p = os.path.join(HOME, 'dhan_data', 'STOCKS', sym, f'{date}_{side}.csv.gz')
    if not os.path.exists(p): return None
    df = pd.read_csv(p)
    if df.empty: return None
    df['time'] = pd.to_datetime(df.time); return df
def run(tr, df, stop=22, target=60, slip=0.5, exit_hm=(15, 0)):
    ent = pd.Timestamp(f"{tr.date} 09:15") + pd.Timedelta(minutes=int(tr.bar) * 5 + 4)
    atm = df[(df.strike_pos == 'ATM') & (df.time <= ent)]
    if atm.empty: return None
    K = float(atm.iloc[-1].strike)
    px = df[(df.strike == K) & (df.time > ent - pd.Timedelta(minutes=1))].sort_values('time').drop_duplicates('time')
    if px.empty: return None
    e = float(px.iloc[0].close) * (1 + slip / 100); stp = e * (1 - stop / 100); best = e; last = e; why = 'band'
    end = pd.Timestamp(f"{tr.date} {exit_hm[0]:02d}:{exit_hm[1]:02d}")
    for r in px.iloc[1:].itertuples():
        if r.time > end: why = 'time'; break
        if r.low * (1 - slip / 100) <= stp: return dict(exit=stp, entry=e, why='stop', K=K)
        if target and r.high >= e * (1 + target / 100): return dict(exit=e * (1 + target / 100), entry=e, why='target', K=K)
        best = max(best, r.high * (1 - slip / 100)); g = (best / e - 1) * 100
        for s_, k_ in LAD:
            if g >= s_: stp = max(stp, e * (1 + k_ / 100))
        last = r.close * (1 - slip / 100)
    return dict(exit=last, entry=e, why=why, K=K)
out = []
for tr in T.itertuples():
    side = 'CALL' if tr.call else 'PUT'; df = load(tr.sym, tr.date, side)
    if df is None: continue
    r = run(tr, df)
    if r: out.append(dict(strategy=tr.strategy, sym=tr.sym, date=tr.date, model_rs=tr.rs, lot=tr.lot, **r))
R = pd.DataFrame(out)
if R.empty: print('no real-price data found under', os.path.join(HOME, 'dhan_data', 'STOCKS')); sys.exit()
R['rs'] = (R.exit - R.entry) * R.lot - 60; R['cost'] = R.entry * R.lot
for k, g in R.groupby('strategy'):
    yr = g.groupby(g.date.str[:4]).rs
    print(f"{k:8s} real: {len(g)} trades, {(g.rs > 0).mean() * 100:.1f}% won, avg ₹{g.rs.mean():,.0f}/lot, return {g.rs.sum() / g.cost.sum() * 100:+.1f}% "
          f"| model on same trades: {(g.model_rs > 0).mean() * 100:.1f}% won, avg ₹{g.model_rs.mean():,.0f} | years+ {(yr.sum() > 0).sum()}/{yr.ngroups} | exits {g.why.value_counts().to_dict()}")
R.to_csv(os.path.join(HOME, 'research', 'swing', 'real_trades.csv'), index=False)
