"""Scalping section (paper until real prices prove them). 1-minute candles, NIFTY and SENSEX.

SC1   Trend-day pullback: the day has moved 0.75x its usual range from the open; price dips to the 1-minute EMA20
      and closes back through EMA9 in the trend's direction.             5 yrs (model): 57-59% won, +Rs 74-130/trade
SC2   Trend-day breakout: on such a day, a 1-minute close beyond the last 15 minutes' high (low).   57-58%, +Rs 88-107
SC3   Platform benchmark (Finest 'EMA crossover with RSI'): 1-minute EMA 9/21 cross, RSI below 70 for calls /
      above 30 for puts, +5% target, -20% stop, one trade at a time.     5 yrs (model): ~68% won but -Rs 290-330/trade
SC3M  Same cross with RSI used as momentum: calls only when RSI > 70, puts when RSI < 30.
SC4   Finest-style fade (03-Dec platform trades): buy against a fresh 3-min EMA 9/15 cross, same-day expiry on expiry days,
      stop -10%, ladder trail (was 4/2 until 04-Dec).                    5 yrs (model): ~49-61% won, about -1%/trade
SC5   Finest 'MACD' (published rules, added to the account 04-Dec): 1-min MACD(12,26,9) crosses its signal line.
      -20% stop, ladder trail.                                            5 yrs (model): ~60% won, about -1%/trade
SC6   Finest 'MACD + Supertrend': the same cross, only when Supertrend(10,3) agrees.  5 yrs (model): ~61%, about -1%
SC3T  SC3's entries with the ladder trail instead of the +5% target (05-Dec): which exit earns more on real prices.

EXITS (from 05-Dec, the same for paper alerts and real orders): no fixed target except SC3/SC3M; stop -20% (SC4 -10%);
ladder trail +5->+3, +8->+5, +10->+8, +15->+13, +20->+18, then every +5% locks that level -2%.
"""
import numpy as np
import pandas as pd

from .base import Strategy, Signal, SCALP_LADDER


def _ema(x, n): return pd.Series(x).ewm(span=n, adjust=False).mean().values


def _rsi(c, n=14):
    d = np.diff(c, prepend=c[0])
    up = pd.Series(np.clip(d, 0, None)).ewm(alpha=1 / n, adjust=False).mean()
    dn = pd.Series(np.clip(-d, 0, None)).ewm(alpha=1 / n, adjust=False).mean().replace(0, 1e-9)
    return (100 - 100 / (1 + up / dn)).values


class _Scalp(Strategy):
    abstract = True
    section = "scalp"
    uses_minutes = True
    tiers = {"NIFTY": "paper", "SENSEX": "paper"}
    exits = {"NIFTY": (20, 5, 2), "SENSEX": (20, 5, 2)}     # stop %, ladder step beyond +20% (5), gap (unused with ladder)
    trail_ladder = SCALP_LADDER
    one_at_a_time = True
    first_min, last_min = 21, 345

    def _data(self, f, d, k):
        o, h, l, c, mins = f.minute_data(d)
        if k >= len(c) or k < self.first_min or k > self.last_min: return None
        return o[:k + 1], h[:k + 1], l[:k + 1], c[:k + 1]


class SC1(_Scalp):
    id = "SC1"; name = "Scalp: trend-day pullback"
    source = "Own design; 5 yrs NIFTY 58.5% won +Rs130/trade, SENSEX 56.9% +Rs74 (model)"

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None: return []
        o, h, l, c = x; rng = f.drng[d]
        if not np.isfinite(rng) or rng <= 0: return []
        mv = (c[k] - c[0]) / rng; e9, e20 = _ema(c, 9), _ema(c, 20)
        if mv >= 0.75 and l[k - 1] <= e20[k - 1] and c[k] > e9[k] and c[k - 1] <= e9[k - 1]:
            return [Signal(1, f"trend day up {mv:.2f}x range; 1-min dip to EMA20 and back above EMA9")]
        if mv <= -0.75 and h[k - 1] >= e20[k - 1] and c[k] < e9[k] and c[k - 1] >= e9[k - 1]:
            return [Signal(-1, f"trend day down {abs(mv):.2f}x range; 1-min bounce to EMA20 and back below EMA9")]
        return []


class SC2(_Scalp):
    id = "SC2"; name = "Scalp: trend-day 15-min breakout"
    source = "Own design; 5 yrs NIFTY 57.7% won +Rs88/trade, SENSEX 57.5% +Rs107 (model)"

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None: return []
        o, h, l, c = x; rng = f.drng[d]
        if not np.isfinite(rng) or rng <= 0 or k < 16: return []
        mv = (c[k] - c[0]) / rng
        if mv >= 0.75 and c[k] > h[k - 15:k].max():
            return [Signal(1, f"trend day up {mv:.2f}x range; new 15-minute high")]
        if mv <= -0.75 and c[k] < l[k - 15:k].min():
            return [Signal(-1, f"trend day down {abs(mv):.2f}x range; new 15-minute low")]
        return []


