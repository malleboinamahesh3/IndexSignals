"""Every-day NIFTY / SENSEX option-buying strategies on 2 years of 1-minute data."""
import sys, pickle, math, itertools
import numpy as np, pandas as pd
from scipy.special import ndtr

D = pickle.load(open(sys.argv[1], "rb"))
dates = D.dates
SPLIT = dates[int(len(dates) * 0.6)]

def rows_for(name):
    return {D.date[i]: i for i in range(len(D.date)) if D.sym[i] == name}

IDX = {"NIFTY": rows_for("NIFTY 50"), "SENSEX": rows_for("SENSEX")}
VIX = rows_for("INDIA VIX")
BREADTH = {D.date[i]: D.breadth[i] for i in range(len(D.date)) if not D.is_index[i]}
STEP = {"NIFTY": 50, "SENSEX": 100}

def expiry_weekday(name, d):
    d = pd.Timestamp(d)
    if name == "NIFTY":
        return 3 if d < pd.Timestamp("2025-09-01") else 1      # Thu, then Tue
    if d < pd.Timestamp("2025-01-01"):
        return 4                                               # Fri
    return 1 if d < pd.Timestamp("2025-09-01") else 3          # Tue, then Thu

def dte_days(name, d):
    d = pd.Timestamp(d); wd = expiry_weekday(name, d)
    return (wd - d.weekday()) % 7   # calendar days to expiry (0 = expiry day)

def bs(spot, strike, t, vol, call, r=0.065):
    t = np.maximum(t, 1e-7); sq = vol * np.sqrt(t)
    d1 = (np.log(spot / strike) + (r + vol * vol / 2) * t) / sq; d2 = d1 - sq
    return spot * ndtr(d1) - strike * np.exp(-r * t) * ndtr(d2) if call else strike * np.exp(-r * t) * ndtr(-d2) - spot * ndtr(-d1)

def option_returns(name, d, i, t, call, end=345, skip_expiry=False):
    """Option P&L % path (after 0.3% slippage each way) for a strike one step in the money."""
    pc = D.prev_close[i]
    spot = pc * (1 + D.C[i, t:end + 1].astype(float) / 100)
    vix_row = VIX.get(d)
    vol = (100 + D.C[vix_row, t]) / 100 * D.prev_close[vix_row] / 100 if vix_row is not None else 0.14
    vol = max(vol, 0.08) * 1.05
    step = STEP[name]
    s0 = spot[0]
    strike = (math.floor(s0 / step) * step) if call else (math.ceil(s0 / step) * step)
    days = dte_days(name, d)
    minutes_left_today = (375 - t - np.arange(len(spot))) / 375
    tt = (days + minutes_left_today * 0.25) / 365   # expiry at 15:30; intraday time counts lightly
    prem = bs(spot, strike, tt, vol, call)
    if prem[0] <= 0.5:
        return None
    entry = prem[0] * 1.003
    return (prem * 0.997 - entry) / entry * 100, spot

def exit_sim(r, under, target, stop, trail=None, inval=None, call=True):
    rr = r[1:]; cm = np.maximum.accumulate(rr)
    lvl = np.full(len(rr), -float(stop))
    if trail:
        lvl = np.where(cm >= trail[0], np.floor(cm / trail[0]) * trail[0] - trail[1], lvl)
    lvl = np.concatenate([[-float(stop)], lvl[:-1]])
    ht = np.flatnonzero(rr >= target); hs = np.flatnonzero(rr <= lvl)
    hi = np.array([], dtype=int)
    if inval is not None:
        u = under[1:]
        hi = np.flatnonzero(u < inval) if call else np.flatnonzero(u > inval)
    k = [(ht[0] if len(ht) else 10**9, "target"), (hs[0] if len(hs) else 10**9, "stop"), (hi[0] if len(hi) else 10**9, "inval")]
    k.sort()
    if k[0][0] == 10**9:
        return rr[-1], "time"
    idx, why = k[0]
    if why == "target":
        return float(target), why
    if why == "stop":
        return float(lvl[idx]), ("stop" if lvl[idx] < 0 else "protect")
    return float(rr[idx]), why

