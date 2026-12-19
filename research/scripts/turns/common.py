import sqlite3, numpy as np, pandas as pd
DB = '/tmp/is18.db'
DAYS = ['2026-12-03','2026-12-04','2026-12-07','2026-12-08','2026-12-09','2026-12-10','2026-12-11','2026-12-14','2026-12-15','2026-12-16','2026-12-17','2026-12-18']
c = sqlite3.connect(DB)
B = {s: pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{s}' and ts>='2026-11-25' order by ts", c, parse_dates=['ts']).set_index('ts') for s in ('NIFTY','SENSEX')}
def k5(sym, upto_day):
    m = B[sym].loc[:f'{upto_day} 15:30']
    k = m.resample('5min', label='left', closed='left').agg({'o':'first','h':'max','l':'min','c':'last'}).dropna()
    k['ema9'] = k.c.ewm(span=9, adjust=False).mean(); k['ema20'] = k.c.ewm(span=20, adjust=False).mean()
    hc = (k.o+k.h+k.l+k.c)/4; ho = np.zeros(len(k)); ho[0] = (k.o.iloc[0]+k.c.iloc[0])/2
    for i in range(1, len(k)): ho[i] = (ho[i-1]+hc.iloc[i-1])/2
    k['hao'], k['hac'] = ho, hc.values; k['hah'] = np.maximum(k.h, np.maximum(k.hao, k.hac)); k['hal'] = np.minimum(k.l, np.minimum(k.hao, k.hac))
    k['hagreen'] = k.hac > k.hao
    e12, e26 = k.c.ewm(span=12, adjust=False).mean(), k.c.ewm(span=26, adjust=False).mean(); k['macd'] = e12-e26; k['sig'] = k.macd.ewm(span=9, adjust=False).mean(); k['hist'] = k.macd-k.sig
    d = k.c.diff(); up = d.clip(lower=0).ewm(alpha=1/14, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean(); k['rsi'] = 100-100/(1+up/dn)
    # parabolic SAR 0.02/0.2
    sar = np.zeros(len(k)); bull = True; af = .02; ep = k.h.iloc[0]; sar[0] = k.l.iloc[0]; H, L = k.h.values, k.l.values; trend = np.zeros(len(k), bool)
    for i in range(1, len(k)):
        s = sar[i-1] + af*(ep-sar[i-1])
        if bull:
            s = min(s, L[i-1], L[i-2] if i > 1 else L[i-1])
            if L[i] < s: bull, s, ep, af = False, ep, L[i], .02
            elif H[i] > ep: ep, af = H[i], min(af+.02, .2)
        else:
            s = max(s, H[i-1], H[i-2] if i > 1 else H[i-1])
            if H[i] > s: bull, s, ep, af = True, ep, H[i], .02
            elif L[i] < ep: ep, af = L[i], min(af+.02, .2)
        sar[i] = s; trend[i] = bull
    k['sar'], k['sarbull'] = sar, trend
    k['body'] = (k.hac-k.hao).abs(); k['avgbody'] = k.body.rolling(12).mean().shift(1)
    return k
def zigzag(k, pct):
    """swing points on 5-min closes: a reversal of >= pct% from the last extreme."""
    piv = []; c = k.c.values; t = k.index; ext_i = 0; dirn = 0
    for i in range(1, len(c)):
        if dirn >= 0:
            if c[i] > c[ext_i] or dirn == 0 and c[i] > c[ext_i]: ext_i = i if c[i] > c[ext_i] else ext_i
            if (c[ext_i]-c[i])/c[ext_i]*100 >= pct and (dirn == 1 or dirn == 0): piv.append((t[ext_i], 'top', c[ext_i])); dirn = -1; ext_i = i; continue
        if dirn <= 0:
            if c[i] < c[ext_i]: ext_i = i
            if (c[i]-c[ext_i])/c[ext_i]*100 >= pct and dirn in (-1, 0): piv.append((t[ext_i], 'bottom', c[ext_i])); dirn = 1; ext_i = i
    return piv
