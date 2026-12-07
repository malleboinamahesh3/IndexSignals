"""Shared engine for stock-option swing / BTST research. Option prices are MODELLED (Black-Scholes, monthly
expiry, IV = 20-day realised vol x1.1 clamped 20-90%), ATM strike, 0.75% slippage each side + Rs60 per trade."""
import numpy as np, pandas as pd, math, datetime as dt
from math import erf
Z = np.load('/home/claude/work/swing/bars5.npz', allow_pickle=True)
C5, H5, L5, V5, O = Z['C5'], Z['H5'], Z['L5'], Z['V5'], Z['O']
days = Z['days']; syms = Z['syms']; LOT = Z['lot'].astype(float); STEP = Z['step'].astype(float)
NS, ND, NB = C5.shape
DATES = [pd.Timestamp(int(d) * 1440, unit='m').date() for d in days]
DSTR = np.array([str(d) for d in DATES])
# daily arrays
C = C5[:, :, -1]; H = np.nanmax(H5, 2); L = np.nanmin(L5, 2); V = V5.sum(2)
E = 71                                                   # entry bar: close of 15:10-15:14 bar
C15 = C5[:, :, E]; H15 = np.nanmax(H5[:, :, :E + 1], 2); L15 = np.nanmin(L5[:, :, :E + 1], 2); V15 = V5[:, :, :E + 1].sum(2)
PC = np.full_like(C, np.nan); PC[:, 1:] = C[:, :-1]
def roll(a, n, f):
    s = pd.DataFrame(a.T); return getattr(s.rolling(n, min_periods=int(n * 0.8)), f)().values.T
def prior(a):                                            # value known before day d (uses days < d)
    b = np.full_like(a, np.nan); b[:, 1:] = a[:, :-1]; return b
SMA20, SMA50, SMA200 = prior(roll(C, 20, 'mean')), prior(roll(C, 50, 'mean')), prior(roll(C, 200, 'mean'))
HI20, LO20 = prior(roll(H, 20, 'max')), prior(roll(L, 20, 'min'))
HI55, LO55 = prior(roll(H, 55, 'max')), prior(roll(L, 55, 'min'))
HI250 = prior(roll(H, 250, 'max')); LO250 = prior(roll(L, 250, 'min'))
AVGV = prior(roll(V, 20, 'mean'))
FRAC = np.nanmedian((V15 / np.where(V > 0, V, np.nan)))  # share of volume done by 15:15
R = np.log(C / PC); RV20 = prior(roll(R, 20, 'std')) * math.sqrt(250)
TR = np.fmax(H - L, np.fmax(abs(H - PC), abs(L - PC))); ATR = prior(roll(TR / PC * 100, 14, 'mean'))
CHG15 = (C15 / PC - 1) * 100
BREADTH15 = np.nanmean(CHG15 > 0, 0) * 100               # % of stocks up at 15:15
def ema(a, n):
    return pd.DataFrame(a.T).ewm(span=n, adjust=False).mean().values.T
# --- expiry calendar: last Thursday (to Aug-2025), last Tuesday (from Sep-2025)
def last_wd(y, m, wd):
    d = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
    while d.weekday() != wd: d -= dt.timedelta(days=1)
    return d
EXP = sorted(last_wd(y, m, 3 if (y, m) < (2025, 9) else 1) for y in range(2021, 2028) for m in range(1, 13))
def expiry_for(d, min_days=7):
    for e in EXP:
        if (e - d).days >= min_days: return e
def ncdf(x): return 0.5 * (1 + erf(float(x) / math.sqrt(2)))
def bs(S, K, T, v, call):
    S = float(S); T = max(T, 1e-4); sq = v * math.sqrt(T); d1 = (math.log(S / K) + 0.5 * v * v * T) / sq; d2 = d1 - sq
    return S * ncdf(d1) - K * ncdf(d2) if call else K * ncdf(-d2) - S * ncdf(-d1)
