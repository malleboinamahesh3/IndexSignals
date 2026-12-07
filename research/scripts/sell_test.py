"""Option SELLING on real prices (Dhan): the classic algo-platform '09:20 straddle' and its hedged version (iron fly).
Short ATM CE + PE at 09:20 (fixed strikes); each short leg has its own stop at +SL% of its sell price; exit 15:15.
Iron fly = same + bought wings 3 strikes away (ATM+3 CE, ATM-3 PE) held to 15:15 (caps the loss, needs far less margin).
Costs 0.3% per leg per side + Rs 30 per leg. Lot: NIFTY 65, SENSEX 20."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
import numpy as np, pandas as pd, real_lab as R
COST = 0.003


def leg(x, side, pos_idx, m0):
    K = x[side]["k"][pos_idx, m0]
    if not np.isfinite(K): return None
    o, h, l, c = (np.full(375, np.nan) for _ in range(4))
    for j in range(m0, 375):
        hit = np.flatnonzero(x[side]["k"][:, j] == K)
        if len(hit): i = hit[0]; o[j], h[j], l[j], c[j] = (x[side][f][i, j] for f in ("o", "h", "l", "c"))
    return o, h, l, c


def short_leg(o, h, l, c, m0, sl):
    e = (o[m0] if np.isfinite(o[m0]) else c[m0]) * (1 - COST); stop = e * (1 + sl / 100); last = m0
    for j in range(m0, R.SQUARE_OFF):
        if not np.isfinite(c[j]): break
        if h[j] >= stop: return e - max(stop, o[j] if j > m0 and np.isfinite(o[j]) else stop) * (1 + COST)
        last = j
    return e - c[last] * (1 + COST)


def long_leg(o, h, l, c, m0):
    e = (o[m0] if np.isfinite(o[m0]) else c[m0]) * (1 + COST); last = m0
    for j in range(m0, R.SQUARE_OFF):
        if not np.isfinite(c[j]): break
        last = j
    return c[last] * (1 - COST) - e


for sym in ("NIFTY", "SENSEX"):
    D = R.load(sym); m0 = 5
    for sl in (20, 25, 30, 40):
        rows = []
        for day in sorted(D):
            x = D[day]
            if "CALL" not in x or "PUT" not in x: continue
            ce, pe = leg(x, "CALL", 3, m0), leg(x, "PUT", 3, m0)
            if ce is None or pe is None: continue
            s = short_leg(*ce, m0, sl) + short_leg(*pe, m0, sl)
            wc, wp = leg(x, "CALL", 6, m0), leg(x, "PUT", 0, m0)
            w = (long_leg(*wc, m0) + long_leg(*wp, m0)) if (wc is not None and wp is not None) else np.nan
            rows.append(dict(day=day, straddle=s * R.LOT[sym] - 60, fly=(s + w) * R.LOT[sym] - 120 if np.isfinite(w) else np.nan))
        t = pd.DataFrame(rows).dropna(); sp = t.day.iloc[int(len(t) * 0.6)]
        for col in ("straddle", "fly"):
            a, b = t[t.day < sp][col], t[t.day >= sp][col]; yrs = t.groupby(t.day.str[:4])[col].sum()
            print(f"{sym} SL {sl}% {col:8s}: {len(t)} days win {(t[col]>0).mean()*100:5.1f}%  Rs/day {t[col].mean():6.0f} "
                  f"(old {a.mean():5.0f} / new {b.mean():5.0f})  worst day {t[col].min():7.0f}  years+ {(yrs>0).sum()}/{len(yrs)}  total {t[col].sum():9,.0f}")
