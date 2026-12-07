"""Expiry-day design lab (real Dhan prices, same-day options): which ENTRY x STRIKE x EXIT design works on expiry days?
Entries (index 1-min data, signal on a closed candle, buy at the next minute's open):
  RB12/RB13  break of the day's range so far, first break after 12:00 / 13:00
  ORB30      first 1-min close outside the 09:15-09:45 range (until 13:00)
  PDHL       first break of yesterday's high / low
  MOM15      15-min move > 0.35% in one direction after 11:00 (momentum burst)
Strikes: ATM, OTM1, OTM2 (calls above spot, puts below).  Exits: stop% / target% / 15:15, or 'trail' = stop then ladder x3.
Run:  DHAN_DATA=... RESEARCH_DATA=... python research/scripts/expiry_lab.py"""
import os, sys, pickle
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
import numpy as np, pandas as pd
import real_lab as R
from indexsignals import optionmodel as OM
from indexsignals.strategies.base import trail_level

LADDER3 = ((15, 9), (24, 15), (30, 24), (45, 39), (60, 54))       # the scalp ladder x3 (same-day options move 3x faster)


def follow_pos(x, side, pos, m0):
    a = x.get(side)
    if a is None or not np.isfinite(a["k"][pos, m0]): return None
    K = a["k"][pos, m0]; o, h, l, c = (np.full(375, np.nan) for _ in range(4))
    for j in range(m0, 375):
        hit = np.flatnonzero(a["k"][:, j] == K)
        if len(hit): i = hit[0]; o[j], h[j], l[j], c[j] = a["o"][i, j], a["h"][i, j], a["l"][i, j], a["c"][i, j]
    return o, h, l, c


def signals(o, h, l, c, ph, pl):
    ev = []
    def first(cond_up, cond_dn, k0, k1, tag):
        for k in range(k0, k1):
            if cond_up(k): ev.append((tag, k, 1)); return
            if cond_dn(k): ev.append((tag, k, -1)); return
    for t0, tag in ((165, "RB12"), (225, "RB13")):
        hi, lo = h[:t0].max(), l[:t0].min()
        first(lambda k: c[k] > hi, lambda k: c[k] < lo, t0, 340, tag)
    hi, lo = h[:30].max(), l[:30].min(); first(lambda k: c[k] > hi, lambda k: c[k] < lo, 30, 225, "ORB30")
    first(lambda k: c[k] > ph, lambda k: c[k] < pl, 5, 340, "PDHL")
    first(lambda k: (c[k] - c[k - 15]) / c[k - 15] > 0.0035, lambda k: (c[k] - c[k - 15]) / c[k - 15] < -0.0035, 105, 340, "MOM15")
    return ev


EXITS = {"s30/t30": (30, 30, None), "s30/t60": (30, 60, None), "s40/t80": (40, 80, None), "s50/t100": (50, 100, None),
         "s50/none(15:15)": (50, None, None), "s40/trail x3": (40, None, LADDER3), "s25/trail x3": (25, None, LADDER3)}


def run(sym, F):
    f = F[sym]; D = R.load(sym); rows = []
    for d in range(30, len(f.days)):
        day = pd.Timestamp(f.days[d]); ds = str(day.date())
        if ds not in D or OM.expiry_weekday(sym, day) != day.weekday(): continue
        o, h, l, c, _ = f.minute_data(d)
        if len(c) < 361: continue
        _, ph_, pl_, _, _ = f.minute_data(d - 1)
        for tag, k, s in signals(o[:375], h[:375], l[:375], c[:375], ph_.max(), pl_.min()):
            side = "CALL" if s > 0 else "PUT"
            for sname, off in (("ATM", 0), ("OTM1", 1), ("OTM2", 2)):
                pos = 3 + off if s > 0 else 3 - off
                fl = follow_pos(D[ds], side, pos, k + 1)
                if fl is None: continue
                oo, hh, ll, cc = fl
                entry = oo[k + 1] if np.isfinite(oo[k + 1]) else cc[k + 1]
                if not np.isfinite(entry) or entry < 2: continue
                for ename, (st, tg, lad) in EXITS.items():
                    pct, j, why = R.trade(oo, hh, ll, cc, k + 1, st, tg, lad, 15 if lad else 0)
                    rows.append(dict(sym=sym, day=ds, sig=tag, strike=sname, exit=ename, k=k, s=s, entry=entry, pct=pct,
                                     rs=pct / 100 * entry * 1.003 * R.LOT[sym] - R.CHARGES, why=why))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    F = pickle.load(open(os.path.join(os.environ.get("RESEARCH_DATA", "."), "F_live.pkl"), "rb"))
    allt = pd.concat([run(s, F) for s in ("NIFTY", "SENSEX")]); allt.to_csv("expiry_lab_trades.csv", index=False)
    g = allt.groupby(["sym", "sig", "strike", "exit"])
    res = g.agg(n=("rs", "size"), win=("rs", lambda x: (x > 0).mean() * 100), rs=("rs", "mean")).reset_index()
    def halves(grp):
        grp = grp.sort_values("day"); m = len(grp) // 2
        return pd.Series({"rs_old": grp.rs.iloc[:m].mean(), "rs_new": grp.rs.iloc[m:].mean()})
    hv = g.apply(halves).reset_index(); res = res.merge(hv, on=["sym", "sig", "strike", "exit"])
    res["robust"] = (res.rs_old > 0) & (res.rs_new > 0)
    pd.set_option("display.width", 220); pd.set_option("display.max_rows", 400)
    for sym in ("NIFTY", "SENSEX"):
        r = res[res.sym == sym].sort_values("rs", ascending=False)
        print(f"\n### {sym} expiry days - top 20 designs (n = trades over the expiry days with data)")
        print(r.head(20).round(1).to_string(index=False))
        print(f"  robust (both halves positive): {r.robust.sum()} of {len(r)} designs")
