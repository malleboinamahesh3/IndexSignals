"""Real prices, part 2: (A) exit grid on the saved signals of the best scalps; (B) OI / IV / PCR at entry vs outcome.
Uses real_trades/<SYM>_<SID>.csv from real_lab.py and the Dhan data. Run after real_lab.py."""
import os, sys, pickle
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
import numpy as np, pandas as pd, real_lab as R
from indexsignals.strategies.base import SCALP_LADDER
OUT = os.environ.get("OUT", "real_trades")
EXITS = {"tgt5/stop20 (SC3 now)": (20, 5, None, 0), "ladder/stop20 (scalps now)": (20, None, SCALP_LADDER, 5),
         "ladder/stop10": (10, None, SCALP_LADDER, 5), "ladder/stop15": (15, None, SCALP_LADDER, 5),
         "tgt10/stop10": (10, 10, None, 0), "tgt10/stop15": (15, 10, None, 0), "tgt15/stop15": (15, 15, None, 0),
         "tgt20/stop20": (20, 20, None, 0), "tgt8/stop20": (20, 8, None, 0), "tgt3/stop20": (20, 3, None, 0)}


def series(D, day, s, m0):
    fl = R.follow(D[day], "CALL" if s > 0 else "PUT", m0)
    return fl


def features(D, day, s, k):
    x = D[day]; m = k; f = {}
    side, opp = ("CALL", "PUT") if s > 0 else ("PUT", "CALL")
    a, b = x[side], x[opp]
    f["iv"] = a["iv"][3, m]; f["div15"] = a["iv"][3, m] - a["iv"][3, max(0, m - 15)]
    oi_side = np.nansum(a["oi"][:, m]); oi_opp = np.nansum(b["oi"][:, m])
    oi_side15 = np.nansum(a["oi"][:, max(0, m - 15)]); oi_opp15 = np.nansum(b["oi"][:, max(0, m - 15)])
    f["own_oi_chg"] = (oi_side - oi_side15) / max(oi_side15, 1) * 100          # OI of the option type we BUY (writers there = against us)
    f["opp_oi_chg"] = (oi_opp - oi_opp15) / max(oi_opp15, 1) * 100              # OI of the other side (writers there = support for us)
    f["pcr"] = np.nansum(x["PUT"]["oi"][:, m]) / max(np.nansum(x["CALL"]["oi"][:, m]), 1)
    f["pcr_dir"] = f["pcr"] if s > 0 else 1 / max(f["pcr"], 1e-9)               # >1 = more writers on the side that supports us
    return f


if __name__ == "__main__":
    F = pickle.load(open(os.path.join(os.environ.get("RESEARCH_DATA", "."), "F_live.pkl"), "rb"))
    for sym in ("NIFTY", "SENSEX"):
        D = R.load(sym)
        for sid in ("SC7", "SC3V", "SC7M", "SC8"):
            t = pd.read_csv(f"{OUT}/{sym}_{sid}.csv")
            print(f"\n=== {sym} {sid}: {len(t)} trades - exit grid on real prices")
            for name, (stop, tgt, lad, step) in EXITS.items():
                rs = []
                for _, r in t.iterrows():
                    fl = series(D, r.day, r.s, r.k + 1)
                    if fl is None: continue
                    K, o, h, l, c = fl
                    pct, j, why = R.trade(o, h, l, c, r.k + 1, stop, tgt, lad, step)
                    rs.append(pct / 100 * r.entry * 1.003 * R.LOT[sym] - R.CHARGES)
                rs = np.array(rs); half = len(rs) // 2
                print(f"  {name:28s} win {np.mean(rs>0)*100:5.1f}%  Rs/trade {rs.mean():6.0f}  (1st half {rs[:half].mean():5.0f} / 2nd {rs[half:].mean():5.0f})")
            fe = pd.DataFrame([features(D, r.day, r.s, r.k) for _, r in t.iterrows()]); t = pd.concat([t.reset_index(drop=True), fe], axis=1)
            t["win"] = t.rs > 0; base = t.win.mean() * 100
            print(f"  --- entry conditions (base win {base:.1f}%, Rs {t.rs.mean():.0f}) - quartiles, Q1 = lowest")
            for col in ("iv", "div15", "own_oi_chg", "opp_oi_chg", "pcr_dir"):
                q = pd.qcut(t[col].rank(method="first"), 4, labels=["Q1", "Q2", "Q3", "Q4"])
                g = t.groupby(q, observed=True).agg(win=("win", "mean"), rs=("rs", "mean"), lo=(col, "min"), hi=(col, "max"))
                print(f"  {col:11s} " + "  ".join(f"{i}: {r.win*100:4.1f}% Rs{r.rs:5.0f} [{r.lo:.2f}..{r.hi:.2f}]" for i, r in g.iterrows()))
