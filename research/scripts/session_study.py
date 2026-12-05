"""Session study (05-Dec): WHEN do the scalp signals work? And model-free index facts.
Part A - the scalp-lab signals (SC7, SC7M, SC8, SC3V, SC3) traded with the ladder exit; every trade tagged with:
          time window, VIX level, VIX change since 09:20, opening gap, day range so far vs 10-day average, weekday,
          days to expiry, trade direction vs day's direction. Report win% / Rs per slice, both indices, old vs new.
Part B - index only (no option model): after a strong 15-min move, does the next 15 min continue or reverse - by time.
Part C - NIFTY vs SENSEX: does one lead the other minute to minute?
Run:  RESEARCH_DATA=<folder with F_live.pkl> python research/scripts/session_study.py"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np, pandas as pd
import scalp_lab as LB
from indexsignals import optionmodel as OM

SIGS = {"SC7": lambda D: LB._vwap_ok(D, LB.sig_rsi2(D, 3, 5, 95)),
        "SC7M": lambda D: LB._vwap_ok(D, LB.sig_rsi2_mom(D)),
        "SC8": lambda D: LB._vwap_ok(D, LB.sig_inside_bar(D)),
        "SC3V": lambda D: LB.sig_sc3(D, True),
        "SC3": lambda D: LB.sig_sc3(D)}


def trades(D, ev):
    f = D.f; rows = []; days = D.days; pos = {d: i for i, d in enumerate(days)}
    rng = {d: (D.m[d][1].max() - D.m[d][2].min()) for d in days}
    for d in sorted(ev):
        if d < 30 or pos.get(d, 0) < 11: continue
        o, h, l, c = D.m[d]; day = pd.Timestamp(f.days[d]); busy = -1
        prev = days[pos[d] - 1]; pc = D.m[prev][3][-1]; gap = (o[0] - pc) / pc * 100
        avg_rng = np.mean([rng[days[pos[d] - j]] for j in range(1, 11)])
        v0 = f.vix_at(d, 5, f.vix0[d] if np.isfinite(f.vix0[d]) else 15)
        dte = (OM.expiry_weekday(D.sym, day) - day.weekday()) % 7
        for k, s in sorted(ev[d]):
            if k < LB.FIRST or k > LB.LAST or k <= busy: continue
            vx = f.vix_at(d, k, v0)
            prem, _ = OM.premium_path(D.sym, day, k + 1, c[k + 1:LB.EOD + 1], f.vix_at(d, 15, v0), s > 0, "ATM", True, 0.5, 1.05)
            if len(prem) < 3: continue
            pct, j = LB.exit_path(prem, "ladder"); busy = k + 1 + j
            rs = pct / 100 * prem[0] * 1.003 * OM.LOT[D.sym] - 60
            rows.append(dict(d=d, k=k, s=s, rs=rs, win=rs > 0, vix=vx, dvix=vx - v0, gap=gap,
                             rng=(h[:k + 1].max() - l[:k + 1].min()) / avg_rng, wd=day.weekday(), dte=dte,
                             withday=np.sign(c[k] - o[0]) == s))
    return pd.DataFrame(rows)


def slices(t):
    t = t.copy()
    t["time"] = pd.cut(t.k, [14, 45, 90, 180, 270, 331], labels=["09:30-10:00", "10:00-10:45", "10:45-12:15", "12:15-13:45", "13:45-14:46"])
    t["vixlvl"] = pd.cut(t.vix, [0, 12, 14, 17, 100], labels=["<12", "12-14", "14-17", ">17"])
    t["vixchg"] = pd.cut(t.dvix, [-99, -0.3, 0.3, 99], labels=["VIX falling", "VIX flat", "VIX rising"])
    t["gapc"] = pd.cut(t.gap, [-99, -0.4, 0.4, 99], labels=["gap down", "flat open", "gap up"])
    t["rngc"] = pd.cut(t.rng, [0, 0.5, 0.8, 99], labels=["quiet so far", "normal", "already wide"])
    t["exp"] = np.where(t.dte == 0, "expiry day", np.where(t.dte == 1, "day before", "other days"))
    t["dir"] = np.where(t.withday, "with day's move", "against day's move")
    return t


def show(name, t, nd):
    sp = int(nd * 0.6); t = slices(t); base = t.win.mean() * 100
    print(f"\n### {name}: {len(t)} trades, win {base:.1f}%, Rs {t.rs.mean():.0f}")
    for col in ("time", "vixlvl", "vixchg", "gapc", "rngc", "exp", "dir"):
        for v, g in t.groupby(col, observed=True):
            if len(g) < 40: continue
            o, n = g[g.d < sp], g[g.d >= sp]
            flag = " <==" if (g.win.mean() * 100 - base >= 3 and o.win.mean() * 100 - base >= 1.5 and n.win.mean() * 100 - base >= 1.5) else ""
            flag = " (worse)" if (base - g.win.mean() * 100 >= 3 and base - o.win.mean() * 100 >= 1.5 and base - n.win.mean() * 100 >= 1.5) else flag
            print(f"  {col:6s} {str(v):20s} n {len(g):5d} win {g.win.mean()*100:5.1f}% (old {o.win.mean()*100:5.1f} / new {n.win.mean()*100:5.1f}) Rs {g.rs.mean():5.0f}{flag}")


def part_b(D):
    """15-min bars: after a move > 0.4 x the day's average 15-min range, P(next 15 min continues) by time of day."""
    out = {}
    for d in D.days[30:]:
        o, h, l, c = D.m[d]
        c15 = c[14::15][:24]; o15 = np.r_[o[0], c15[:-1]]; r = c15 - o15; a = np.mean(np.abs(r)) or 1
        for i in range(1, len(r) - 1):
            if abs(r[i]) > 0.4 * a * 2:
                tkey = f"{(9 * 60 + 15 + (i + 1) * 15) // 60:02d}:{(9 * 60 + 15 + (i + 1) * 15) % 60:02d}"
                out.setdefault(tkey, []).append(np.sign(r[i + 1]) == np.sign(r[i]))
    return {k: (np.mean(v) * 100, len(v)) for k, v in sorted(out.items())}