BARMIN = np.arange(NB) * 5 + 5                           # minutes after 09:15 at bar close
def sim(i, d, call, maxdays=1, stop=30, target=None, trail=None, exit_bar=None, j=0, slip=0.75, eb=E, min_exp=7):
    """Option trade on stock i, entered at day d bar eb close. Walks 5-min bars up to maxdays later (time exit at
    exit_bar of the last day, default 15:15). trail = (start%, gap%) ladder-like: once best >= start, stop = best-gap.
    Returns dict or None."""
    S0 = C5[i, d, eb]; st = STEP[i]
    if not np.isfinite(S0) or not np.isfinite(RV20[i, d]) or not np.isfinite(LOT[i]): return None
    K = round(S0 / st) * st + (j * st if call else -j * st)
    ex = expiry_for(DATES[d], min_exp); iv = min(max(RV20[i, d] * 1.1, 0.20), 0.90)
    def T_at(dd, b): return ((dt.datetime.combine(ex, dt.time(15, 30)) - dt.datetime.combine(DATES[dd], dt.time(9, 15)) - dt.timedelta(minutes=int(BARMIN[b]))).total_seconds() / 86400) / 365
    p0 = float(bs(S0, K, T_at(d, eb), iv, call)); 
    if p0 <= 0.05: return None
    entry = p0 * (1 + slip / 100); stp = entry * (1 - stop / 100); best = entry
    last_day = min(d + maxdays, ND - 1)
    if DATES[last_day] > ex: last_day = max(k for k in range(d, ND) if DATES[k] <= ex)
    xb_last = exit_bar if exit_bar is not None else 72
    for dd in range(d, last_day + 1):
        b0 = eb + 1 if dd == d else 0; b1 = xb_last if dd == last_day else NB - 1
        if dd == d and b0 > b1: continue
        for b in range(b0, b1 + 1):
            T = T_at(dd, b)
            hi = H5[i, dd, b] if call else L5[i, dd, b]; lo = L5[i, dd, b] if call else H5[i, dd, b]
            if not np.isfinite(hi): continue
            pw = float(bs(lo, K, T, iv, call)); pb = float(bs(hi, K, T, iv, call))
            if pw * (1 - slip / 100) <= stp:                                   # stop first (pessimistic)
                # gap through stop: fill at worst of stop and bar open approx (use pw)
                fill = min(stp, pw * (1 - slip / 100)) if b == 0 else stp
                return dict(sym=syms[i], date=DSTR[d], call=call, entry=entry, exit=fill, why='stop', days=dd - d, lot=LOT[i])
            if target and pb >= entry * (1 + target / 100):
                return dict(sym=syms[i], date=DSTR[d], call=call, entry=entry, exit=entry * (1 + target / 100), why='target', days=dd - d, lot=LOT[i])
            best = max(best, pb * (1 - slip / 100))
            if trail:
                g = (best / entry - 1) * 100
                for s_, k_ in trail:
                    if g >= s_: stp = max(stp, entry * (1 + k_ / 100))
    pc = float(bs(C5[i, last_day, xb_last], K, T_at(last_day, xb_last), iv, call)) * (1 - slip / 100)
    return dict(sym=syms[i], date=DSTR[d], call=call, entry=entry, exit=max(pc, 0.05), why='time', days=last_day - d, lot=LOT[i])
def run(sig, cap=3, rank=None, **kw):
    """sig: boolean (NS,ND) for calls and/or puts given as (sig_call, sig_put). rank: (NS,ND) score, higher first."""
    sc, sp = sig; out = []
    for d in range(1, ND - 1):
        cand = [(i, True) for i in np.where(sc[:, d])[0]] + ([(i, False) for i in np.where(sp[:, d])[0]] if sp is not None else [])
        if rank is not None: cand.sort(key=lambda x: -rank[x[0], d])
        for i, call in cand[:cap]:
            r = sim(i, d, call, **kw)
            if r: out.append(r)
    df = pd.DataFrame(out)
    if len(df): df['ret'] = (df.exit / df.entry - 1) * 100; df['rs'] = (df.exit - df.entry) * df.lot - 60; df['cost'] = df.entry * df.lot
    return df
SPLIT = '2024-06-01'
def rep(lab, r, f=None):
    if r is None or len(r) == 0: print(f'{lab:48s} none'); return
    i, o = r[r.date < SPLIT], r[r.date >= SPLIT]; yr = r.groupby(r.date.str[:4]).rs.sum()
    s = (f"{lab:48s} n {len(r):5d} win {(r.rs > 0).mean() * 100:5.1f} (old {(i.rs > 0).mean() * 100:4.1f}/new {(o.rs > 0).mean() * 100:4.1f}) "
         f"avg ₹{r.rs.mean():6.0f} (old {i.rs.mean():5.0f}/new {o.rs.mean():5.0f}) ret {r.rs.sum() / r.cost.sum() * 100:5.1f}% yrs+ {(yr > 0).sum()}/{len(yr)} days/trade {r.days.mean():.1f}")
    print(s, flush=True)
    if f: f.write(s + '\n')
