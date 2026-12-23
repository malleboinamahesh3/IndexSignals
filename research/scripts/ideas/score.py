import sys, glob, pickle, pandas as pd
sys.path.insert(0, '/home/claude/work/bt5'); import evalx as E
rows = []
for p in sorted(glob.glob('/home/claude/work/ideas/*.pkl')):
    P = pickle.load(open(p, 'rb'))
    if len(P) < 30: continue
    nm, sym = P[0][0], P[0][1]; tr = [x for x in P if x[2] < '2025-01-01']; te = [x for x in P if x[2] >= '2025-01-01']
    best = max(E.GRID, key=lambda g: E.score(tr, g).rs.sum())
    r = dict(idea=nm, idx=sym, trades=len(P), per_month=round(len(P) / 58, 1))
    for lab, g in (('20/30/5', (20, 30, 5)), ('15/15/5', (15, 15, 5))):
        a, b = E.score(tr, g), E.score(te, g)
        r[f'{lab} won%'] = round((pd.concat([a, b]).rs > 0).mean() * 100); r[f'{lab} train'] = round(a.rs.sum()); r[f'{lab} TEST'] = round(b.rs.sum())
    a, b = E.score(tr, best), E.score(te, best); gm = b.groupby(b.day.str[:7]).rs.sum()
    r.update({'best_exit(train)': f"{best[0]}/{best[1]}/5", 'best train': round(a.rs.sum()), 'best TEST': round(b.rs.sum()), 'TEST good months': f"{(gm > 0).sum()}/{len(gm)}",
              'TEST avg/trade': round(b.rs.mean()) if len(b) else None})
    rows.append(r)
pd.set_option('display.width', 280); D = pd.DataFrame(rows); print(D.to_string(index=False)); D.to_csv('/home/claude/work/ideas/ideas_scores.csv', index=False)
