"""Research on the TradeAlerts study export (paths.csv, breadth.csv, lots.csv).

For every stock-day and every minute 10:00-10:45 it builds the R1 features, then simulates buying a
delta ~0.6 option (Black-Scholes, IV from the stock's own recent range) with several exit rules.
Rule sets are compared on the first ~60% of days (in-sample) and the rest (out-of-sample).
"""
import sys, math, itertools
import numpy as np
import pandas as pd

MIN0 = 45          # index of 10:00 in a 375-minute day
EXIT_1500 = 345    # 15:00
DAYS_TO_EXPIRY = 12  # trading days, typical for current-month stock options


def load(folder):
    paths = pd.read_csv(f"{folder}/paths.csv")
    breadth = pd.read_csv(f"{folder}/breadth.csv")
    lots = pd.read_csv(f"{folder}/lots.csv")
    breadth["pct"] = breadth.advancing / breadth.total.clip(lower=1) * 100
    b = breadth.pivot(index="date", columns="minute", values="pct")
    def arr(s, n):
        out = np.full(n, np.nan)
        vals = [float(x) if x != "" else np.nan for x in str(s).split(";")]
        out[:min(n, len(vals))] = vals[:n]
        return out
    paths["close"] = paths.close_pct.map(lambda s: arr(s, 375))
    paths["high"] = paths.high_pct.map(lambda s: arr(s, 375))
    paths["low"] = paths.low_pct.map(lambda s: arr(s, 375))
    paths["rv"] = paths.rv_1000_1100.map(lambda s: arr(s, 61))
    return paths, b, lots


def norm_cdf(x):
    return 0.5 * (1 + np.vectorize(math.erf)(x / math.sqrt(2)))


def bs(spot, strike, t, vol, call=True, r=0.065):
    t = np.maximum(t, 1e-6)
    d1 = (np.log(spot / strike) + (r + vol * vol / 2) * t) / (vol * np.sqrt(t))
    d2 = d1 - vol * np.sqrt(t)
    if call:
        return spot * norm_cdf(d1) - strike * np.exp(-r * t) * norm_cdf(d2)
    return strike * np.exp(-r * t) * norm_cdf(-d2) - spot * norm_cdf(-d1)


def option_path(spot_path_pct, entry_idx, call, vol, step_pct):
    """Premium path from entry to 15:00 for a strike ~1 step in the money (delta ~0.6)."""
    spot = 100 * (1 + spot_path_pct / 100)
    s0 = spot[entry_idx]
    step = max(step_pct, 0.5)
    strike = s0 * (1 - step / 100) if call else s0 * (1 + step / 100)
    idx = np.arange(entry_idx, EXIT_1500 + 1)
    t = (DAYS_TO_EXPIRY - (idx - entry_idx) / 375) / 250
    return bs(spot[idx], strike, t, vol, call)


def simulate(prem, target, stop, be_trigger=None, trail=None):
    """Returns (return %, reason). Entry at ask (+0.5%), exits at bid (-0.5%)."""
    entry = prem[0] * 1.005
    stop_level = -stop
    best = -1e9
    for p in prem[1:]:
        r = (p * 0.995 - entry) / entry * 100
        best = max(best, r)
        if be_trigger is not None and best >= be_trigger:
            stop_level = max(stop_level, 0.0)
        if trail is not None and best >= trail[0]:
            stop_level = max(stop_level, best - trail[1])
        if r >= target:
            return target, "target"
        if r <= stop_level:
            return stop_level, "stop" if stop_level < 0 else "protect"
    r = (prem[-1] * 0.995 - entry) / entry * 100
    return r, "time"


