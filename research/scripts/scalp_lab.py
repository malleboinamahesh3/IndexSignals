"""Scalp lab: public / book intraday rules turned into exact signals and tested on 5 years of NIFTY & SENSEX minutes.
Same option model as the other studies (ATM, nearest weekly expiry, next week on expiry day), costs included.
Exits compared:  ladder = -20% stop + scalp ladder trail (+5->3, +8->5, +10->8, +15->13, +20->18, ...)
                 tgt5   = +5% target / -20% stop (SC3 style)
Run:  RESEARCH_DATA=<folder with F_live.pkl> python research/scripts/scalp_lab.py [name ...]"""
import os, sys, pickle
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM
from indexsignals.strategies.base import trail_level, SCALP_LADDER
SP = os.environ.get('RESEARCH_DATA', 'research_data')
F = pickle.load(open(f'{SP}/F_live.pkl', 'rb'))
FIRST, LAST, EOD = 15, 330, 360          # entries 09:30 - 14:45, square-off 15:15


# ------------------------------------------------------------------ indicators
def ema(x, n): return pd.Series(x).ewm(span=n, adjust=False).mean().values
def sma(x, n): return pd.Series(x).rolling(n, min_periods=n).mean().values
def rma(x, n): return pd.Series(x).ewm(alpha=1 / n, adjust=False).mean().values


def rsi(c, n):
    d = np.diff(c, prepend=c[0]); up = rma(np.clip(d, 0, None), n); dn = rma(np.clip(-d, 0, None), n)
    return 100 - 100 / (1 + up / np.where(dn == 0, 1e-9, dn))


def adx(h, l, c, n=14):
    pc = np.r_[c[0], c[:-1]]; tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    up = h - np.r_[h[0], h[:-1]]; dn = np.r_[l[0], l[:-1]] - l
    pdm = np.where((up > dn) & (up > 0), up, 0.0); ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr = rma(tr, n); pdi = 100 * rma(pdm, n) / atr; ndi = 100 * rma(ndm, n) / atr
    dx = 100 * abs(pdi - ndi) / np.where(pdi + ndi == 0, 1e-9, pdi + ndi)
    return rma(dx, n), pdi, ndi


def supertrend(h, l, c, n=10, m=3.0):
    pc = np.r_[c[0], c[:-1]]; tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc))); atr = rma(tr, n)
    hl = (h + l) / 2; ub = hl + m * atr; lb = hl - m * atr; fu = ub.copy(); fl = lb.copy(); d = np.ones(len(c))
    for i in range(1, len(c)):
        fu[i] = ub[i] if (ub[i] < fu[i-1] or c[i-1] > fu[i-1]) else fu[i-1]
        fl[i] = lb[i] if (lb[i] > fl[i-1] or c[i-1] < fl[i-1]) else fl[i-1]
        d[i] = 1 if c[i] > fu[i-1] else (-1 if c[i] < fl[i-1] else d[i-1])
    return d


# ------------------------------------------------------------------ data: per index, continuous N-minute bars + 1-min days
class Data:
    def __init__(self, sym):
        self.sym = sym; f = F[sym]; self.f = f; self.days = []; self.m = {}
        for d in range(len(f.days)):
            o, h, l, c, _ = f.minute_data(d)
            if len(c) >= 361: self.days.append(d); self.m[d] = (o[:375], h[:375], l[:375], c[:375])
        self._tf = {}

    def bars(self, tf):
        """continuous tf-minute bars: arrays o,h,l,c and own[(day, close_minute)]"""
        if tf in self._tf: return self._tf[tf]
        O, H, L, C, own = [], [], [], [], []
        for d in self.days:
            o, h, l, c = self.m[d]; n = len(c) // tf
            for j in range(n):
                s = slice(j * tf, (j + 1) * tf)
                O.append(o[s][0]); H.append(h[s].max()); L.append(l[s].min()); C.append(c[s][-1]); own.append((d, (j + 1) * tf - 1))
        r = tuple(map(np.array, (O, H, L, C))) + (own,); self._tf[tf] = r; return r


def vwap_day(h, l, c):
    tp = (h + l + c) / 3; return np.cumsum(tp) / np.arange(1, len(tp) + 1)      # index has no volume: price average


# ------------------------------------------------------------------ signals: return {day: [(minute, dir, why)]}
def add(ev, d, k, s): ev.setdefault(d, []).append((int(k), int(s)))


