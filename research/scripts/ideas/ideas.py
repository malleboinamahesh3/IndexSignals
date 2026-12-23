"""5-year real-option-price tests of popular intraday ideas (user 23-Dec): liquidity sweep, EMA+FVG, option-premium VWAP,
9-EMA pullback. Index 1-min bars -> 5-min candles; entries 09:30-14:00 (the 14:00 finding), max 3/day, no overlap.
Trade = ATM rounded, ONE step ITM? -> no: ATM (the user's new NIFTY setting), fixed contract, expiry days skipped.
Option minute paths saved; exits scored with evalx (20/30/5 scalp-style and 15/15/5 index-style, + grid)."""
import sys, sqlite3, numpy as np, pandas as pd
sys.path.insert(0, '/home/claude/work/bt5'); sys.path.insert(0, '/home/claude/indexsignals/app')
import realbt as R
from indexsignals import optionmodel as OM
STEP = {'NIFTY': 50, 'SENSEX': 100}
c = sqlite3.connect('/tmp/is22.db')
def bars(sym):
    m = pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{sym}' and ts>='2021-11-20' and ts<'2026-12-12' order by ts", c, parse_dates=['ts']).set_index('ts')
    m['day'] = m.index.strftime('%Y-%m-%d'); return m
def k5(m):
    k = m.resample('5min', label='left', closed='left').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last'}).dropna()
    k['day'] = k.index.strftime('%Y-%m-%d'); k['ema20'] = k.c.ewm(span=20, adjust=False).mean(); k['ema9'] = k.c.ewm(span=9, adjust=False).mean()
    return k
def option_path(sym, day, k, side, atm=True):
    g = R.load_opt(sym)[side].get(day)
    if g is None: return None
    at = g[g.k == k]
    if at.empty: return None
    spot = R_spot[sym].get((day, k))
    if spot is None: return None
    a = round(spot / STEP[sym]) * STEP[sym]; K = a if atm else (a - STEP[sym] if side == 'CALL' else a + STEP[sym])
    o = g[(g.strike == K) & (g.k >= k) & (g.k <= 360)].drop_duplicates('k')
    if len(o) < 5: return None
    return o
R_spot = {}
def run_signals(name, sym, fn, maxday=3):
    m = bars(sym); K5 = k5(m); paths = []
    R_spot[sym] = {(d, int((t.hour * 60 + t.minute) - 555)): v for t, d, v in zip(m.index, m.day, m.c)}
    days = sorted(K5.day.unique()); prev = None
    for d in days:
        dt = pd.Timestamp(d)
        if OM.expiry_weekday(sym, dt) == dt.weekday(): prev = d; continue
        kd = K5[K5.day == d]
        if prev is None or len(kd) < 60: prev = d; continue
        pdh, pdl = K5[K5.day == prev].h.max(), K5[K5.day == prev].l.min()
        n = 0; busy = -1
        for i in range(3, len(kd)):
            t = kd.index[i] + pd.Timedelta(minutes=5); k = t.hour * 60 + t.minute - 555
            if k < 15 or k > 285 or n >= maxday or k <= busy: continue
            s = fn(kd, i, pdh, pdl, sym, d, k)
            if not s: continue
            o = option_path(sym, d, k, 'CALL' if s > 0 else 'PUT')
            if o is None: continue
            paths.append((name, sym, d, k, s, o.k.to_numpy(np.int16), o.high.to_numpy(np.float32), o.low.to_numpy(np.float32), o.close.to_numpy(np.float32)))
            n += 1; busy = k + 30
        prev = d
    return paths
# ---------------------------------------------------------------- the ideas
def sweep_pd(kd, i, pdh, pdl, *a):        # takes out yesterday's high/low, closes back inside -> fade
    r = kd.iloc[i]
    if r.h > pdh * 1.0003 and r.c < pdh and kd.h.iloc[:i].max() <= pdh: return -1
    if r.l < pdl * 0.9997 and r.c > pdl and kd.l.iloc[:i].min() >= pdl: return 1
