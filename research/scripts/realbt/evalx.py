"""Score every strategy x index under an exit grid from the saved option price paths, with a time split:
TRAIN Dec-2021..Dec-2024 picks the exit; TEST 2025..Dec-2026 (never used for choosing) shows whether it holds."""
import glob, numpy as np, pandas as pd
LOT = {"NIFTY": 65, "SENSEX": 20}
GRID = [(st, lk, 5) for st in (10, 15, 20, 25, 30) for lk in (10, 15, 20, 30, 40, 60)]
def result(hi, lo, cl, stop, lock, step):
    """vectorised: lock in force at minute j comes from the best high of minutes 1..j-1 (same order as the live loop)."""
    e = cl[0] * 1.003
    h = (hi[1:] * .997 - e) / e * 100; l = (lo[1:] * .997 - e) / e * 100
    if len(h) == 0: return 0.0
    best = np.maximum.accumulate(np.r_[0.0, h[:-1]].clip(min=0))
    lk = np.where(best < lock, np.nan, np.where(best < lock + 2 * step, lock, lock + step * np.floor((best - lock - step) / step)))
    hit_stop = np.isnan(lk) & (l <= -stop); hit_lock = ~np.isnan(lk) & (l <= lk)
    j = np.flatnonzero(hit_stop | hit_lock)
    if len(j) == 0: return (cl[-1] * .997 - e) / e * 100
    j = j[0]; return -stop if hit_stop[j] else float(lk[j])
def score(paths, P):
    out = []
    for sid, sym, day, k, dirn, ks, hi, lo, cl in paths:
        r = result(hi, lo, cl, *P); out.append((day, r, r / 100 * cl[0] * 1.003 * LOT[sym] - 60))
    return pd.DataFrame(out, columns=['day', 'pct', 'rs'])
def stats(T):
    if T.empty: return dict(n=0)
    g = T.groupby(T.day.str[:7]).rs.sum()
    return dict(n=len(T), won=round((T.rs > 0).mean() * 100), avg=round(T.rs.mean()), total=round(T.rs.sum()), good_months=f"{(g > 0).sum()}/{len(g)}")
if __name__ == '__main__':
    rows = []
    for p in sorted(glob.glob('/home/claude/work/bt5/out2/*.paths.pkl')):
        paths = pd.read_pickle(p)
        if len(paths) < 20: continue
        sid, sym = paths[0][0], paths[0][1]
        tr = [x for x in paths if x[2] < '2025-01-01']; te = [x for x in paths if x[2] >= '2025-01-01']
        best = None
        for P in GRID:
            s = score(tr, P).rs.sum()
            if best is None or s > best[0]: best = (s, P)
        P = best[1]; cur = (15, 15, 5) if not sid.startswith(('SC', 'EX')) else (20, 30, 5)
        a, b = stats(score(tr, P)), stats(score(te, P)); c = stats(score(te, cur)); call = stats(score(paths, cur))
        rows.append(dict(strategy=sid, idx=sym, best_exit_train=f"{P[0]}/{P[1]}/{P[2]}", train_n=a['n'], train_avg=a.get('avg'), train_total=a.get('total'),
                         TEST_n=b['n'], TEST_won=b.get('won'), TEST_avg=b.get('avg'), TEST_total=b.get('total'), TEST_months=b.get('good_months'),
                         cur_exit=f"{cur[0]}/{cur[1]}/5", cur_5y_total=call.get('total'), cur_5y_avg=call.get('avg'), cur_TEST_total=c.get('total')))
    R = pd.DataFrame(rows).sort_values('TEST_total', ascending=False)
    pd.set_option('display.width', 260); print(R.to_string(index=False)); R.to_csv('/home/claude/work/bt5/eval_exits.csv', index=False)
