import pickle, itertools, sys, numpy as np, pandas as pd
import study2 as s

D = pickle.load(open(sys.argv[1], "rb"))
dates = D.dates
SPLIT = dates[int(len(dates) * 0.6)]

EXITS = {
    "25/18": dict(target=25, stop=18),
    "15/18": dict(target=15, stop=18),
    "12/25": dict(target=12, stop=25),
    "10/30": dict(target=10, stop=30),
    "20/15": dict(target=20, stop=15),
    "40/20": dict(target=40, stop=20),
    "25/18 be12": dict(target=25, stop=18, be=12),
    "30/18 trail15-8": dict(target=30, stop=18, trail=(15, 8)),
    "25/18 by13:00": dict(target=25, stop=18, close_col=225),
    "15/20 by13:00": dict(target=15, stop=20, close_col=225),
}


def fast_exit(r, target, stop, be=None, trail=None, close_col=None, t=None):
    n = len(r)
    if close_col is not None:
        n = max(2, min(n, close_col - t + 1))
    r = r[:n]
    rr = r[1:]
    cm = np.maximum.accumulate(rr)
    stop_level = np.full(len(rr), -float(stop))
    if be is not None:
        stop_level = np.where(cm >= be, np.maximum(stop_level, 0.0), stop_level)
    if trail is not None:
        stop_level = np.where(cm >= trail[0], np.maximum(stop_level, cm - trail[1]), stop_level)
    # a stop level set by this minute's high applies from the next minute
    stop_level = np.concatenate([[-float(stop)], stop_level[:-1]])
    hit_t = np.flatnonzero(rr >= target)
    hit_s = np.flatnonzero(rr <= stop_level)
    kt = hit_t[0] if len(hit_t) else 10**9
    ks = hit_s[0] if len(hit_s) else 10**9
    if kt == 10**9 and ks == 10**9:
        return rr[-1], "time"
    if kt <= ks:
        return float(target), "target"
    lvl = stop_level[ks]
    return float(lvl), ("stop" if lvl < 0 else "protect")


cache = {}


def outcome(row, t, call):
    key = (row, t, call)
    if key not in cache:
        prem = s.premium_path(D, row, t, call)
        if not np.all(np.isfinite(prem)) or prem[0] <= 0:
            cache[key] = None
        else:
            entry = prem[0] * 1.005
            r = (prem * 0.995 - entry) / entry * 100
            spot = D.prev_close[row] * (1 + D.C[row, t] / 100)
            lot = D.lot[row] if np.isfinite(D.lot[row]) else 0
            prem_rs = prem[0] / 100 * spot * lot
            res = {}
            for name, ex in EXITS.items():
                ret, why = fast_exit(r, t=t, **ex)
                res[name] = (ret, why, ret / 100 * prem_rs - 60)
            cache[key] = res
    return cache[key]


def evaluate(trades, exit_name):
    rows = []
    for tr in trades.itertuples():
        o = outcome(tr.row, tr.t, tr.call)
        if o is None:
            continue
        ret, why, rs = o[exit_name]
        rows.append((tr.date, tr.sym, ret, why, rs))
    return pd.DataFrame(rows, columns=["date", "sym", "ret", "why", "rs"])


if __name__ == "__main__":
    out = []
    grid = list(itertools.product([2.0, 2.5, 3.0], [2.5, 3.0, 4.0, 5.0], [55, 65, 75], [0.3, 0.5, 1.0], [60, 75, 90], [None, 0.3]))
    for n_rule, (chg, rv, br, dist, last, nifty) in enumerate(grid):
        rule = dict(first=60, last=last, chg=chg, rv=rv, breadth=br, dist=dist)
        if nifty is not None:
            rule["nifty"] = nifty
        sig = s.signals(D, rule)
        for cap in [2, 4]:
            picked = s.pick(sig, cap)
            for ex in EXITS:
                st = s.stats(evaluate(picked, ex), SPLIT)
                out.append(dict(chg=chg, rv=rv, breadth=br, dist=dist, last=last, nifty=nifty or 0, cap=cap, exit=ex, **st))
        if n_rule % 50 == 0:
            print(n_rule, len(grid), len(cache), flush=True)
    pd.DataFrame(out).to_csv(sys.argv[2], index=False)
    print("split", SPLIT)