def sweep_swing(kd, i, *a):               # takes out the last hour's high/low, closes back inside -> fade
    if i < 13: return None
    r = kd.iloc[i]; hi, lo = kd.h.iloc[i - 12:i].max(), kd.l.iloc[i - 12:i].min()
    if r.h > hi and r.c < hi and (r.h - r.c) > 0.6 * (r.h - r.l): return -1
    if r.l < lo and r.c > lo and (r.c - r.l) > 0.6 * (r.h - r.l): return 1
def sweep_or(kd, i, *a):                  # sweeps the opening range (09:15-09:30), closes back inside -> fade
    if i < 4: return None
    hi, lo = kd.h.iloc[:3].max(), kd.l.iloc[:3].min(); r = kd.iloc[i]
    if r.h > hi and r.c < hi and kd.c.iloc[3:i].max() <= hi: return -1
    if r.l < lo and r.c > lo and kd.c.iloc[3:i].min() >= lo: return 1
FVG = {}
def ema_fvg(kd, i, *a):                   # FVG in trend (EMA20 side), then price retraces into the gap and closes back out -> go with trend
    for j in range(max(2, i - 6), i - 1):  # gap formed by candles j-2, j-1, j
        r = kd.iloc[i]
        if kd.l.iloc[j] > kd.h.iloc[j - 2] and kd.c.iloc[j] > kd.ema20.iloc[j]:
            top, bot = kd.l.iloc[j], kd.h.iloc[j - 2]
            if r.l <= top and r.c > top and r.c > r.o and kd.l.iloc[j + 1:i].min() > top: return 1
        if kd.h.iloc[j] < kd.l.iloc[j - 2] and kd.c.iloc[j] < kd.ema20.iloc[j]:
            bot = kd.h.iloc[j]
            if r.h >= bot and r.c < bot and r.c < r.o and kd.h.iloc[j + 1:i].max() < bot: return -1
def ema9_pullback(kd, i, *a):             # the YouTube rules: 9 EMA slopes, candle touches it and closes back on the trend side
    e0, e3 = kd.ema9.iloc[i], kd.ema9.iloc[i - 3]; sl = (e0 - e3) / e0 * 100; r = kd.iloc[i]
    if sl > 0.04 and r.l <= e0 * 1.0005 and r.c > e0 and r.c > r.o: return 1
    if sl < -0.04 and r.h >= e0 * 0.9995 and r.c < e0 and r.c < r.o: return -1
def prem_vwap(kd, i, pdh, pdl, sym, d, k):   # ATM CE premium crosses above its own VWAP (and PE below its VWAP) -> CALL; mirror -> PUT
    out = []
    for side in ('CALL', 'PUT'):
        g = R.load_opt(sym)[side].get(d)
        if g is None: return None
        key = (sym, d, side)
        if key not in FVG:
            sp = R_spot[sym].get((d, 5)); 
            if sp is None: return None
            K = round(sp / STEP[sym]) * STEP[sym]; x = g[g.strike == K].drop_duplicates('k').set_index('k')
            if 'volume' not in x: return None
            FVG[key] = x
        x = FVG[key]
        if k not in x.index or k - 5 not in x.index: return None
        v = x.loc[:k]; vw = (v.close * v.volume).cumsum() / v.volume.cumsum()
        out.append((v.close.iloc[-1] > vw.iloc[-1], x.loc[:k - 5].close.iloc[-1] > vw.loc[:k - 5].iloc[-1]))
    (ce_now, ce_was), (pe_now, pe_was) = out
    if ce_now and not ce_was and not pe_now: return 1
    if pe_now and not pe_was and not ce_now: return -1
if __name__ == '__main__':
    import pickle
    for nm, fn in [(a, b) for a, b in [('sweep_prevday', sweep_pd), ('sweep_swing', sweep_swing), ('sweep_openrange', sweep_or), ('ema_fvg', ema_fvg), ('ema9_pullback', ema9_pullback), ('prem_vwap', prem_vwap)] if len(sys.argv) < 2 or a in sys.argv[1].split(',')]:
        for sym in ('NIFTY', 'SENSEX'):
            P = run_signals(nm, sym, fn); pickle.dump(P, open(f'/home/claude/work/ideas/{nm}_{sym}.pkl', 'wb')); print(nm, sym, len(P), flush=True)
