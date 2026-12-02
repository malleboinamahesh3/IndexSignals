"""Fast research on the TradeAlerts study export. Loads everything into numpy matrices."""
import math, re
import numpy as np
import pandas as pd
from scipy.special import ndtr

T0 = 45      # 10:00 column in the 375-minute day
T15 = 345    # 15:00


class Data:
    def __init__(self, folder):
        p = pd.read_csv(f"{folder}/paths.csv", keep_default_na=False)
        def mat(col, n):
            out = np.full((len(p), n), np.nan, dtype=np.float32)
            for i, s in enumerate(p[col].values):
                vals = s.split(";")
                for j, v in enumerate(vals[:n]):
                    if v != "":
                        out[i, j] = float(v)
            return out
        self.C = mat("close_pct", 375); self.H = mat("high_pct", 375); self.L = mat("low_pct", 375)
        self.RV = mat("rv_1000_1100", 61)
        num = lambda c: pd.to_numeric(p[c], errors="coerce").values
        self.date = p.date.values; self.sym = p.symbol.values; self.is_index = p.is_index.values.astype(int) == 1
        self.prev_close = num("prev_close"); self.atr = num("atr20_pct"); self.gap = num("gap_pct")
        self.ph = (num("prev_high") - self.prev_close) / self.prev_close * 100
        self.pl = (num("prev_low") - self.prev_close) / self.prev_close * 100
        b = pd.read_csv(f"{folder}/breadth.csv")
        b["pct"] = b.advancing / b.total.clip(lower=1) * 100
        bp = b.pivot(index="date", columns="minute", values="pct")
        self.breadth = np.full((len(p), 61), np.nan, dtype=np.float32)
        idx = {d: i for i, d in enumerate(bp.index)}
        bv = bp.values
        for i, d in enumerate(self.date):
            if d in idx:
                self.breadth[i] = bv[idx[d]][:61]
        # NIFTY change per date at each minute 10:00..11:00
        nifty = {d: self.C[i, T0:T0 + 61] for i, d in enumerate(self.date) if self.sym[i] == "NIFTY 50"}
        self.nifty = np.array([nifty.get(d, np.full(61, np.nan)) for d in self.date], dtype=np.float32)
        lots = pd.read_csv(f"{folder}/lots.csv")
        steps = dict(zip(lots.symbol, lots.strike_step)); lot = dict(zip(lots.symbol, lots.lot_size))
        self.step_pct = np.array([steps.get(s, np.nan) for s in self.sym]) / self.prev_close * 100
        self.lot = np.array([lot.get(s, np.nan) for s in self.sym])
        self.cumH = np.fmax.accumulate(np.nan_to_num(self.H, nan=-1e9), axis=1)
        self.cumL = np.fmin.accumulate(np.nan_to_num(self.L, nan=1e9), axis=1)
        self.dates = np.array(sorted(set(self.date)))


def bs(spot, strike, t, vol, call, r=0.065):
    t = np.maximum(t, 1e-6)
    sq = vol * np.sqrt(t)
    d1 = (np.log(spot / strike) + (r + vol * vol / 2) * t) / sq
    d2 = d1 - sq
    if call:
        return spot * ndtr(d1) - strike * np.exp(-r * t) * ndtr(d2)
    return strike * np.exp(-r * t) * ndtr(-d2) - spot * ndtr(-d1)


VOL_FACTOR = 0.8
DTE = 12


def premium_path(D, i, t, call, end=T15):
    spot = 100 + D.C[i, t:end + 1].astype(float)
    step = D.step_pct[i]
    step = 1.0 if not np.isfinite(step) else min(max(step, 0.25), 5)
    s0 = spot[0]
    strike = s0 * (1 - step / 100) if call else s0 * (1 + step / 100)
    atr = D.atr[i] if np.isfinite(D.atr[i]) else 2.5
    vol = max(0.22, atr / 100 * math.sqrt(250) * VOL_FACTOR)
    tt = (DTE - np.arange(len(spot)) / 375) / 250
    return bs(spot, strike, tt, vol, call)


def exit_sim(prem, target, stop, be=None, trail=None, hold=None):
    """Return % on premium after 0.5% slippage each way, and reason."""
    entry = prem[0] * 1.005
    r = (prem * 0.995 - entry) / entry * 100
    n = len(r) if hold is None else min(len(r), hold + 1)
    stop_level = -stop; best = -1e9
    for k in range(1, n):
        x = r[k]
        if x > best:
            best = x
        if be is not None and best >= be and stop_level < 0:
            stop_level = 0.0
        if trail is not None and best >= trail[0]:
            stop_level = max(stop_level, best - trail[1])
        if x >= target:
            return target, "target"
        if x <= stop_level:
            return stop_level, ("stop" if stop_level < 0 else "protect")
    return r[n - 1], "time"


