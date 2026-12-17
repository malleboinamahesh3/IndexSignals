"""Turn-catching signals on 5-min candles, app days 03..17-Dec, NIFTY + SENSEX.
Exit = the user's 10/15/5 rule translated to index points with an ITM option (delta ~0.6, premium ~200 NIFTY / ~240 SENSEX):
  stop -10% ~ index -0.13%; lock +15% ~ +0.19%; then trail in 5% (~0.065%) steps; 15:15 exit.
Real ITM option prices (Dhan) are used for 03..11-Dec in opt_check()."""
import numpy as np, pandas as pd
from common import *
STOP, LOCK, STEP = 0.13, 0.19, 0.065
def sim_index(sym, d, te, s):
    m = B[sym].loc[te:f'{d} 15:15']
    if len(m) < 2: return None
    e = m.c.iloc[0]; best = 0.0; lock = None
    for t, r in m.iloc[1:].iterrows():
        lo = ((r.l - e) if s > 0 else (e - r.h)) / e * 100     # worst point of this minute, signed
        hi = ((r.h - e) if s > 0 else (e - r.l)) / e * 100     # best point of this minute
        if lock is None and lo <= -STOP: return -STOP, t
        if lock is not None and lo <= lock: return lock, t
        best = max(best, hi)
        if best >= LOCK:
            lock = LOCK if best < LOCK + 2 * STEP else LOCK + STEP * np.floor((best - LOCK - STEP) / STEP)
    return (m.c.iloc[-1] - e) / e * 100 * s, m.index[-1]
_K = {}
def K(sym, d):
    if (sym, d) not in _K: _K[sym, d] = k5(sym, d)
    return _K[sym, d]
SIGS = {}
def sig(f): SIGS[f.__name__] = f; return f
def prior_leg(k, i, n=8):   # % move of the last n candles (signed)
    return (k.c.iloc[i] - k.c.iloc[i - n]) / k.c.iloc[i - n] * 100
@sig
def ha_flip(k, i):          # Heikin-Ashi colour flips after >= 3 candles of the other colour
    g = k.hagreen.values
    if g[i] != g[i - 1] and all(g[i - j] == g[i - 1] for j in range(1, 4)): return 1 if g[i] else -1
@sig
def ha_flip_after_leg(k, i):   # ...and the move it reverses was a real leg (>= 0.25% over 40 min)
    s = ha_flip(k, i)
    if s and -s * prior_leg(k, i) >= 0.25: return s
@sig
def ha_flip_small_candles(k, i):   # the user's idea: small candles (indecision) just before the flip, after a leg
    s = ha_flip_after_leg(k, i)
    if s and min(k.body.iloc[i - 1], k.body.iloc[i - 2]) < 0.5 * k.avgbody.iloc[i]: return s
@sig
def ema_cross(k, i):
    a, b = k.ema9.values - k.ema20.values, None
    if a[i] > 0 >= a[i - 1]: return 1
    if a[i] < 0 <= a[i - 1]: return -1
@sig
def sar_flip(k, i):
    if k.sarbull.iloc[i] != k.sarbull.iloc[i - 1]: return 1 if k.sarbull.iloc[i] else -1
@sig
def macd_hist_turn(k, i):   # histogram changes direction for 2 bars after a leg (earliest momentum turn)
    h = k['hist'].values
    if h[i] > h[i - 1] > h[i - 2] and h[i - 2] <= h[i - 3] and h[i] < 0 and prior_leg(k, i) <= -0.25: return 1
    if h[i] < h[i - 1] < h[i - 2] and h[i - 2] >= h[i - 3] and h[i] > 0 and prior_leg(k, i) >= 0.25: return -1
@sig
def rsi_hook(k, i):          # RSI was stretched (<35 / >65) and hooks back
    r = k.rsi.values
    if min(r[i - 3:i]) < 35 and r[i] > r[i - 1] + 3: return 1
    if max(r[i - 3:i]) > 65 and r[i] < r[i - 1] - 3: return -1
@sig
def combo_turn(k, i):        # HA flip after a leg + MACD histogram already turning + close back through EMA9
    s = ha_flip_after_leg(k, i)
    if not s: return None
    h = k['hist'].values
    if s > 0 and h[i] > h[i - 1] and k.c.iloc[i] > k.ema9.iloc[i]: return 1
    if s < 0 and h[i] < h[i - 1] and k.c.iloc[i] < k.ema9.iloc[i]: return -1
@sig
def squeeze_break(k, i):     # >= 2 small candles, then a candle closes outside their range
    sm = [k.body.iloc[i - j] < 0.5 * k.avgbody.iloc[i] for j in (1, 2)]
    if not all(sm): return None
    hi, lo = k.h.iloc[i - 2:i].max(), k.l.iloc[i - 2:i].min()
    if k.c.iloc[i] > hi: return 1
    if k.c.iloc[i] < lo: return -1
def run(name, days=DAYS, first='09:30', last='14:45', gap=2):
    f = SIGS[name]; out = []
    for sym in ('NIFTY', 'SENSEX'):
        for d in days:
            k = K(sym, d); idx = np.where(k.index.strftime('%Y-%m-%d') == d)[0]
            busy_until = None
            for i in idx:
                if i < 30: continue
                tc = k.index[i] + pd.Timedelta(minutes=5)
                hm = tc.strftime('%H:%M')
                if hm < first or hm > last: continue
                if busy_until is not None and tc <= busy_until: continue
                s = f(k, i)
                if not s: continue
                r = sim_index(sym, d, tc, s)
                if r is None: continue
                out.append(dict(sym=sym, day=d, t=hm, side=s, pct=round(r[0], 3), out=r[1].strftime('%H:%M')))
                busy_until = r[1]
    return pd.DataFrame(out)
def summ(T):
    g = T.groupby('day').pct.sum()
    return dict(n=len(T), won=round((T.pct > 0).mean() * 100), avg=round(T.pct.mean(), 3), total=round(T.pct.sum(), 2),
                good_days=f"{(g > 0).sum()}/{len(g)}", no_best=round(g.sum() - g.max(), 2), last4=round(T[T.day >= '2026-12-14'].pct.sum(), 2))
if __name__ == '__main__':
    rows = []
    for n in SIGS:
        T = run(n); T.to_csv(f'sig_{n}.csv', index=False); rows.append(dict(signal=n, **summ(T)))
    pd.set_option('display.width', 200); R = pd.DataFrame(rows).sort_values('total', ascending=False); print(R.to_string(index=False)); R.to_csv('turn_signals.csv', index=False)
