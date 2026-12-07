exec(open('swing_real.py').read().split("out = []")[0])
import itertools
def go(stop, target, lad, slip=0.5):
    global LAD
    LAD = lad; out = []
    for tr in T.itertuples():
        df = load(tr.sym, tr.date, 'CALL' if tr.call else 'PUT')
        if df is None: continue
        r = run(tr, df, stop=stop, target=target, slip=slip)
        if r: out.append(dict(strategy=tr.strategy, date=tr.date, lot=tr.lot, **r))
    R = pd.DataFrame(out); R['rs'] = (R.exit - R.entry) * R.lot - 60
    return R
L6 = [(s, s - 6) for s in range(10, 200, 10)]; L10 = [(s, s - 10) for s in range(20, 200, 10)]
for lab, (st, tg, ld) in {'app exits 22/60 trail+10->+4': (22, 60, L6), 'stop30 tgt60 trail': (30, 60, L6), 'stop22 trail wider (+20->+10)': (22, 60, L10),
                          'stop22 no trail tgt30': (22, 30, []), 'stop30 no trail tgt30': (30, 30, []), 'stop22 no trail tgt60': (22, 60, [])}.items():
    R = go(st, tg, ld)
    print(lab, ' | '.join(f"{k}: {len(g)} {(g.rs>0).mean()*100:.0f}% ₹{g.rs.mean():+.0f}" for k, g in R.groupby('strategy')))
