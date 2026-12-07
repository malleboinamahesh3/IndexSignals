"""Daily + 5-min matrices for swing / BTST stock-option research (218 F&O stocks, 5 years of 1-min bars)."""
import numpy as np, pandas as pd, os, sys
SRC = sys.argv[1] if len(sys.argv) > 1 else '/mnt/user-data/uploads/Documents/IndexSignals/stocks'
OUT = sys.argv[2] if len(sys.argv) > 2 else '/home/claude/work/swing'
uni = pd.read_csv(f'{SRC}/universe.csv'); syms = [s for s in uni.symbol if os.path.exists(f'{SRC}/{s}.npz')]
cnt = {}
for s in syms:
    for d in np.unique(np.load(f'{SRC}/{s}.npz')['t'] // 1440): cnt[d] = cnt.get(d, 0) + 1
days = np.array(sorted(k for k, v in cnt.items() if v >= 100)); nd = len(days); dpos = {d: i for i, d in enumerate(days)}
ns = len(syms); NB = 75                       # 5-min bars 09:15..15:29
C5 = np.full((ns, nd, NB), np.nan, np.float32); H5 = C5.copy(); L5 = C5.copy(); V5 = np.zeros((ns, nd, NB), np.float32)
O = np.full((ns, nd), np.nan, np.float32)
for si, s in enumerate(syms):
    z = np.load(f'{SRC}/{s}.npz'); t = z['t']; d = t // 1440; m = t % 1440 - 555
    ok = (m >= 0) & (m < 375) & np.isin(d, days)
    di = np.array([dpos[x] for x in d[ok]]); b = m[ok] // 5
    df = pd.DataFrame(dict(di=di, b=b, o=z['o'][ok], h=z['h'][ok], l=z['l'][ok], c=z['c'][ok], v=z['v'][ok], m=m[ok]))
    g = df.groupby(['di', 'b']).agg(h=('h', 'max'), l=('l', 'min'), c=('c', 'last'), v=('v', 'sum'))
    ii = g.index.get_level_values(0).values; bb = g.index.get_level_values(1).values
    H5[si, ii, bb] = g.h.values; L5[si, ii, bb] = g.l.values; C5[si, ii, bb] = g.c.values; V5[si, ii, bb] = g.v.values
    f = df[df.m == 0]; O[si, f.di.values] = f.o.values
    # forward fill closes inside day; fill missing h/l with close
    c = pd.DataFrame(C5[si].T).ffill().values.T; C5[si] = c
    H5[si] = np.where(np.isnan(H5[si]), c, H5[si]); L5[si] = np.where(np.isnan(L5[si]), c, L5[si])
    if si % 40 == 0: print(si, s, flush=True)
np.savez(f'{OUT}/bars5.npz', C5=C5, H5=H5, L5=L5, V5=V5, O=O, days=days, syms=np.array(syms),
         lot=uni.set_index('symbol').loc[syms, 'lot'].values, step=uni.set_index('symbol').loc[syms, 'step'].values)
print('done', ns, nd, pd.Timestamp(days[0] * 1440, unit='m').date(), pd.Timestamp(days[-1] * 1440, unit='m').date())
