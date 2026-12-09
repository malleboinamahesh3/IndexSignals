"""09-Dec: Finest-style exits (tight stop, quick fixed exit) vs our exits, on REAL Dhan option prices, 5 years.
Signals = the app's own scalp strategies (cached once); each exit variant re-simulated with one-trade-at-a-time."""
import os, sys, pickle, time
sys.path.insert(0, os.path.dirname(__file__))
import real_lab as R
import numpy as np, pandas as pd
from indexsignals.strategies import scalp as S
VARIANTS = {"ours (app exits)": None,
            "stop5 tgt5": (5, 5, None), "stop5 tgt7": (5, 7, None), "stop5 tgt10": (5, 10, None),
            "stop7 tgt7": (7, 7, None), "stop10 tgt10": (10, 10, None), "stop3 tgt7": (3, 7, None),
            "stop5 ladder": (5, None, R.S.SCALP_LADDER if hasattr(R.S, "SCALP_LADDER") else None)}
def signals(sid, sym, F, D):
    st = getattr(S, sid)(); f = F[sym]; out = []
    for d in range(30, len(f.days)):
        day = str(f.days[d])[:10]
        if day not in D: continue
        o_, h_, l_, c_, _ = f.minute_data(d)
        if len(c_) < 361: continue
        for k in range(st.first_min, min(st.last_min, 345) + 1):
            sig = st.minute_entries(f, d, k)
            if sig: out.append((day, k, sig[0].direction))
    return st, out
def sim(st, sym, sigs, D, var):
    if var is None:
        stop, step, gap = st.exits[sym] if sym in st.exits else st.exits["NIFTY"]
        target = getattr(st, "premium_target", None); ladder = getattr(st, "trail_ladder", None)
    else:
        stop, target, ladder = var; step = 5 if ladder else 0
    rows = []; busy = (None, -1)
    for day, k, s in sigs:
        if busy[0] == day and k <= busy[1]: continue
        m0 = k + 1; fl = R.follow(D[day], "CALL" if s > 0 else "PUT", m0)
        if fl is None: continue
        K, o, h, l, c = fl
        if not (np.isfinite(o[m0]) or np.isfinite(c[m0])): continue
        pct, j, why = R.trade(o, h, l, c, m0, stop, target, ladder, step)
        e = o[m0] if np.isfinite(o[m0]) else c[m0]
        rows.append(dict(day=day, pct=pct, why=why, mins=j - m0, rs=pct / 100 * e * (1 + R.COST) * R.LOT[sym] - R.CHARGES))
        busy = (day, j)
    return pd.DataFrame(rows)
if __name__ == "__main__":
    F = pickle.load(open(os.environ.get("FPKL", "/home/claude/work/rd/F_live.pkl"), "rb"))
    sids = sys.argv[1:] or ["SC3", "SC3T", "SC3V", "SC4", "SC4T", "SC5", "SC6", "SC7", "SC7M", "SC8"]
    res = []
    for sym in os.environ.get("SYMS", "NIFTY,SENSEX").split(","):
        D = R.load(sym); print(f"[{sym}] {len(D)} days of real option prices", flush=True)
        for sid in sids:
            t0 = time.time(); st, sg = signals(sid, sym, F, D)
            for vn, v in VARIANTS.items():
                t = sim(st, sym, sg, D, v)
                if not len(t): continue
                yrs = t.groupby(t.day.str[:4]).rs.mean()
                res.append(dict(sym=sym, sid=sid, variant=vn, n=len(t), win=(t.rs > 0).mean() * 100, rs=t.rs.mean(),
                                total=t.rs.sum(), yrs_pos=f"{(yrs > 0).sum()}/{len(yrs)}", hold=t.mins.median()))
            print(f"  {sym} {sid}: {len(sg)} signals [{time.time()-t0:.0f}s]", flush=True)
            pd.DataFrame(res).to_csv(f"/home/claude/work/finest_exits_{os.environ.get('SYMS','ALL')}.csv", index=False)
    r = pd.DataFrame(res); print(r.round(1).to_string())