def first_break(D, d, k0, k1, level, up):
    """first minute in (k0, k1] whose high > level (up) / low < level (down); None if none"""
    o, h, l, c = D.m[d]; k1 = min(k1, len(c) - 1)
    for m in range(k0 + 1, k1 + 1):
        if (up and h[m] > level) or (not up and l[m] < level): return m
    return None


def sig_5ema(D, tf_sell=5, tf_buy=15, keep=3):
    """Power of Stocks 5 EMA: alert candle entirely above (below) the 5 EMA; trade when a later candle breaks its low (high)
    within `keep` candles; a newer qualifying candle replaces the alert. PUT on tf_sell, CALL on tf_buy."""
    ev = {}
    for tf, side in ((tf_sell, -1), (tf_buy, 1)):
        O, H, L, C, own = D.bars(tf); e = ema(C, 5); alert = None
        for i in range(1, len(C)):
            d, k = own[i]
            if alert is not None and own[alert][0] == d and i - alert <= keep:
                lvl = L[alert] if side < 0 else H[alert]
                broke = (L[i] < lvl) if side < 0 else (H[i] > lvl)
                if broke:
                    m = first_break(D, d, k - tf, k, lvl, side > 0)
                    if m is not None: add(ev, d, m, side)
                    alert = None; continue
            else:
                alert = None
            if (side < 0 and L[i] > e[i]) or (side > 0 and H[i] < e[i]): alert = i
    return ev


def sig_holy_grail(D, tf=5, adx_min=30):
    """Raschke/Connors: ADX(14) > adx_min and rising, EMA20 sloping with the trend, bar touches EMA20 -> buy above its high
    (sell below its low) within the next 2 bars."""
    O, H, L, C, own = D.bars(tf); e = ema(C, 20); a, pdi, ndi = adx(H, L, C); ev = {}
    for i in range(2, len(C) - 2):
        if not (a[i] > adx_min and a[i] > a[i-1]): continue
        d, k = own[i]
        if e[i] > e[i-1] and pdi[i] > ndi[i] and L[i] <= e[i] < C[i]:
            m = first_break(D, d, k, k + 2 * tf, H[i], True)
            if m is not None: add(ev, d, m, 1)
        if e[i] < e[i-1] and ndi[i] > pdi[i] and H[i] >= e[i] > C[i]:
            m = first_break(D, d, k, k + 2 * tf, L[i], False)
            if m is not None: add(ev, d, m, -1)
    return ev


def sig_rsi2(D, tf=5, lo=10, hi=90, trend=50):
    """Connors RSI(2): with the trend (close vs EMA50 on the same bars), buy a call when RSI(2) < lo, a put when > hi."""
    O, H, L, C, own = D.bars(tf); r = rsi(C, 2); e = ema(C, trend); ev = {}
    for i in range(trend, len(C)):
        d, k = own[i]
        if C[i] > e[i] and r[i] < lo: add(ev, d, k, 1)
        if C[i] < e[i] and r[i] > hi: add(ev, d, k, -1)
    return ev


def sig_vwap_bounce(D, hold=30):
    """1-min: price has stayed on one side of the day's VWAP for `hold` minutes, dips to touch it and closes back -> with trend."""
    ev = {}
    for d in D.days:
        o, h, l, c = D.m[d]; v = vwap_day(h, l, c)
        above = c > v
        for k in range(max(hold + 1, FIRST), LAST + 1):
            if above[k-hold:k].all() and l[k] <= v[k] < c[k]: add(ev, d, k, 1)
            if (~above[k-hold:k]).all() and h[k] >= v[k] > c[k]: add(ev, d, k, -1)
    return ev


def sig_orb(D, rng_min=15, tf=5, last=105):
    """Opening range (first rng_min minutes) breakout on a tf-minute close, first break each side, before 09:15+last."""
    ev = {}
    for d in D.days:
        o, h, l, c = D.m[d]; hi, lo = h[:rng_min].max(), l[:rng_min].min(); done = set()
        for k in range(rng_min + tf - 1, last, tf):
            if c[k] > hi and 1 not in done: add(ev, d, k, 1); done.add(1)
            if c[k] < lo and -1 not in done: add(ev, d, k, -1); done.add(-1)
    return ev


