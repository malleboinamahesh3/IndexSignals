"""Index (real-alert) strategies on REAL option prices: the app's own backtester (app/indexsignals/backtest.py), with the
option model swapped for the Dhan prices of the same strike (ATM or ITM, fixed from entry, nearest weekly expiry).
Prints model vs real for every strategy, so the two can be compared like for like.
Run:  DHAN_DATA=... RESEARCH_DATA=... python research/scripts/real_index.py"""
import os, sys, pickle, time
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
import numpy as np, pandas as pd
import real_lab as R
from indexsignals import backtest as BT, optionmodel as OM
from indexsignals.strategies import load_all

D_ALL = {}


class RealOM:
    """drop-in for optionmodel inside backtest.py: premium_path returns real prices (NaN-free) or [] when not available"""
    LOT = OM.LOT
    expiry_weekday = staticmethod(OM.expiry_weekday)
    trail_exit = staticmethod(OM.trail_exit)

    @staticmethod
    def premium_path(sym, day, k, path, vix, call, mode, next_week, w, volm, strike=None):
        D = D_ALL.get(sym, {}); x = D.get(str(pd.Timestamp(day).date()))
        side = "CALL" if call else "PUT"
        if x is None or side not in x:
            if not next_week and w == 1.0:                                   # A3's +50% detection: model when no data
                return OM.premium_path(sym, day, k, path, vix, call, mode, next_week, w, volm, strike=strike)
            return np.array([]), None
        a = x[side]; n = len(path)
        if strike is None:
            pos = 3 if mode == "ATM" else (2 if call else 4)                     # ITM: call ATM-1, put ATM+1
            strike = a["k"][pos, k]
            if not np.isfinite(strike): return np.array([]), None
        out = []
        for j in range(k, min(k + n, 375)):
            hit = np.flatnonzero(a["k"][:, j] == strike)
            if not len(hit): break
            out.append(a["c"][hit[0], j])
        p = np.array(out, float)
        if len(p) and (~np.isfinite(p)).any(): p = p[:np.argmax(~np.isfinite(p))]
        if len(p) and len(p) < n: p = np.r_[p, np.full(n - len(p), p[-1])]      # strike left the +/-3 window: hold last
        return p, strike


def run_all():
    F = pickle.load(open(os.path.join(os.environ.get("RESEARCH_DATA", "."), "F_live.pkl"), "rb"))
    for sym in ("NIFTY", "SENSEX"):
        D_ALL[sym] = R.load(sym)
    import copy
    strats = [copy.deepcopy(s) for s in load_all() if not s.id.startswith("SC")]
    out = []
    for s in strats:
        for sym in s.indices:
            if sym not in F: continue
            f = F[sym]; dates = {str(pd.Timestamp(x).date()) for x in f.days}
            first = min(D_ALL[sym]) if D_ALL[sym] else None
            sd = max(21, next((i for i, x in enumerate(f.days) if str(pd.Timestamp(x).date()) >= first), 21))
            t0 = time.time()
            import copy                                                          # strategies keep per-run state:
            if hasattr(f, "memory"): f.memory = {}                              # some strategies remember days on the frame
            BT.OM = OM; tm = BT.run(copy.deepcopy(s), f, start_day=sd)          # a fresh copy for every run
            if hasattr(f, "memory"): f.memory = {}
            BT.OM = RealOM; tr = BT.run(copy.deepcopy(s), f, start_day=sd)
            BT.OM = OM
            nd = len(f.days) - sd
            for lab, t in (("model", tm), ("REAL", tr)):
                if len(t) == 0: out.append(dict(id=s.id, sym=sym, kind=lab, trades=0)); continue
                yr = t.groupby(t.date.str[:4]).rs.sum(); half = t.date.sort_values().iloc[int(len(t) * 0.6)]
                a, b = t[t.date < half], t[t.date >= half]
                out.append(dict(id=s.id, sym=sym, kind=lab, trades=len(t), per_month=len(t) / nd * 21, win=(t.rs > 0).mean() * 100,
                                win_old=(a.rs > 0).mean() * 100, win_new=(b.rs > 0).mean() * 100, rs=t.rs.mean(),
                                rs_old=a.rs.mean(), rs_new=b.rs.mean(), total=t.rs.sum(), years=f"{(yr > 0).sum()}/{len(yr)}",
                                tier="live" if s.tier(sym) == "live" else "paper"))
            print(f"{s.id:5s} {sym:6s} model {len(tm):4d} / real {len(tr):4d} trades  [{time.time()-t0:.0f}s]", flush=True)
            if len(tr): tr.to_csv(f"real_index_{s.id}_{sym}.csv", index=False)
    r = pd.DataFrame(out); r.to_csv("real_index_summary.csv", index=False)
    return r


if __name__ == "__main__":
    r = run_all()
    pd.set_option("display.width", 250)
    print(r.round(1).to_string(index=False))
