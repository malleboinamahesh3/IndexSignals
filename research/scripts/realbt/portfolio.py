"""Portfolio rules on 5-year real-price trades of the robust index set (one combined book, both indices, time order)."""
import sys; sys.path.insert(0, '/home/claude/work/bt5')
import pandas as pd, numpy as np
LOT = {"NIFTY": 65, "SENSEX": 20}
def res_k(ks, hi, lo, cl, stop, lock, step):
    e = cl[0] * 1.003; h = (hi[1:] * .997 - e) / e * 100; l = (lo[1:] * .997 - e) / e * 100
    if len(h) == 0: return 0.0, int(ks[0])
    best = np.maximum.accumulate(np.r_[0.0, h[:-1]].clip(min=0))
    lk = np.where(best < lock, np.nan, np.where(best < lock + 2 * step, lock, lock + step * np.floor((best - lock - step) / step)))
    hs = np.isnan(lk) & (l <= -stop); hl = ~np.isnan(lk) & (l <= lk); j = np.flatnonzero(hs | hl)
    if len(j) == 0: return (cl[-1] * .997 - e) / e * 100, int(ks[-1])
    j = j[0]; return (-stop if hs[j] else float(lk[j])), int(ks[j + 1])
def trades(names, ex):
    rows = []
    for nm in names:
        for sid, sym, day, k, d, ks, hi, lo, cl in pd.read_pickle(f'/home/claude/work/bt5/out2/{nm}.paths.pkl'):
            pct, kx = res_k(ks, hi, lo, cl, *ex)
            rows.append((sid, sym, day, int(k), d, kx, pct / 100 * cl[0] * 1.003 * LOT[sym] - 60))
    return pd.DataFrame(rows, columns=['s', 'sym', 'day', 'k', 'd', 'kx', 'rs']).sort_values(['day', 'k']).reset_index(drop=True)
def apply(T, after14=True, stop_after_losses=None, max_per_day=None, skip_confirm=False, one_at_a_time=False):
    keep = []
    for day, g in T.groupby('day', sort=False):
        n = 0; open_ = []; done = []                             # done: (exit minute, rs) of trades taken today
        for r in g.itertuples():
            if after14 is False and r.k > 285: continue        # entry after 14:00 (k from 09:15)
            if max_per_day and n >= max_per_day: break
            losses = sum(1 for kx, rs in done if kx <= r.k and rs < 0)   # only losses already CLOSED by this minute
            if stop_after_losses and losses >= stop_after_losses: break
            open_ = [o for o in open_ if o[2] > r.k]
            if skip_confirm and any(o[0] == r.sym and o[1] == r.d for o in open_): continue
            if one_at_a_time and open_: continue
            keep.append(r.Index); n += 1; open_.append((r.sym, r.d, r.kx)); done.append((r.kx, r.rs))
    return T.loc[keep]
if __name__ == '__main__':
    names = ['N2R_NIFTY', 'A5_SENSEX', 'A2_SENSEX', 'N8_SENSEX', 'N8_NIFTY', 'N1_NIFTY', 'N3_NIFTY', 'N9_NIFTY', 'B1_NIFTY']
    rows = []
    for ex in [(15, 15, 5), (20, 15, 5)]:
        T = trades(names, ex)
        for lab, kw in [('all alerts', {}), ('no new after 14:00', dict(after14=False)), ('skip confirm (same idx+dir open)', dict(skip_confirm=True)),
                        ('stop day after 1st loss', dict(stop_after_losses=1)), ('stop day after 2 losses', dict(stop_after_losses=2)),
                        ('max 3 alerts/day', dict(max_per_day=3)), ('one trade at a time', dict(one_at_a_time=True)),
                        ('14:00 + skip confirm', dict(after14=False, skip_confirm=True)),
                        ('14:00 + skip confirm + stop after 2 losses', dict(after14=False, skip_confirm=True, stop_after_losses=2)),
                        ('14:00 + skip confirm + max 3/day', dict(after14=False, skip_confirm=True, max_per_day=3))]:
            X = apply(T, **kw); r = dict(exits=f"{ex[0]}/{ex[1]}/5", rule=lab)
            for part, Y in (('train', X[X.day < '2025']), ('TEST', X[X.day >= '2025'])):
                gm = Y.groupby(Y.day.str[:7]).rs.sum(); gd = Y.groupby('day').rs.sum()
                r.update({f'{part} alerts': len(Y), f'{part} ₹': round(Y.rs.sum()), f'{part} avg': round(Y.rs.mean()), f'{part} good months': f"{(gm > 0).sum()}/{len(gm)}",
                          f'{part} worst day': round(gd.min())})
            rows.append(r)
    pd.set_option('display.width', 300); R = pd.DataFrame(rows); print(R.to_string(index=False)); R.to_csv('/home/claude/work/bt5/portfolio_rules.csv', index=False)