def part_c(DN, DS):
    """1-min returns: correlation same minute, and NIFTY(t) vs SENSEX(t+1) / SENSEX(t) vs NIFTY(t+1)."""
    same, n_lead, s_lead = [], [], []
    mn = {str(DN.f.days[d])[:10]: d for d in DN.days}; ms = {str(DS.f.days[d])[:10]: d for d in DS.days}
    for day in sorted(set(mn) & set(ms))[30:]:                     # align by DATE (day indexes differ per index)
        dn, ds = mn[day], ms[day]
        a = np.diff(DN.m[dn][3]) / DN.m[dn][3][:-1]; b = np.diff(DS.m[ds][3]) / DS.m[ds][3][:-1]; m = min(len(a), len(b))
        a, b = a[:m], b[:m]
        same.append(np.corrcoef(a, b)[0, 1]); n_lead.append(np.corrcoef(a[:-1], b[1:])[0, 1]); s_lead.append(np.corrcoef(b[:-1], a[1:])[0, 1])
    return np.nanmean(same), np.nanmean(n_lead), np.nanmean(s_lead)


if __name__ == "__main__":
    DS = {s: LB.Data(s) for s in ("NIFTY", "SENSEX")}
    for sym, D in DS.items():
        nd = len(D.f.days)
        for name, fn in SIGS.items():
            show(f"{sym} {name}", trades(D, fn(D)), nd)
    for sym, D in DS.items():
        print(f"\n### {sym}: after a strong 15-min move, % of next 15-min bars that CONTINUE (50% = coin flip)")
        for k, (p, n) in part_b(D).items(): print(f"  bar ending {k}: continue {p:5.1f}%  (n {n})")
    s, nl, sl = part_c(DS["NIFTY"], DS["SENSEX"])
    print(f"\n### NIFTY vs SENSEX 1-min returns: same-minute corr {s:.3f}; NIFTY->next SENSEX {nl:.3f}; SENSEX->next NIFTY {sl:.3f}")