def entries(name, strat, p):
    """Yield (date, row, t, call, inval_level) - at most one per day."""
    for d, i in IDX[name].items():
        if d not in BREADTH:
            continue
        c, h, l = D.C[i], D.H[i], D.L[i]
        if np.isnan(c[:300]).any():
            continue
        br = BREADTH[d]
        pc = D.prev_close[i]
        if strat == "orb":
            n = p["range"]
            hi, lo = np.nanmax(h[:n]), np.nanmin(l[:n])
            for t in range(n, p["last"]):
                if c[t] > hi * (1 + 0) + p["buf"] and (p.get("br") is None or (t >= 45 and br[min(t - 45, 60)] >= p["br"])):
                    yield d, i, t, True, pc * (1 + (hi - p["ibuf"]) / 100); break
                if c[t] < lo - p["buf"] and (p.get("br") is None or (t >= 45 and br[min(t - 45, 60)] <= 100 - p["br"])):
                    yield d, i, t, False, pc * (1 + (lo + p["ibuf"]) / 100); break
        elif strat == "breadth":
            for t in range(p["first"], p["last"] + 1):
                b = br[t - 45]
                move = c[t] - c[0]   # since 09:15 close, in % of prev close
                if b >= p["br"] and move >= p["move"]:
                    yield d, i, t, True, None; break
                if b <= 100 - p["br"] and move <= -p["move"]:
                    yield d, i, t, False, None; break
        elif strat == "gapgo":
            gap = D.gap[i]
            t = p["t"]
            if gap >= p["gap"] and c[t] > c[0] + p["move"]:
                yield d, i, t, True, None
            elif gap <= -p["gap"] and c[t] < c[0] - p["move"]:
                yield d, i, t, False, None
        elif strat == "fade":
            gap = D.gap[i]; t = p["t"]
            if gap >= p["gap"] and c[t] < c[0] - p["move"]:
                yield d, i, t, False, None
            elif gap <= -p["gap"] and c[t] > c[0] + p["move"]:
                yield d, i, t, True, None

def run(name, strat, p, ex):
    out = []
    for d, i, t, call, inval in entries(name, strat, p):
        res = option_returns(name, d, i, t, call)
        if res is None:
            continue
        r, under = res
        ret, why = exit_sim(r, under, call=call, inval=inval if ex.get("use_inval") else None,
                            **{k: v for k, v in ex.items() if k != "use_inval"})
        out.append((d, ret, why, dte_days(name, d) == 0))
    return pd.DataFrame(out, columns=["date", "ret", "why", "expiry"])

def stats(r):
    if len(r) == 0:
        return dict(n=0)
    i, o = r[r.date < SPLIT], r[r.date >= SPLIT]
    w = lambda x: (x.ret > 0).mean() * 100 if len(x) else np.nan
    return dict(n=len(r), cover=len(r) / len(IDX["NIFTY"]) * 100, win=w(r), win_in=w(i), win_out=w(o),
                avg=r.ret.mean(), avg_in=i.ret.mean(), avg_out=o.ret.mean())

if __name__ == "__main__":
    EX = {"tr10-6 s25": dict(target=80, stop=25, trail=(10, 6)), "tr15-8 s25": dict(target=80, stop=25, trail=(15, 8)),
          "tr10-6 s15": dict(target=80, stop=15, trail=(10, 6)), "30/20": dict(target=30, stop=20),
          "tr10-6 s25 +range exit": dict(target=80, stop=25, trail=(10, 6), use_inval=True)}
    P = []
    for n in [15, 30]:
        for buf in [0.0, 0.1]:
            for ibuf in [0.1, 0.25]:
                for brf in [None, 60]:
                    P.append(("orb", dict(range=n, last=225, buf=buf, ibuf=ibuf, br=brf)))
    for brv in [65, 70, 75, 80]:
        for mv in [0.2, 0.3, 0.5]:
            for last in [60, 90]:
                P.append(("breadth", dict(first=45, last=last, br=brv, move=mv)))
    for g in [0.3, 0.6]:
        for mv in [0.1, 0.2]:
            for t in [15, 30]:
                P.append(("gapgo", dict(gap=g, move=mv, t=t))); P.append(("fade", dict(gap=g, move=mv, t=t)))
    rows = []
    for name in ["NIFTY", "SENSEX"]:
        for strat, p in P:
            for exn, ex in EX.items():
                st = stats(run(name, strat, p, ex))
                rows.append(dict(index=name, strat=strat, params=str(p), exit=exn, **st))
    g = pd.DataFrame(rows); g.to_csv(sys.argv[2], index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 70)
    for name in ["NIFTY", "SENSEX"]:
        x = g[(g["index"] == name) & (g.n >= 60) & (g.avg_in > 0) & (g.avg_out > 0)].sort_values("avg", ascending=False)
        print(f"\n{name}: rule sets profitable in both halves: {len(x)} of {len(g[g['index']==name])}")
        print(x.head(15).round(1).to_string())