class SC3(_Scalp):
    id = "SC3"; name = "Scalp benchmark: EMA 9/21 cross + RSI filter (platform style)"
    source = "Copy of the Finest 'EMA crossover with RSI' idea; 5 yrs (model): ~68% won, -Rs290-330/trade"
    exits = {"NIFTY": (20, 0, 0), "SENSEX": (20, 0, 0)}
    trail_ladder = None                             # fixed +5% target, no trail (SC3T tests the trail)
    premium_target = 5.0
    first_min = 15
    momentum = False

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None or k < 22: return []
        o, h, l, c = x
        e9, e21 = _ema(c, 9), _ema(c, 21); r = _rsi(c)[k]
        up = e9[k] > e21[k] and e9[k - 1] <= e21[k - 1]
        dn = e9[k] < e21[k] and e9[k - 1] >= e21[k - 1]
        if self.momentum:
            if up and r > 70: return [Signal(1, f"1-min EMA 9 crossed above 21, RSI {r:.0f} > 70 (momentum)")]
            if dn and r < 30: return [Signal(-1, f"1-min EMA 9 crossed below 21, RSI {r:.0f} < 30 (momentum)")]
        else:
            if up and r < 70: return [Signal(1, f"1-min EMA 9 crossed above 21, RSI {r:.0f} below 70")]
            if dn and r > 30: return [Signal(-1, f"1-min EMA 9 crossed below 21, RSI {r:.0f} above 30")]
        return []


class SC3M(SC3):
    id = "SC3M"; name = "Scalp test: EMA 9/21 cross + RSI momentum (>70 CE, <30 PE)"
    source = "Variant of SC3 with RSI used as momentum"
    momentum = True


class SC3T(SC3):
    id = "SC3T"; name = "Scalp test: SC3 entries with the ladder trail (no fixed target)"
    source = "SC3's EMA 9/21 + RSI entries; exit test against SC3's +5% target (from 05-Dec-2026)"
    exits = {"NIFTY": (20, 5, 2), "SENSEX": (20, 5, 2)}
    trail_ladder = SCALP_LADDER
    premium_target = None


class SC4(_Scalp):
    """Finest-style fade, from their 03-Dec trades: buy AGAINST a fresh 3-minute EMA 9/15 cross (calls after a down-cross,
    puts after an up-cross), same-day expiry options on expiry days (ATM/ITM, usually Rs200-320 there), stop -10%,
    tight trail (at +4% stop +2%, every +4% - about the platform's +10 pts start / 5 pts gap on a ~Rs260 option).
    5 yrs (model): no edge - about 49% won and -1% per trade on SENSEX, 61% / -0.8% on NIFTY. Kept on paper because the
    model is weakest for same-day options; live prices decide."""
    id = "SC4"; name = "Scalp test: Finest-style fade (against the 3-min EMA 9/15 cross)"
    source = "Pattern of the Finest platform trades on 03-Dec-2026; 5 yrs (model): ~49-61% won, about -1%/trade"
    exits = {"NIFTY": (10, 5, 2), "SENSEX": (10, 5, 2)}     # stop -10%, ladder trail
    next_week_on_expiry = False
    first_min = 15

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None or (k + 1) % 3 != 0 or k < 50: return []
        o, h, l, c = x
        c3 = c[2::3]                                           # 3-minute closes (candle closes at this minute)
        if len(c3) < 17: return []
        s = np.sign(_ema(c3, 9) - _ema(c3, 15))
        if s[-1] > 0 and s[-2] <= 0:
            return [Signal(-1, "fade: 3-min EMA 9 crossed ABOVE 15 - buying a PUT against it (Finest-style)")]
        if s[-1] < 0 and s[-2] >= 0:
            return [Signal(1, "fade: 3-min EMA 9 crossed BELOW 15 - buying a CALL against it (Finest-style)")]
        return []


def _supertrend(h, l, c, n=10, m=3.0):
    """Supertrend direction (+1 / -1) per candle, ATR as Wilder's RMA (TradingView default)."""
    pc = np.r_[c[0], c[:-1]]; tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    atr = pd.Series(tr).ewm(alpha=1 / n, adjust=False).mean().values
    hl = (h + l) / 2; ub = hl + m * atr; lb = hl - m * atr; fu = ub.copy(); fl = lb.copy(); d = np.ones(len(c))
    for i in range(1, len(c)):
        fu[i] = ub[i] if (ub[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
        fl[i] = lb[i] if (lb[i] > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
        d[i] = 1 if c[i] > fu[i - 1] else (-1 if c[i] < fl[i - 1] else d[i - 1])
    return d


class SC5(_Scalp):
    """Finest 'MACD' strategy as they publish it: MACD(12,26,9) line crosses the signal line -> CALL (up) / PUT (down),
    one trade at a time, 09:15-15:00. Timeframe not published; 1-minute like SC3. Exits: -20% stop, ladder trail.
    5 yrs (model, research/scripts/macd_study.py): 1-min ~60-62% won, about -1% per trade, follow or fade."""
    id = "SC5"; name = "Scalp test: Finest MACD (1-min MACD 12/26/9 cross)"
    source = "Finest 'MACD' strategy (published rules, 04-Dec-2026); 5 yrs (model): ~60% won, about -1%/trade"
    first_min = 40                                  # MACD needs ~35 candles of today's data
    use_st = False

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None: return []
        o, h, l, c = x
        m = _ema(c, 12) - _ema(c, 26); s = np.sign(m - _ema(m, 9))
        if s[-1] == 0 or s[-1] == s[-2]: return []
        if self.use_st:
            st = _supertrend(h, l, c)[-1]
            if st != s[-1]: return []
        tag = " and Supertrend(10,3) agrees" if self.use_st else ""
        if s[-1] > 0: return [Signal(1, f"1-min MACD crossed ABOVE its signal line{tag}")]
        return [Signal(-1, f"1-min MACD crossed BELOW its signal line{tag}")]


class SC6(SC5):
    id = "SC6"; name = "Scalp test: Finest MACD + Supertrend (1-min)"
    source = "Finest 'MACD + Supertrend' strategy (published rules, 04-Dec-2026); 5 yrs (model): ~61% won, about -1%/trade"
    use_st = True