def candidates(paths, breadth, rule):
    """First minute each stock-day meets the rule (10:00..last minute); returns list of trades."""
    out = []
    last = rule["last"]
    for row in paths.itertuples():
        if row.is_index == 1 or not isinstance(row.date, str):
            continue
        if row.date not in breadth.index:
            continue
        brow = breadth.loc[row.date]
        prev_high_pct = (row.prev_high - row.prev_close) / row.prev_close * 100
        prev_low_pct = (row.prev_low - row.prev_close) / row.prev_close * 100
        c, h, l, rv = row.close, row.high, row.low, row.rv
        for t in range(rule["first"], last + 1):
            chg = c[t]
            rvt = rv[t - MIN0]
            if np.isnan(chg) or np.isnan(rvt) or rvt < rule["rv"]:
                continue
            day_high = np.nanmax(h[: t + 1]); day_low = np.nanmin(l[: t + 1])
            minute = f"{(9*60+15+t)//60:02d}:{(9*60+15+t)%60:02d}"
            br = brow.get(minute, np.nan)
            up = chg >= rule["chg"] and chg > prev_high_pct and br >= rule["breadth"] and chg <= rule.get("maxchg", 99)
            dn = chg <= -rule["chg"] and chg < prev_low_pct and br <= 100 - rule["breadth"] and chg >= -rule.get("maxchg", 99)
            if not (up or dn):
                continue
            dist = (day_high - chg) / (100 + day_high) * 100 if up else (chg - day_low) / (100 + day_low) * 100
            if dist > rule["dist"] or dist < rule.get("pull", 0):
                continue
            if rule.get("gapmax") is not None and abs(row.gap_pct) > rule["gapmax"]:
                continue
            out.append(dict(date=row.date, symbol=row.symbol, t=t, call=up, chg=chg, rv=rvt, dist=dist,
                            breadth=br, atr=row.atr20_pct, gap=row.gap_pct, path=c))
            break
    return out


def run(trades, lots, cap, exits, top_by="rv"):
    df = pd.DataFrame(trades)
    if df.empty:
        return df
    # one decision per day: rank by relative volume, keep the top `cap`
    df = df.sort_values(["date", top_by], ascending=[True, False]).groupby("date").head(cap)
    step = dict(zip(lots.symbol, lots.strike_step / lots.spot.replace(0, np.nan) * 100))
    res = []
    for tr in df.itertuples():
        vol = max(0.22, (tr.atr if not np.isnan(tr.atr) else 2.0) / 100 * math.sqrt(250) * 0.8)
        prem = option_path(tr.path, tr.t, tr.call, vol, step.get(tr.symbol, 1.0))
        r, why = simulate(prem, **exits)
        res.append((tr.date, tr.symbol, r, why))
    return pd.DataFrame(res, columns=["date", "symbol", "ret", "why"])


def summary(res, split_date):
    if res is None or len(res) == 0:
        return dict(n=0)
    ins = res[res.date < split_date]; oos = res[res.date >= split_date]
    def wr(x): return (x.ret > 0).mean() * 100 if len(x) else np.nan
    return dict(n=len(res), per_day=len(res) / res.date.nunique(), win=wr(res), win_in=wr(ins), win_out=wr(oos),
                avg=res.ret.mean(), avg_in=ins.ret.mean(), avg_out=oos.ret.mean(),
                target=(res.why == "target").mean() * 100, stop=(res.why == "stop").mean() * 100)


if __name__ == "__main__":
    paths, breadth, lots = load(sys.argv[1])
    dates = sorted(paths.date.unique())
    split = dates[int(len(dates) * 0.6)]
    base = dict(first=60, last=90, chg=2.5, rv=3.0, breadth=65, dist=0.5)
    rows = []
    for chg, rvmin, br, dist, last in itertools.product([2.0, 2.5, 3.0], [2.5, 3.0, 4.0], [55, 65, 75], [0.3, 0.5, 1.0], [60, 90]):
        rule = dict(base, chg=chg, rv=rvmin, breadth=br, dist=dist, last=last)
        tr = candidates(paths, breadth, rule)
        for cap in [2, 4]:
            for name, ex in {"25/18": dict(target=25, stop=18), "15/18": dict(target=15, stop=18),
                             "12/25": dict(target=12, stop=25), "25/18 be12": dict(target=25, stop=18, be_trigger=12),
                             "30/18 trail": dict(target=30, stop=18, trail=(15, 8))}.items():
                s = summary(run(tr, lots, cap, ex), split)
                rows.append(dict(chg=chg, rv=rvmin, breadth=br, dist=dist, last=last, cap=cap, exits=name, **s))
    out = pd.DataFrame(rows)
    out.to_csv("grid_results.csv", index=False)
    good = out[(out.n >= 60)].sort_values("avg_out", ascending=False)
    print(good.head(25).to_string())
