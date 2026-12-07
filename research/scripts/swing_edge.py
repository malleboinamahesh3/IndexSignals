exec(open('swing_lib.py').read())
import warnings; warnings.filterwarnings('ignore')
nxt = lambda a, k: np.concatenate([a[:, k:], np.full((NS, k), np.nan)], 1)
O1 = nxt(O, 1); C1 = nxt(C, 1); C3 = nxt(C, 3); C5d = nxt(C, 5)
H1 = nxt(H, 1); L1 = nxt(L, 1)
H3 = np.fmax(np.fmax(nxt(H, 1), nxt(H, 2)), nxt(H, 3)); L3 = np.fmin(np.fmin(nxt(L, 1), nxt(L, 2)), nxt(L, 3))
near_hi = (H15 - C15) / C15 * 100 <= 0.5; near_lo = (C15 - L15) / C15 * 100 <= 0.5
rvol = V15 / (AVGV * FRAC)
def rsi(n):
    d = np.diff(C, axis=1, prepend=np.nan); u = np.where(d > 0, d, 0); w = np.where(d < 0, -d, 0)
    au = pd.DataFrame(u.T).ewm(alpha=1 / n, adjust=False).mean().values.T; aw = pd.DataFrame(w.T).ewm(alpha=1 / n, adjust=False).mean().values.T
    return 100 - 100 / (1 + au / np.maximum(aw, 1e-9))
# RSI2 computed with today's 15:15 price instead of close: approximate using close (small look-ahead of 15 min) -> use prior RSI & today's chg
RSI2p = prior(rsi(2)); RSI14p = prior(rsi(14))
EMA20p = prior(ema(C, 20))
nr7 = prior(((H - L) <= roll(H - L, 7, 'min')).astype(float)) == 1
def stats(lab, m, side=1):
    m = m & np.isfinite(C1) & np.isfinite(ATR)
    n = m.sum()
    if n < 30: print(f'{lab:46s} n {n}'); return
    a = ATR[m] / 100
    on = side * (O1[m] / C15[m] - 1); d1 = side * (C1[m] / C15[m] - 1); d3 = side * (C3[m] / C15[m] - 1)
    # touched +1 ATR (favourable) within 3 days before -0.7 ATR? approx using extremes (order unknown) -> report both
    fav3 = (side * ((H3 if side > 0 else L3)[m] / C15[m] - 1)) >= a; adv3 = (side * ((L3 if side > 0 else H3)[m] / C15[m] - 1)) <= -0.7 * a
    old = np.array([d < SPLIT for d in np.broadcast_to(DSTR, m.shape)[m]])
    print(f'{lab:46s} n {n:5d} gap>0 {np.mean(on > 0) * 100:4.1f}% avg gap {np.mean(on) * 100:+.2f}% | d1>0 {np.mean(d1 > 0) * 100:4.1f}% avg {np.mean(d1) * 100:+.2f}% | d3>0 {np.nanmean(d3 > 0) * 100:4.1f}% avg {np.nanmean(d3) * 100:+.2f}% (old {np.nanmean(d3[old]) * 100:+.2f} new {np.nanmean(d3[~old]) * 100:+.2f}) | +1ATR in3d {fav3.mean() * 100:4.1f}% -0.7ATR {adv3.mean() * 100:4.1f}% ATR {np.mean(a) * 100:.1f}', flush=True)
ALL = np.isfinite(C15) & np.isfinite(PC)
stats('BASE all stock-days long', ALL)
stats('BASE all stock-days short', ALL, -1)
stats('BTST up3 rv2.5 nearHi >20dHi >SMA50', (CHG15 >= 3) & near_hi & (rvol >= 2.5) & (C15 > HI20) & (C15 > SMA50))
stats('BTST dn3 rv2.5 nearLo <20dLo <SMA50', (CHG15 <= -3) & near_lo & (rvol >= 2.5) & (C15 < LO20) & (C15 < SMA50), -1)
stats('BTST up2 nearHi (no vol)', (CHG15 >= 2) & near_hi)
stats('Close at day high up1-3 breadth>=60', (CHG15 >= 1) & (CHG15 < 3) & near_hi & (BREADTH15 >= 60)[None, :])
stats('55d breakout + vol1.5', (C15 > HI55) & (rvol >= 1.5))
stats('55d breakdown + vol1.5', (C15 < LO55) & (rvol >= 1.5), -1)
stats('52w high breakout + vol1.5', (C15 > HI250) & (rvol >= 1.5))
stats('52w high breakout + vol2.5 + up3', (C15 > HI250) & (rvol >= 2.5) & (CHG15 >= 3))
stats('RSI2<10 & >SMA200 (Connors)', (RSI2p < 10) & (C15 > SMA200) & (CHG15 < 0))
stats('RSI2<5 & >SMA200 & >SMA50', (RSI2p < 5) & (C15 > SMA200) & (C15 > SMA50) & (CHG15 < 0))
stats('RSI2>95 & <SMA200 short', (RSI2p > 95) & (C15 < SMA200) & (CHG15 > 0), -1)
stats('Pullback to EMA20 in uptrend, green day', (C15 > SMA50) & (SMA50 > SMA200) & (prior(L) <= EMA20p * 1.005) & (CHG15 > 0.5))
stats('NR7 + uptrend (next day long)', nr7 & (C15 > SMA50))
stats('Gap up 2%+ held, close>open, vol2', ((O / PC - 1) * 100 >= 2) & (C15 > O) & (rvol >= 2) & near_hi)
stats('Gap dn 2%+ held, close<open, vol2', ((O / PC - 1) * 100 <= -2) & (C15 < O) & (rvol >= 2) & near_lo, -1)
stats('Down 3%+ on vol, >SMA200 (fade long)', (CHG15 <= -3) & (rvol >= 2) & (C15 > SMA200))
stats('Up 3%+ on vol, <SMA200 (fade short)', (CHG15 >= 3) & (rvol >= 2) & (C15 < SMA200), -1)
stats('3 down days in uptrend (>SMA50,>SMA200)', (prior(C) < prior(PC)) & (prior(prior(C)) < prior(prior(PC))) & (C15 < PC) & (C15 > SMA50) & (SMA50 > SMA200))
