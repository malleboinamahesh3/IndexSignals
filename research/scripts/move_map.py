"""Move map: what did our indicators show right BEFORE real option trades won or lost? (no hindsight: features use only
data up to minute k; the outcome is the REAL ATM call / put bought at k+1 with the scalp exits).
Every STEP minutes, 09:30-13:44, every day: one CALL row and one PUT row.
Model: gradient boosting trained on the OLDER years only, tested on the NEWER years it never saw.
Run:  DHAN_DATA=... RESEARCH_DATA=... python research/scripts/move_map.py build|model"""
import os, sys, pickle, time
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
import numpy as np, pandas as pd
import real_lab as R
from indexsignals.strategies.base import SCALP_LADDER

STEP = int(os.environ.get("STEP", "3"))
OUTF = os.environ.get("OUTF", "move_map")


def ema(x, n): return pd.Series(x).ewm(span=n, adjust=False).mean().values
def rma(x, n): return pd.Series(x).ewm(alpha=1 / n, adjust=False).mean().values


def rsi(c, n):
    d = np.diff(c, prepend=c[0]); up = rma(np.clip(d, 0, None), n); dn = rma(np.clip(-d, 0, None), n)
    return 100 - 100 / (1 + up / np.where(dn == 0, 1e-9, dn))


def supertrend(h, l, c, n=10, m=3.0):
    pc = np.r_[c[0], c[:-1]]; tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc))); atr = rma(tr, n)
    hl = (h + l) / 2; ub = hl + m * atr; lb = hl - m * atr; fu = ub.copy(); fl = lb.copy(); d = np.ones(len(c))
    for i in range(1, len(c)):
        fu[i] = ub[i] if (ub[i] < fu[i-1] or c[i-1] > fu[i-1]) else fu[i-1]
        fl[i] = lb[i] if (lb[i] > fl[i-1] or c[i-1] < fl[i-1]) else fl[i-1]
        d[i] = 1 if c[i] > fu[i-1] else (-1 if c[i] < fl[i-1] else d[i-1])
    return d


def day_features(prev_c, prev_rng, o, h, l, c):
    """all per-minute index features for one day (arrays of 375), using only data up to each minute"""
    n = len(c); X = {}
    pc = np.r_[prev_c[-60:], c]                                         # yesterday's last hour as warm-up
    off = len(pc) - n
    e9, e21, e50 = (ema(pc, s)[off:] for s in (9, 21, 50))
    X["dist_e21"] = (c - e21) / c * 1e4; X["dist_e50"] = (c - e50) / c * 1e4; X["e9_e21"] = (e9 - e21) / c * 1e4
    X["rsi14"] = rsi(pc, 14)[off:]; X["rsi2"] = rsi(pc, 2)[off:]
    m = ema(pc, 12) - ema(pc, 26); X["macd_h"] = ((m - ema(m, 9))[off:]) / c * 1e4
    c3 = pc[2::3]; r3 = rsi(c3, 2)                                        # 3-min candle j closes at minute 3j+2
    j = (np.arange(len(pc)) + 1) // 3 - 1                               # last COMPLETED 3-min candle at each minute
    X["rsi2_3m"] = np.where(j >= 0, r3[np.clip(j, 0, len(r3) - 1)], 50.0)[off:]
    X["st"] = supertrend(np.r_[prev_c[-60:], h], np.r_[prev_c[-60:], l], pc)[off:]
    tp = (h + l + c) / 3; vw = np.cumsum(tp) / np.arange(1, n + 1); X["dist_vwap"] = (c - vw) / c * 1e4
    hi, lo = np.maximum.accumulate(h), np.minimum.accumulate(l)
    X["rng_so_far"] = (hi - lo) / prev_rng; X["pos_in_rng"] = (c - lo) / np.maximum(hi - lo, 1e-9)
    X["from_open"] = (c - o[0]) / o[0] * 1e4; X["gap"] = np.full(n, (o[0] - prev_c[-1]) / prev_c[-1] * 1e4)
    for w in (3, 5, 15, 30):
        X[f"mom{w}"] = (c - np.r_[np.full(w, c[0]), c[:-w]]) / c * 1e4
    tr = np.maximum(h - l, np.abs(h - np.r_[c[0], c[:-1]])); X["atr14"] = rma(tr, 14) / c * 1e4
    X["minute"] = np.arange(n)
    return X


