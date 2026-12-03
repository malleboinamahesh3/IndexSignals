"""Real-alert strategies with different stop / trail settings (5 yrs, app back-test engine, modelled option prices).
Run: RESEARCH_DATA=<folder with F_live.pkl> python research/scripts/stop_test.py"""
import os, sys, pickle
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'app'))
import pandas as pd
from indexsignals import config, backtest as BT
from indexsignals.strategies import load_all
SP = os.environ.get('RESEARCH_DATA', 'research_data')
F = pickle.load(open(f'{SP}/F_live.pkl', 'rb'))
VARIANTS = {"now (strategy's own)": None, "stop -10%, same trail": (10, None, None), "stop -15%, same trail": (15, None, None),
            "stop -10%, quick trail 5/2": (10, 5, 2), "own stop, quick trail 5/2": (None, 5, 2)}
rows = []
for s in load_all(config.load_settings()):
    for n in s.indices:
        if s.tier(n) != "live" or s.id == "IX": continue
        base = s.exit_rule(n)
        for vn, v in VARIANTS.items():
            st, sp, gp = base if v is None else (v[0] or base[0], v[1] if v[1] is not None else base[1], v[2] if v[2] is not None else base[2])
            s.exit_rule = (lambda sym, r=(st, sp, gp): r)
            t = BT.run(s, F[n]); sm = BT.summary(t, len(F[n].days))
            t["hold"] = t.exit_k - t.entry_k
            rows.append(dict(strategy=s.id, index=n, variant=vn, rule=f"{st:.0f}/{sp:.0f}/{gp:.0f}", trades=len(t),
                             win=(t.rs > 0).mean() * 100, avg_rs=t.rs.mean(), total_rs=t.rs.sum(), hold_min=t.hold.median(),
                             years=sm.get("profitable years", "")))
        del s.exit_rule
R = pd.DataFrame(rows); pd.set_option('display.width', 250)
R.to_csv(f'{SP}/stop_test.csv', index=False)
print(R.round(1).to_string(index=False))