def signals(D, rule):
    """For each stock-day: first minute in [first,last] meeting the rule. Returns arrays (row, minute, call, rv)."""
    first, last = rule.get("first", 60), rule.get("last", 90)
    cols = np.arange(first, last + 1)
    c = D.C[:, cols]; rv = D.RV[:, cols - T0]; br = D.breadth[:, cols - T0]
    hi = D.cumH[:, cols]; lo = D.cumL[:, cols]
    chg_min, chg_max = rule.get("chg", 2.5), rule.get("maxchg", 99)
    up = (c >= chg_min) & (c <= chg_max) & (c > D.ph[:, None]) & (br >= rule.get("breadth", 65))
    dn = (c <= -chg_min) & (c >= -chg_max) & (c < D.pl[:, None]) & (br <= 100 - rule.get("breadth", 65))
    if not rule.get("puts", True):
        dn &= False
    dist_up = (hi - c) / (100 + hi) * 100
    dist_dn = (c - lo) / (100 + lo) * 100
    dmax, dmin = rule.get("dist", 0.5), rule.get("pull", 0.0)
    up &= (dist_up <= dmax) & (dist_up >= dmin)
    dn &= (dist_dn <= dmax) & (dist_dn >= dmin)
    ok_rv = rv >= rule.get("rv", 3.0)
    if "rvmax" in rule:
        ok_rv &= rv <= rule["rvmax"]
    up &= ok_rv; dn &= ok_rv
    if "nifty" in rule:  # NIFTY must agree by at least x%
        nf = D.nifty[:, cols - T0]
        up &= nf >= rule["nifty"]; dn &= nf <= -rule["nifty"]
    any_sig = (up | dn) & (~D.is_index)[:, None]
    if "gapmax" in rule:
        any_sig &= (np.abs(D.gap) <= rule["gapmax"])[:, None]
    if "atrmin" in rule:
        any_sig &= (D.atr >= rule["atrmin"])[:, None]
    if "atrmax" in rule:
        any_sig &= (D.atr <= rule["atrmax"])[:, None]
    rows = np.where(any_sig.any(axis=1))[0]
    k = any_sig[rows].argmax(axis=1)
    minute = cols[k]
    call = up[rows, k]
    return pd.DataFrame(dict(row=rows, t=minute, call=call, rv=rv[rows, k], chg=c[rows, k], date=D.date[rows], sym=D.sym[rows]))


def pick(sig, cap, decision=60):
    if len(sig) == 0:
        return sig
    s = sig.copy()
    s["order"] = np.maximum(s.t, decision)
    s = s.sort_values(["date", "order", "rv"], ascending=[True, True, False])
    return s.groupby("date").head(cap)


_cache = {}


def evaluate(D, trades, exits):
    out = []
    for tr in trades.itertuples():
        key = (tr.row, tr.t, tr.call)
        prem = _cache.get(key)
        if prem is None:
            prem = premium_path(D, tr.row, tr.t, tr.call)
            _cache[key] = prem
        if not np.all(np.isfinite(prem)) or prem[0] <= 0:
            continue
        r, why = exit_sim(prem, **exits)
        lot = D.lot[tr.row]; spot = D.prev_close[tr.row] * (1 + D.C[tr.row, tr.t] / 100)
        prem_rs = prem[0] / 100 * spot
        rupees = r / 100 * prem_rs * (lot if np.isfinite(lot) else 0) - 60  # ~Rs 60 brokerage+charges per round trip
        out.append((tr.date, tr.sym, tr.t, tr.call, r, why, rupees))
    return pd.DataFrame(out, columns=["date", "sym", "t", "call", "ret", "why", "rs"])


def stats(res, split):
    if len(res) == 0:
        return dict(n=0)
    def part(x):
        return dict(n=len(x), win=(x.rs > 0).mean() * 100, tgt=(x.why == "target").mean() * 100,
                    stop=(x.why == "stop").mean() * 100, avg=x.ret.mean(), rs=x.rs.sum())
    a = part(res); i = part(res[res.date < split]); o = part(res[res.date >= split])
    days = res.date.nunique()
    return dict(n=a["n"], per_day=a["n"] / max(1, days), win=a["win"], tgt=a["tgt"], stop=a["stop"], avg=a["avg"],
                rs=a["rs"], win_in=i["win"], win_out=o["win"], avg_in=i["avg"], avg_out=o["avg"], rs_out=o["rs"])
