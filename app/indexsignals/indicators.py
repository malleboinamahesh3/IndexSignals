"""Indicators matching Kite / TradingView (the same code the 5-year backtests used).
All functions take numpy arrays and return numpy arrays of the same length."""
import numpy as np
import pandas as pd


def shift(x, k=1):
    out = np.empty(len(x), dtype=float); out[:k] = np.nan; out[k:] = np.asarray(x, float)[:-k]; return out


def cross_up(a, b): return (a > b) & (shift(a) <= shift(b))
def cross_dn(a, b): return (a < b) & (shift(a) >= shift(b))


def sma(x, n): return pd.Series(x).rolling(n).mean().to_numpy()
def rma(x, n): return pd.Series(x).ewm(alpha=1 / n, adjust=False).mean().to_numpy()
def ema(x, n): return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def heikin_ashi(o, h, l, c):
    o, h, l, c = (np.asarray(a, float) for a in (o, h, l, c))
    hc = (o + h + l + c) / 4
    ho = np.empty(len(c)); ho[0] = (o[0] + c[0]) / 2
    for k in range(1, len(c)):
        ho[k] = (ho[k - 1] + hc[k - 1]) / 2
    return ho, np.maximum.reduce([h, ho, hc]), np.minimum.reduce([l, ho, hc]), hc


def rsi(x, n=14):
    d = np.diff(np.asarray(x, float), prepend=np.nan)
    up = pd.Series(np.where(d > 0, d, 0.0)).ewm(alpha=1 / n, adjust=False).mean().to_numpy()
    dn = pd.Series(np.where(d < 0, -d, 0.0)).ewm(alpha=1 / n, adjust=False).mean().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        r = 100 - 100 / (1 + up / dn)
    r[dn == 0] = 100
    return r


def macd(x, fast=12, slow=26, signal=9):
    m = ema(x, fast) - ema(x, slow); s = ema(m, signal)
    return m, s, m - s


def psar(h, l, c, start=0.02, inc=0.02, mx=0.2):
    """TradingView ta.sar. Returns (sar, is_below)."""
    n = len(h); out = np.full(n, np.nan); below = np.zeros(n, bool)
    if n < 3: return out, below
    if c[1] > c[0]: is_below, max_min, result = True, h[1], l[0]
    else: is_below, max_min, result = False, l[1], h[0]
    acc = start
    for k in range(1, n):
        first = k == 1
        result = result + acc * (max_min - result)
        if is_below:
            if result > l[k]:
                first, is_below = True, False; result = max(h[k], max_min); max_min, acc = l[k], start
        else:
            if result < h[k]:
                first, is_below = True, True; result = min(l[k], max_min); max_min, acc = h[k], start
        if not first:
            if is_below:
                if h[k] > max_min: max_min = h[k]; acc = min(acc + inc, mx)
            else:
                if l[k] < max_min: max_min = l[k]; acc = min(acc + inc, mx)
        if is_below:
            result = min(result, l[k - 1]);  result = min(result, l[k - 2]) if k > 1 else result
        else:
            result = max(result, h[k - 1]);  result = max(result, h[k - 2]) if k > 1 else result
        out[k] = result; below[k] = is_below
    return out, below


def atr(h, l, c, n=14):
    pc = shift(c); tr = np.nanmax(np.vstack([h - l, np.abs(h - pc), np.abs(l - pc)]), axis=0)
    return rma(np.nan_to_num(tr), n)


def adx(h, l, c, n=14):
    up = h - shift(h); dn = shift(l) - l
    pdm = np.where((up > dn) & (up > 0), up, 0.0); ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
    trn = rma(np.nan_to_num(atr(h, l, c, 1)), n)
    pdi = 100 * rma(np.nan_to_num(pdm), n) / trn; ndi = 100 * rma(np.nan_to_num(ndm), n) / trn
    dx = 100 * np.abs(pdi - ndi) / np.where(pdi + ndi == 0, np.nan, pdi + ndi)
    return rma(np.nan_to_num(dx), n), pdi, ndi


def supertrend(h, l, c, n=10, mult=3.0):
    """Returns (is_up, line). Line = lower band when up, upper band when down."""
    a = atr(h, l, c, n); hl2 = (h + l) / 2
    ub = hl2 + mult * a; lb = hl2 - mult * a
    fu, fl = ub.copy(), lb.copy(); up = np.ones(len(c), bool)
    for k in range(1, len(c)):
        fu[k] = ub[k] if (ub[k] < fu[k - 1] or c[k - 1] > fu[k - 1]) else fu[k - 1]
        fl[k] = lb[k] if (lb[k] > fl[k - 1] or c[k - 1] < fl[k - 1]) else fl[k - 1]
        up[k] = (not (c[k] < fl[k])) if up[k - 1] else (c[k] > fu[k])
    return up, np.where(up, fl, fu)


def chop(h, l, c, n=14):
    s = pd.Series(np.nan_to_num(atr(h, l, c, 1))).rolling(n).sum().to_numpy()
    rng = pd.Series(h).rolling(n).max().to_numpy() - pd.Series(l).rolling(n).min().to_numpy()
    return 100 * np.log10(s / rng) / np.log10(n)


def bollinger(c, n=20, k=2.0):
    m = sma(c, n); sd = pd.Series(c).rolling(n).std().to_numpy()   # sample std, as in the backtests
    return m + k * sd, m, m - k * sd


def rolling_pct_rank(x, window=300, min_periods=50):
    return pd.Series(x).rolling(window, min_periods=min_periods).rank(pct=True).to_numpy()
