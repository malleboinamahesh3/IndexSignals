"""Does option OI / volume (CE vs PE) predict the next 15-30 min index move? Dhan 1-min data, 03..11-Dec, strikes fixed per
day (open +/- band) so the sums don't jump when ATM rolls."""
import numpy as np, pandas as pd
from common import B
DAYS = ['2026-12-03','2026-12-04','2026-12-07','2026-12-08','2026-12-09','2026-12-10','2026-12-11']
BAND = {"NIFTY": 300, "SENSEX": 1000}
rows = []
for sym in ('NIFTY', 'SENSEX'):
    for d in DAYS:
        x = pd.read_csv(f"/home/claude/work/dh/{sym}/2026/{d}.csv.gz"); x['tm'] = pd.to_datetime(x.time)
        op = x.spot.iloc[0]; x = x[(x.strike - op).abs() <= BAND[sym]]
        x = x.drop_duplicates(['tm', 'side', 'strike'])
        p = x.pivot_table(index='tm', columns='side', values=['oi', 'volume'], aggfunc='sum').dropna()
        p.columns = [f"{a}_{b}" for a, b in p.columns]
        m = B[sym].loc[d]; p = p.join(m.c.rename('spot'), how='inner')
        p['pcr'] = p.oi_PUT / p.oi_CALL
        p['d_net_oi15'] = (p.oi_PUT - p.oi_CALL).diff(15) / (p.oi_PUT + p.oi_CALL)      # puts written faster than calls -> bullish?
        p['d_pcr15'] = p.pcr.diff(15)
        v5c, v5p = p.volume_CALL.rolling(5).sum(), p.volume_PUT.rolling(5).sum(); p['vol_skew5'] = (v5c - v5p) / (v5c + v5p)
        p['past15'] = p.spot.pct_change(15) * 100
        for h in (15, 30): p[f'fwd{h}'] = (p.spot.shift(-h) / p.spot - 1) * 100
        p['sym'], p['day'] = sym, d
        rows.append(p[(p.index.strftime('%H:%M') >= '09:45') & (p.index.strftime('%H:%M') <= '14:45')])
A = pd.concat(rows).dropna()
print("minutes:", len(A))
for f in ('d_net_oi15', 'd_pcr15', 'vol_skew5', 'past15'):
    print(f"{f:12s} corr with next 15m: {A[f].corr(A.fwd15):+.3f}   next 30m: {A[f].corr(A.fwd30):+.3f}   | with PAST 15m move: {A[f].corr(A.past15):+.3f}")
# strong readings only: does the sign call the next 30 min?
for f in ('d_net_oi15', 'd_pcr15', 'vol_skew5'):
    q = A[f].abs().quantile(.9); s = A[A[f].abs() >= q]
    hit = (np.sign(s[f]) == np.sign(s.fwd30)).mean() * 100
    print(f"{f:12s} top-10% readings: {len(s)} min, direction right next 30m {hit:.0f}%, avg fwd30 in its direction {(np.sign(s[f]) * s.fwd30).mean():+.3f}%")
# by day: is the relation stable?
print(A.groupby(['sym', 'day']).apply(lambda g: round(g.d_net_oi15.corr(g.fwd30), 2)).unstack(0))