def sig_squeeze(D, tf=5, look=50):
    """Bollinger(20,2) band width at its lowest of `look` bars within the last 3 bars, then a close outside the band."""
    O, H, L, C, own = D.bars(tf); m = sma(C, 20); sd = pd.Series(C).rolling(20).std().values
    up, dn = m + 2 * sd, m - 2 * sd; w = (up - dn) / m; wmin = pd.Series(w).rolling(look).min().values; ev = {}
    for i in range(look + 3, len(C)):
        if not np.any(w[i-3:i] <= wmin[i-3:i] + 1e-12): continue
        d, k = own[i]
        if C[i] > up[i] and C[i-1] <= up[i-1]: add(ev, d, k, 1)
        if C[i] < dn[i] and C[i-1] >= dn[i-1]: add(ev, d, k, -1)
    return ev


def sig_st_vwap(D, tf=3):
    """Supertrend(10,3) flip on tf-minute bars, only when price is on the same side of the day's VWAP."""
    O, H, L, C, own = D.bars(tf); st = supertrend(H, L, C); ev = {}; vw = {}
    for i in range(1, len(C)):
        if st[i] == st[i-1]: continue
        d, k = own[i]
        if d not in vw: o, h, l, c = D.m[d]; vw[d] = vwap_day(h, l, c)
        if (st[i] > 0 and C[i] > vw[d][k]) or (st[i] < 0 and C[i] < vw[d][k]): add(ev, d, k, int(st[i]))
    return ev


def sig_inside_bar(D, tf=5):
    """Inside bar (within the previous bar's range) in a trend (EMA20 slope); trade the break of the mother bar, next 2 bars."""
    O, H, L, C, own = D.bars(tf); e = ema(C, 20); ev = {}
    for i in range(21, len(C) - 2):
        if not (H[i] < H[i-1] and L[i] > L[i-1]): continue
        d, k = own[i]
        if own[i-1][0] != d: continue
        if e[i] > e[i-3] and C[i] > e[i]:
            m = first_break(D, d, k, k + 2 * tf, H[i-1], True)
            if m is not None: add(ev, d, m, 1)
        if e[i] < e[i-3] and C[i] < e[i]:
            m = first_break(D, d, k, k + 2 * tf, L[i-1], False)
            if m is not None: add(ev, d, m, -1)
    return ev


def sig_sc3(D, vwap_filter=False, htf=0):
    """SC3 (live winner): 1-min EMA 9/21 cross, RSI(14) < 70 calls / > 30 puts. Options: same side of VWAP; htf-minute EMA20
    slope must agree."""
    ev = {}
    if htf:
        O, H, L, C, own = D.bars(htf); e = ema(C, 20); slope = {}
        for i in range(1, len(C)): slope[own[i]] = np.sign(e[i] - e[i-1])
    for d in D.days:
        o, h, l, c = D.m[d]; e9, e21 = ema(c, 9), ema(c, 21); r = rsi(c, 14); v = vwap_day(h, l, c) if vwap_filter else None
        s_htf = 0
        for k in range(22, LAST + 1):
            if htf and (d, k - 1) in slope: s_htf = slope[(d, k - 1)]                   # last CLOSED higher-tf candle
            up = e9[k] > e21[k] and e9[k-1] <= e21[k-1]; dn = e9[k] < e21[k] and e9[k-1] >= e21[k-1]
            for s, ok in ((1, up and r[k] < 70), (-1, dn and r[k] > 30)):
                if not ok: continue
                if vwap_filter and ((s > 0) != (c[k] > v[k])): continue
                if htf and s_htf != s: continue
                add(ev, d, k, s)
    return ev


SIGNALS = {
    "5EMA (PoS: PUT 5m / CALL 15m)": lambda D: sig_5ema(D),
    "5EMA both sides 5m": lambda D: sig_5ema(D, 5, 5),
    "Holy Grail 5m ADX>30": lambda D: sig_holy_grail(D),
    "Holy Grail 3m ADX>25": lambda D: sig_holy_grail(D, 3, 25),
    "RSI(2) 5m with EMA50 trend": lambda D: sig_rsi2(D),
    "RSI(2) 3m 5/95 with trend": lambda D: sig_rsi2(D, 3, 5, 95),
    "VWAP bounce 1m (30 min one side)": lambda D: sig_vwap_bounce(D),
    "ORB 15-min, 5m close": lambda D: sig_orb(D),
    "Bollinger squeeze breakout 5m": lambda D: sig_squeeze(D),
    "Supertrend 3m + VWAP side": lambda D: sig_st_vwap(D),
    "Inside bar breakout 5m with trend": lambda D: sig_inside_bar(D),
    "SC3 baseline": lambda D: sig_sc3(D),
    "SC3 + VWAP side": lambda D: sig_sc3(D, True),
    "SC3 + 15m EMA20 slope": lambda D: sig_sc3(D, False, 15),
    "SC3 + VWAP + 15m slope": lambda D: sig_sc3(D, True, 15),
}


