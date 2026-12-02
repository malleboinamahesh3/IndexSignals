"""Backtester: replays a strategy on stored 1-minute history with exactly the live rules.

For every day and every closed candle it calls the strategy's entries(); a trade is then followed minute by
minute: the strategy's own exit, an index stop/target if the signal gave one, the premium stop and step
trail, and the 15:15 time exit - whichever comes first. Option prices are modelled (optionmodel.py)."""
import numpy as np
import pandas as pd

from . import optionmodel as OM


class Pos:
    def __init__(self, direction, k0, i0, sig):
        self.direction, self.k0, self.i0, self.sig = direction, k0, i0, sig


def _index_exit(f, d, k0, k_end, sig):
    o, h, l, c, mins = f.minute_data(d)
    k_end = min(k_end, len(c) - 1)
    s = sig.direction
    a = b = 10 ** 9
    if sig.index_stop is not None:
        seg = (c if sig.stop_on_close else (l if s > 0 else h))[k0 + 1:k_end + 1]
        hit = np.flatnonzero(seg < sig.index_stop) if (s > 0 and sig.stop_on_close) else (
            np.flatnonzero(seg <= sig.index_stop) if s > 0 else (np.flatnonzero(seg > sig.index_stop) if sig.stop_on_close else np.flatnonzero(seg >= sig.index_stop)))
        if len(hit): a = k0 + 1 + hit[0]
    if sig.index_target is not None:
        seg = (h if s > 0 else l)[k0 + 1:k_end + 1]
        hit = np.flatnonzero(seg >= sig.index_target) if s > 0 else np.flatnonzero(seg <= sig.index_target)
        if len(hit): b = k0 + 1 + hit[0]
    if min(a, b) < 10 ** 9:
        return min(a, b), ("index stop" if a <= b else "index target")
    return k_end, None


def attach_breadth(f):
    """History of F&O breadth (from the stock files) for strategies that use it."""
    from . import stockdata
    try:
        B = stockdata.breadth_history()
    except Exception:
        B = {}
    dn = [int(pd.Timestamp(x).value // 60_000_000_000 // 1440) for x in f.days]
    f.breadth = lambda d, k: (float(B[dn[d]][k]) if dn[d] in B and k < len(B[dn[d]]) else None)


def run(strategy, f, start_day=21, end_day=None, w=0.5, volm=1.05, slip=0.003, cost=60, strike_mode="ITM"):
    sym = f.sym
    if sym not in strategy.indices:
        return pd.DataFrame()
    stop, step, gap = strategy.exit_rule(sym)
    if strategy.id == "IX" and not hasattr(f, "breadth"):
        attach_breadth(f)
    rows = []
    bars_by_day = pd.Series(np.arange(len(f.c))).groupby(f.day).apply(list).to_dict()
    nd = len(f.days) if end_day is None else end_day
    for d in range(start_day, nd):
        if not np.isfinite(f.drng[d]): continue
        o, h, l, c, mins = f.minute_data(d)
        if len(c) < 360: continue
        day = pd.Timestamp(f.days[d])
        vix = f.vix0[d] if np.isfinite(f.vix0[d]) else 15.0
        busy = {1: -1, -1: -1}
        idx = bars_by_day.get(d, [])
        events = []
        if strategy.uses_minutes:
            if getattr(strategy, "uses_option_prices", False):
                mk = strategy.mark_k
                # detection of the +50% move uses the study's marking model (full time decay); live uses real prices
                ce, ks = OM.premium_path(sym, day, mk, c[mk:361], vix, True, "ATM", False, 1.0, volm)
                pe, _ = OM.premium_path(sym, day, mk, c[mk:361], vix, False, "ATM", False, 1.0, volm, strike=ks)
                f.option_marks = {}
            for k in range(1, 346):
                if getattr(strategy, "uses_option_prices", False):
                    if k <= strategy.mark_k: continue
                    f.option_marks = {d: {"CE": (ks, ce[0], ce[k - mk]), "PE": (ks, pe[0], pe[k - mk])}}
                for sig in strategy.minute_entries(f, d, k):
                    events.append((k, None, sig))
                    if (max(busy.values()) if strategy.one_at_a_time else busy[sig.direction]) < k:
                        busy[sig.direction] = _trade(strategy, f, d, k, None, sig, idx, rows, day, vix, stop, step, gap, w, volm, slip, cost, strike_mode)
        else:
            for i in idx:
                k = f.kclose[i]
                if k < strategy.first_k or k > strategy.last_k: continue
                for sig in strategy.entries(f, i):
                    if busy[sig.direction] >= k: continue
                    busy[sig.direction] = _trade(strategy, f, d, k, i, sig, idx, rows, day, vix, stop, step, gap, w, volm, slip, cost, strike_mode)
    return pd.DataFrame(rows, columns=["strategy", "index", "date", "d", "entry_k", "direction", "label", "exit_k", "why",
                                       "ret", "rs", "premium", "expiry_day"])


def _trade(strategy, f, d, k, i, sig, idx, rows, day, vix_open, stop, step, gap, w, volm, slip, cost, strike_mode):
    sym = f.sym
    kx, why = strategy.exit_k, "15:15"
    if i is not None:
        for j in idx:
            if j <= i: continue
            if f.kclose[j] > strategy.exit_k: break
            if strategy.exit_now(f, j, Pos(sig.direction, k, i, sig)):
                kx, why = f.kclose[j], "strategy exit"; break
    ke, w2 = _index_exit(f, d, k, kx, sig)
    if w2: kx, why = ke, w2
    o, h, l, c, mins = f.minute_data(d)
    gapplay = getattr(strategy, "uses_option_prices", False)
    vx = f.vix_at(d, k, vix_open)
    prem, strike = OM.premium_path(sym, day, k, c[k:kx + 1], vx, sig.direction > 0, "ATM" if gapplay else strike_mode,
                                   not gapplay, w, volm)
    if len(prem) < 2 or prem[0] <= 1:
        return k
    entry = prem[0] * (1 + slip)
    r = (prem * (1 - slip) - entry) / entry * 100
    ret, kexit = r[-1], kx
    te = OM.trail_exit(r, stop, step, gap)
    tgt = getattr(strategy, "premium_target", None)
    if tgt is not None:
        hit = np.flatnonzero(r[1:] >= tgt)
        if len(hit) and (te is None or hit[0] + 1 <= te[1]):
            te = (float(tgt), int(hit[0] + 1), "target")
    if te is not None:
        ret, kexit, why = te[0], k + te[1], "premium " + te[2]
    rs = ret / 100 * prem[0] * OM.LOT[sym] - cost
    exp = OM.expiry_weekday(sym, day) == day.weekday()
    rows.append((strategy.id, sym, str(day.date()), d, k, sig.direction, sig.label, kexit, why, ret, rs, prem[0], exp))
    return kexit


def summary(t, nd, split_frac=0.6):
    if len(t) == 0: return {"trades": 0}
    split = int(nd * split_frac)
    a, b = t[t.d < split], t[t.d >= split]
    yr = t.groupby(t.date.str[:4]).rs.sum()
    return {"trades": len(t), "per_day": len(t) / nd, "win%": (t.rs > 0).mean() * 100,
            "win% first 60%": (a.rs > 0).mean() * 100 if len(a) else np.nan, "win% last 40%": (b.rs > 0).mean() * 100 if len(b) else np.nan,
            "avg Rs": t.rs.mean(), "total Rs": t.rs.sum(), "profitable years": f"{int((yr > 0).sum())}/{len(yr)}"}
