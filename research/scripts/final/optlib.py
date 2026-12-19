import sqlite3, numpy as np, pandas as pd
DB = '/tmp/is18.db'; c = sqlite3.connect(DB)
B = {s: pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{s}' and ts>='2026-11-25' order by ts", c, parse_dates=['ts']).set_index('ts') for s in ('NIFTY', 'SENSEX')}
STEPP = {"NIFTY": 50, "SENSEX": 100}; LOT = {"NIFTY": 65, "SENSEX": 20}; OD = {}
def od(sym, d):
    if (sym, d) not in OD:
        try:
            x = pd.read_csv(f"/home/claude/work/dh/{sym}/2026/{d}.csv.gz"); x['tm'] = pd.to_datetime(x.time)
            OD[sym, d] = x[x.tm.dt.strftime('%Y-%m-%d') == d]
        except FileNotFoundError: OD[sym, d] = None
    return OD[sym, d]
def opt_trade(sym, d, te, s, stop, lock, step, itm=1):
    x = od(sym, d)
    if x is None or x.empty: return None
    spot = B[sym].loc[te:].c.iloc[0]
    K = np.floor(spot / STEPP[sym]) * STEPP[sym] if s > 0 else np.ceil(spot / STEPP[sym]) * STEPP[sym]
    o = x[(x.side == ('CALL' if s > 0 else 'PUT')) & (x.strike == K)].groupby('tm').first().sort_index().loc[te:f'{d} 15:15']
    if len(o) < 2: return None
    e = o.close.iloc[0]; best = 0; lk = None; px = o.close.iloc[-1]
    for t, r in o.iloc[1:].iterrows():
        lo, hi = (r.low - e) / e * 100, (r.high - e) / e * 100
        if lk is None and lo <= -stop: px = e * (1 - stop / 100); break
        if lk is not None and lo <= lk: px = e * (1 + lk / 100); break
        best = max(best, hi)
        if best >= lock: lk = lock if best < lock + 2 * step else lock + step * np.floor((best - lock - step) / step)
    return round((px * .997 - e * 1.003) * LOT[sym] - 60)
DAYS = ['2026-12-03','2026-12-04','2026-12-07','2026-12-08','2026-12-09','2026-12-10','2026-12-11','2026-12-14','2026-12-15','2026-12-16','2026-12-17','2026-12-18']
