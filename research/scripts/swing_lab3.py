exec(open('swing_edge.py').read().split("ALL = np.isfinite")[0])
f = open('/home/claude/work/swing/lab3.txt', 'w')
CV = np.cumsum(V5, 2)
# usual cumulative volume by bar: 20-day mean of cumulative volume profile
prof = np.nanmedian(CV / np.where(V[:, :, None] > 0, V[:, :, None], np.nan), axis=(0, 1))      # share of day volume by bar
PH, PL, PCc = prior(H), prior(L), PC
br_b = np.nanmean(C5 > PC[:, :, None], 0) * 100                                                   # breadth by bar (ND,NB)
LAD = tuple((s, s - 6) for s in range(10, 200, 10))                                               # R1A trail: +10 -> +4 ...
def intraday(cond_day, level, side, b_first=2, b_last=17, rvmin=2.0, maxn=4, extra=None, **kw):
    """first bar in window whose close is beyond `level` (call: above, put: below) with volume rvmin x usual."""
    out = []
    for d in range(1, ND - 1):
        cands = []
        for i in np.where(cond_day[:, d])[0]:
            lv = level[i, d]
            if not np.isfinite(lv) or not np.isfinite(AVGV[i, d]): continue
            for b in range(b_first, b_last + 1):
                c = C5[i, d, b]
                if (c > lv if side > 0 else c < lv):
                    rv = CV[i, d, b] / (AVGV[i, d] * prof[b])
                    if rv >= rvmin and (extra is None or extra(i, d, b)): cands.append((b, -rv, i))
                    break
        cands.sort()
        for b, _, i in cands[:maxn]:
            r = sim(i, d, side > 0, eb=b, **kw)
            if r: r['bar'] = b; out.append(r)
    df = pd.DataFrame(out)
    if len(df): df['ret'] = (df.exit / df.entry - 1) * 100; df['rs'] = (df.exit - df.entry) * df.lot - 60; df['cost'] = df.entry * df.lot
    return df
INTRA = dict(maxdays=0, stop=22, target=60, trail=LAD, exit_bar=69)       # out 15:00 same day
SW2 = dict(maxdays=2, stop=30, trail=LAD)
# calibration: R1A-like (no NIFTY filter) on 5-min engine
ALLD = np.isfinite(PC)
def r1a_extra(i, d, b):
    ch = (C5[i, d, b] / PC[i, d] - 1) * 100; hi = np.nanmax(H5[i, d, :b + 1])
    return ch >= 2.5 and (hi - C5[i, d, b]) / C5[i, d, b] * 100 <= 0.5 and br_b[d, b] >= 75
rep('CAL R1A-like (no NIFTY) intraday', intraday(ALLD, PH, 1, 3, 17, 4.0, 4, r1a_extra, **INTRA), f)
# watchlist breakouts
setup_up = (prior(C) >= HI20 * 0.97) & (prior(C) > SMA50) & (SMA50 > SMA200)                # yesterday closed within 3% of 20d high, uptrend
setup_dn = (prior(C) <= LO20 * 1.03) & (prior(C) < SMA50) & (SMA50 < SMA200)
level_up = np.fmax(HI20, PH); level_dn = np.fmin(LO20, PL)
for rv in (1.5, 2.5):
    rep(f'WL breakout 20d hi rv{rv} intraday', intraday(setup_up, level_up, 1, 1, 21, rv, 4, **INTRA), f)
    rep(f'WL breakout 20d hi rv{rv} 2-day', intraday(setup_up, level_up, 1, 1, 21, rv, 4, **SW2), f)
    rep(f'WL breakdown 20d lo rv{rv} intraday', intraday(setup_dn, level_dn, -1, 1, 21, rv, 4, **INTRA), f)
nr = nr7 & (prior(C) > SMA50)
rep('NR7 uptrend: break prev high rv2 intraday', intraday(nr, PH, 1, 1, 21, 2.0, 4, **INTRA), f)
rep('NR7 uptrend: break prev high rv2 2-day', intraday(nr, PH, 1, 1, 21, 2.0, 4, **SW2), f)
def strong(i, d, b): return br_b[d, b] >= 60
rep('WL breakout rv2 + breadth60 intraday', intraday(setup_up, level_up, 1, 1, 21, 2.0, 4, strong, **INTRA), f)