# ------------------------------------------------------------------ trades
def exit_path(prem, kind):
    e = prem[0] * 1.003; best = -1e9
    for j in range(1, len(prem)):
        v = (prem[j] * 0.997 - e) / e * 100
        if kind == "tgt5":
            if v >= 5: return 5.0, j
            if v <= -20: return v, j
        else:
            best = max(best, v); lv = trail_level(best, 20, 5, 2, SCALP_LADDER) if best > -1e8 else -20
            if v <= lv and j > 1: return v, j
            if v <= -20: return v, j
    return (prem[-1] * 0.997 - e) / e * 100, len(prem) - 1


def run(D, ev, kind):
    f = D.f; rows = []
    for d in sorted(ev):
        if d < 30: continue
        o, h, l, c = D.m[d]; day = pd.Timestamp(f.days[d]); busy = -1
        vx = f.vix_at(d, 15, f.vix0[d] if np.isfinite(f.vix0[d]) else 15)
        for k, s in sorted(ev[d]):
            if k < FIRST or k > LAST or k <= busy: continue
            prem, _ = OM.premium_path(D.sym, day, k + 1, c[k + 1:EOD + 1], vx, s > 0, "ATM", True, 0.5, 1.05)
            if len(prem) < 3: continue
            pct, j = exit_path(prem, kind); busy = k + 1 + j
            rows.append((d, day.year, pct, pct / 100 * prem[0] * 1.003 * OM.LOT[D.sym] - 60, j))
    return pd.DataFrame(rows, columns=["d", "yr", "pct", "rs", "mins"])


def report(lab, r, nd):
    if len(r) < 30: return f"{lab:46s} {len(r)} trades"
    sp = int(nd * 0.6); i, o = r[r.d < sp], r[r.d >= sp]
    yrs = r.groupby("yr").rs.mean(); good = int((yrs > 0).sum())
    return (f"{lab:46s} {len(r)/(nd-30):4.2f}/day hold {r.mins.median():3.0f}m win {(r.rs>0).mean()*100:5.1f}% "
            f"(old {(i.rs>0).mean()*100:4.1f}/new {(o.rs>0).mean()*100:4.1f}) Rs/lot {r.rs.mean():5.0f} "
            f"(old {i.rs.mean():5.0f}/new {o.rs.mean():5.0f}) avg {r.pct.mean():+5.2f}% yrs+ {good}/{len(yrs)}")


# ------------------------------------------------------------------ round 2: combinations of the round-1 winners
def _vwap_ok(D, ev):
    out = {}
    for d, lst in ev.items():
        o, h, l, c = D.m[d]; v = vwap_day(h, l, c)
        for k, s in lst:
            if (s > 0) == (c[k] > v[k]): out.setdefault(d, []).append((k, s))
    return out


def _confirm(D, ev, n=1):
    """enter only if the NEXT n 1-min candles close in the trade's direction (price already turning)"""
    out = {}
    for d, lst in ev.items():
        o, h, l, c = D.m[d]
        for k, s in lst:
            if k + n < len(c) and all((c[k + j] - c[k + j - 1]) * s > 0 for j in range(1, n + 1)):
                out.setdefault(d, []).append((k + n, s))
    return out


SIGNALS.update({
    "R2: RSI(2) 5m trend + VWAP side": lambda D: _vwap_ok(D, sig_rsi2(D)),
    "R2: RSI(2) 3m 5/95 + VWAP side": lambda D: _vwap_ok(D, sig_rsi2(D, 3, 5, 95)),
    "R2: RSI(2) 5m trend + 1m turn": lambda D: _confirm(D, sig_rsi2(D)),
    "R2: RSI(2) 5m 5/95 trend": lambda D: sig_rsi2(D, 5, 5, 95),
    "R2: Inside bar 5m + VWAP side": lambda D: _vwap_ok(D, sig_inside_bar(D)),
    "R2: SC3 + VWAP + 1m turn": lambda D: _confirm(D, sig_sc3(D, True)),
})