def build(sym):
    F = pickle.load(open(os.path.join(os.environ.get("RESEARCH_DATA", "."), "F_live.pkl"), "rb")); f = F[sym]
    D = R.load(sym); rows = []; t0 = time.time()
    days = [d for d in range(31, len(f.days)) if str(f.days[d])[:10] in D]
    for n_, d in enumerate(days):
        day = str(f.days[d])[:10]; o, h, l, c, _ = f.minute_data(d)
        if len(c) < 361: continue
        po, ph, pl, pcl, _ = f.minute_data(d - 1)
        rngs = [np.ptp(np.r_[f.minute_data(d - j)[1], f.minute_data(d - j)[2]]) for j in range(1, 11)]
        X = day_features(pcl, np.mean(rngs), o[:375], h[:375], l[:375], c[:375])
        vix = f.vix_at(d, 15, 15)
        x = D[day]
        for k in range(15, 270, STEP):
            base = {key: float(v[k]) for key, v in X.items()}
            base.update(day=day, k=k, vix=vix, wd=pd.Timestamp(day).weekday())
            ce, pe = x.get("CALL"), x.get("PUT")
            if ce is None or pe is None: continue
            ocall, oput = np.nansum(ce["oi"][:, k]), np.nansum(pe["oi"][:, k])
            ocall15, oput15 = np.nansum(ce["oi"][:, max(0, k - 15)]), np.nansum(pe["oi"][:, max(0, k - 15)])
            base.update(pcr=oput / max(ocall, 1), pcr_chg=oput / max(ocall, 1) - oput15 / max(ocall15, 1),
                        call_oi_chg=(ocall - ocall15) / max(ocall15, 1) * 100, put_oi_chg=(oput - oput15) / max(oput15, 1) * 100,
                        iv_call=ce["iv"][3, k], iv_put=pe["iv"][3, k], iv_chg=ce["iv"][3, k] - ce["iv"][3, max(0, k - 15)],
                        prem_call=ce["c"][3, k], prem_put=pe["c"][3, k])
            for s, side in ((1, "CALL"), (-1, "PUT")):
                fl = R.follow(x, side, k + 1)
                if fl is None: continue
                K, oo, hh, ll, cc = fl
                if not np.isfinite(oo[k + 1]) and not np.isfinite(cc[k + 1]): continue
                pct, j, why = R.trade(oo, hh, ll, cc, k + 1, 20, None, SCALP_LADDER, 5)
                entry = oo[k + 1] if np.isfinite(oo[k + 1]) else cc[k + 1]
                r = dict(base); r.update(s=s, pct=pct, rs=pct / 100 * entry * 1.003 * R.LOT[sym] - R.CHARGES, mins=j - k - 1)
                rows.append(r)
        if n_ % 100 == 0: print(f"  {sym} {n_}/{len(days)} days, {len(rows)} rows, {time.time()-t0:.0f}s", flush=True)
    df = pd.DataFrame(rows); df.to_pickle(f"{OUTF}_{sym}.pkl"); return df


FEATS = None


def model(sym, split_day=None):
    from sklearn.ensemble import HistGradientBoostingClassifier
    df = pd.read_pickle(f"{OUTF}_{sym}.pkl")
    df["win"] = (df.rs > 0).astype(int)
    # direction-aware versions: what the feature says FOR the trade's side
    for col in ("dist_e21", "dist_e50", "e9_e21", "macd_h", "dist_vwap", "from_open", "gap", "mom3", "mom5", "mom15", "mom30", "st", "pcr_chg"):
        df[col + "_s"] = df[col] * df.s
    df["rsi14_s"] = np.where(df.s > 0, df.rsi14, 100 - df.rsi14); df["rsi2_s"] = np.where(df.s > 0, df.rsi2, 100 - df.rsi2)
    df["rsi2_3m_s"] = np.where(df.s > 0, df.rsi2_3m, 100 - df.rsi2_3m); df["pos_s"] = np.where(df.s > 0, df.pos_in_rng, 1 - df.pos_in_rng)
    df["iv_own"] = np.where(df.s > 0, df.iv_call, df.iv_put); df["prem_own"] = np.where(df.s > 0, df.prem_call, df.prem_put)
    df["own_oi_chg"] = np.where(df.s > 0, df.call_oi_chg, df.put_oi_chg); df["opp_oi_chg"] = np.where(df.s > 0, df.put_oi_chg, df.call_oi_chg)
    df["pcr_s"] = np.where(df.s > 0, df.pcr, 1 / df.pcr.clip(lower=1e-3))
    feats = [c for c in df.columns if c.endswith("_s")] + ["rsi14_s", "rsi2_s", "rsi2_3m_s", "pos_s", "iv_own", "prem_own",
             "own_oi_chg", "opp_oi_chg", "pcr_s", "rng_so_far", "atr14", "minute", "vix", "wd", "iv_chg", "s"]
    feats = list(dict.fromkeys(feats))
    days = sorted(df.day.unique()); split_day = split_day or days[int(len(days) * 0.6)]
    tr, te = df[df.day < split_day], df[df.day >= split_day]
    clf = HistGradientBoostingClassifier(max_depth=4, learning_rate=0.05, max_iter=300, min_samples_leaf=400,
                                         l2_regularization=1.0, random_state=1)
    clf.fit(tr[feats], tr.win)
    te = te.copy(); te["p"] = clf.predict_proba(te[feats])[:, 1]
    tr = tr.copy(); tr["p"] = clf.predict_proba(tr[feats])[:, 1]
    print(f"\n### {sym}: train {tr.day.min()}..{tr.day.max()} ({len(tr):,} rows), TEST {te.day.min()}..{te.day.max()} ({len(te):,} rows never seen)")
    print(f"  all minutes (no filter): win {te.win.mean()*100:.1f}%  Rs/trade {te.rs.mean():.0f}")
    for q in (0.5, 0.8, 0.9, 0.95, 0.98, 0.99):
        thr = tr.p.quantile(q); a = te[te.p >= thr]; b = tr[tr.p >= thr]
        if len(a) < 30: continue
        per_day = len(a) / te.day.nunique()
        print(f"  model top {100-q*100:4.1f}% (p >= {thr:.3f}): TEST {len(a):6d} trades {per_day:5.2f}/day win {a.win.mean()*100:5.1f}% Rs {a.rs.mean():6.0f}"
              f"   | train win {b.win.mean()*100:5.1f}% Rs {b.rs.mean():6.0f}")
    from sklearn.inspection import permutation_importance
    sub = te.sample(min(20000, len(te)), random_state=1)
    imp = permutation_importance(clf, sub[feats], sub.win, n_repeats=3, random_state=1, scoring="roc_auc")
    order = np.argsort(-imp.importances_mean)[:12]
    print("  what matters most (test data):", ", ".join(f"{feats[i]} {imp.importances_mean[i]:.3f}" for i in order))
    return clf, feats, tr, te


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    syms = sys.argv[2:] or ["NIFTY", "SENSEX"]
    for sym in syms:
        if cmd == "build": build(sym)
        else: model(sym)
