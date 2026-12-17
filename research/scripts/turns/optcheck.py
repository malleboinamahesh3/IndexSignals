import numpy as np, pandas as pd, turns as T, exits as X
from common import B, DAYS
STEPP = {"NIFTY": 50, "SENSEX": 100}; LOT = {"NIFTY": 65, "SENSEX": 20}
OD = {}
def od(sym, d):
    if (sym, d) not in OD:
        try: x = pd.read_csv(f"/home/claude/work/dh/{sym}/2026/{d}.csv.gz"); x['tm'] = pd.to_datetime(x.time); OD[sym, d] = x
        except FileNotFoundError: OD[sym, d] = None
    return OD[sym, d]
def opt_trade(sym, d, te, s, stop, lock, step):
    x = od(sym, d)
    if x is None: return None
    spot = B[sym].loc[te:].c.iloc[0]
    K = np.floor(spot / STEPP[sym]) * STEPP[sym] if s > 0 else np.ceil(spot / STEPP[sym]) * STEPP[sym]
    o = x[(x.side == ('CALL' if s > 0 else 'PUT')) & (x.strike == K)].groupby('tm').first().sort_index().loc[te:f'{d} 15:15']
    if len(o) < 2: return None
    e = o.close.iloc[0]; best = 0; lk = None
    for t, r in o.iloc[1:].iterrows():
        lo, hi = (r.low - e) / e * 100, (r.high - e) / e * 100
        if lk is None and lo <= -stop: px = e * (1 - stop / 100); break
        if lk is not None and lo <= lk: px = e * (1 + lk / 100); break
        best = max(best, hi)
        if best >= lock: lk = lock if best < lock + 2 * step else lock + step * np.floor((best - lock - step) / step)
    else: px = o.close.iloc[-1]
    return round((px * .997 - e * 1.003) * LOT[sym] - 60)
rows = []
for name in ('rsi_hook', 'ema_cross', 'sar_flip', 'ha_flip', 'macd_hist_turn', 'squeeze_break'):
    for lab, P in [('10/15/5 (now)', (10, 15, 5)), ('15/25/5', (15, 25, 5)), ('20/30/5', (20, 30, 5))]:
        f = T.SIGS[name]; out = []
        for sym in ('NIFTY', 'SENSEX'):
            for d in DAYS[:7]:
                k = T.K(sym, d); idx = np.where(k.index.strftime('%Y-%m-%d') == d)[0]; busy = None
                for i in idx:
                    if i < 30: continue
                    tc = k.index[i] + pd.Timedelta(minutes=5); hm = tc.strftime('%H:%M')
                    if hm < '09:30' or hm > '14:45' or (busy is not None and tc <= busy): continue
                    sg = f(k, i)
                    if not sg: continue
                    rs = opt_trade(sym, d, tc, sg, *P)
                    if rs is None: continue
                    T.STOP, T.LOCK, T.STEP = P[0] * .013, P[1] * .0127, .065
                    busy = T.sim_index(sym, d, tc, sg)[1]
                    out.append(dict(day=d, sym=sym, rs=rs))
        R = pd.DataFrame(out); g = R.groupby('day').rs.sum()
        rows.append(dict(signal=name, exits=lab, n=len(R), won=round((R.rs > 0).mean() * 100), avg=round(R.rs.mean()), total=round(R.rs.sum()),
                         good_days=f"{(g > 0).sum()}/{len(g)}", no_best=round(g.sum() - g.max()), nifty=round(R[R.sym == 'NIFTY'].rs.sum()), sensex=round(R[R.sym == 'SENSEX'].rs.sum())))
pd.set_option('display.width', 220); O = pd.DataFrame(rows); print(O.to_string(index=False)); O.to_csv('turn_options_0311.csv', index=False)
# noise: how big is a normal 5-min candle vs the 10% stop?
for sym in ('NIFTY', 'SENSEX'):
    rng = []
    for d in DAYS:
        k = T.K(sym, d).loc[d]; rng += list(((k.h - k.l) / k.c * 100).values)
    rng = np.array(rng); print(sym, '5-min candle range: median %.3f%%  75th %.3f%%  90th %.3f%%' % tuple(np.percentile(rng, [50, 75, 90])))