# ------------------------------------------------------------------ round 3: same filters, buying WITH the short move
def sig_rsi2_mom(D, tf=3, lo=5, hi=95, trend=50):
    """Momentum twin of the RSI(2) dip: in an up-trend buy a CALL when RSI(2) > hi (strength), PUT when < lo in a down-trend."""
    O, H, L, C, own = D.bars(tf); r = rsi(C, 2); e = ema(C, trend); ev = {}
    for i in range(trend, len(C)):
        d, k = own[i]
        if C[i] > e[i] and r[i] > hi: add(ev, d, k, 1)
        if C[i] < e[i] and r[i] < lo: add(ev, d, k, -1)
    return ev


def sig_rsi2_against(D, tf=3, lo=5, hi=95, trend=50):
    """Counter-trend: in an up-trend buy a PUT when RSI(2) > hi (fade strength) - pure 'against the trend'."""
    O, H, L, C, own = D.bars(tf); r = rsi(C, 2); e = ema(C, trend); ev = {}
    for i in range(trend, len(C)):
        d, k = own[i]
        if C[i] > e[i] and r[i] > hi: add(ev, d, k, -1)
        if C[i] < e[i] and r[i] < lo: add(ev, d, k, 1)
    return ev


def sig_breakout_new_high(D, tf=3, look=20, trend=50):
    """Momentum: 3-min close at a new 20-bar high in an up-trend (EMA50) -> CALL; mirror -> PUT."""
    O, H, L, C, own = D.bars(tf); e = ema(C, trend); ev = {}
    for i in range(max(look, trend), len(C)):
        d, k = own[i]
        if C[i] > e[i] and C[i] > H[i-look:i].max(): add(ev, d, k, 1)
        if C[i] < e[i] and C[i] < L[i-look:i].min(): add(ev, d, k, -1)
    return ev


SIGNALS.update({
    "R3 PULLBACK: RSI2 dip in trend + VWAP": lambda D: _vwap_ok(D, sig_rsi2(D, 3, 5, 95)),
    "R3 MOMENTUM: RSI2 strength in trend + VWAP": lambda D: _vwap_ok(D, sig_rsi2_mom(D)),
    "R3 MOMENTUM: new 20-bar high in trend + VWAP": lambda D: _vwap_ok(D, sig_breakout_new_high(D)),
    "R3 AGAINST: fade RSI2 strength vs trend": lambda D: sig_rsi2_against(D),
})



# ------------------------------------------------------------------ round 4: SC4 with the bigger-trend filter (Finest pattern)
def sig_sc4(D, trend_filter=False):
    """SC4: fade a fresh 3-min EMA 9/15 cross. trend_filter: only when the fade direction = 3-min EMA50 trend and VWAP side
    (= buy the short dip inside the bigger trend)."""
    O, H, L, C, own = D.bars(3); s = np.sign(ema(C, 9) - ema(C, 15)); e = ema(C, 50); ev = {}; vw = {}
    for i in range(51, len(C)):
        if s[i] == s[i-1] or s[i] == 0: continue
        d, k = own[i]; fade = -int(s[i])
        if trend_filter:
            if d not in vw: o, h, l, c = D.m[d]; vw[d] = vwap_day(h, l, c)
            if (fade > 0) != (C[i] > e[i]) or (fade > 0) != (C[i] > vw[d][k]): continue
        add(ev, d, k, fade)
    return ev


SIGNALS.update({"R4 SC4 as is (fade 3m cross)": lambda D: sig_sc4(D),
                "R4 SC4T: fade only with trend + VWAP": lambda D: sig_sc4(D, True)})


if __name__ == "__main__":
    only = sys.argv[1:] or list(SIGNALS)
    for sym in ("NIFTY", "SENSEX"):
        D = Data(sym); nd = len(D.f.days)
        for name in only:
            ev = SIGNALS[name](D)
            for kind in ("tgt5", "ladder"):
                print(report(f"{sym[:6]} {name[:32]:32s} {kind}", run(D, ev, kind), nd), flush=True)
