"""Scalping section (paper until real prices prove them). 1-minute candles, NIFTY and SENSEX.

SC1   Trend-day pullback: the day has moved 0.75x its usual range from the open; price dips to the 1-minute EMA20
      and closes back through EMA9 in the trend's direction.             5 yrs (model): 57-59% won, +Rs 74-130/trade
SC2   Trend-day breakout: on such a day, a 1-minute close beyond the last 15 minutes' high (low).   57-58%, +Rs 88-107
SC3   Platform benchmark (Finest 'EMA crossover with RSI'): 1-minute EMA 9/21 cross, RSI below 70 for calls /
      above 30 for puts, +5% target, -20% stop, one trade at a time.     5 yrs (model): ~68% won but -Rs 290-330/trade
      Options (settings.json "strategies" -> "SC3"): "momentum": true = RSI as momentum (calls only when RSI > 70, puts < 30;
      was SC3M). SC3T (ladder exit) removed 13-Dec: live SC3V follows your own scalp exit settings.
SC4   Finest-style fade (03-Dec platform trades): buy against a fresh 3-min EMA 9/15 cross, same-day expiry on expiry days,
      stop -10%, ladder trail (was 4/2 until 04-Dec).                    5 yrs (model): ~49-61% won, about -1%/trade
SC5   Finest 'MACD' (published rules, added to the account 04-Dec): 1-min MACD(12,26,9) crosses its signal line.
      -20% stop, ladder trail.                                            5 yrs (model): ~60% won, about -1%/trade
      Option "use_st": true = only when Supertrend(10,3) agrees (was SC6, Finest 'MACD + Supertrend').
SC3V  SC3 only on the matching side of the day's VWAP (calls above, puts below).  5 yrs (model): +1-2 pts won, Rs40-50 less loss.
      SC4 option "trend_filter": true = only when the fade = the bigger trend (3-min EMA50 side) and the VWAP side, no entries
      after 13:45 (was SC4T, the Finest pattern in full).
      13-Dec: duplicates SC3M, SC3T, SC4T, SC6 removed - their rules live on as these options (default off).
SC7   Trend dip (Connors RSI(2), Finest pattern): 3-min close above EMA50 and above VWAP with RSI(2) < 5 -> CALL (mirror PUT);
      only when today's range so far >= half the 10-day average (05-Dec session study: 69-72% won, ~break-even in model).
      SC3V/SC7/SC7M/SC8 (and SC4 with trend_filter): no new entries after 13:45; SC3V also skips while VIX is falling (since 09:20).
      5 yrs (model, research/scripts/scalp_lab.py): 71-75% won (+5% target) / 66-69% (ladder), best of 25 rules tested.
SC7M  Momentum twin of SC7: same trend + VWAP filter, RSI(2) > 95 -> CALL (buy strength).   71% / 62-63%, more trades.
      13-Dec: SC3 merged into SC3V (option "vwap_filter": false = plain SC3) and SC7 into SC7M (option "dip_entries": true).
EX1   EXPIRY-DAY gamma burst (07-Dec, designed on 5 yrs of REAL same-day option prices): on the index's expiry day,
      after 11:00, the first 20-min move of >= 0.5% -> buy the SAME-DAY ATM option that way; stop -50%, target +100%,
      else 15:15. Real prices: NIFTY 33 trades 45% won +Rs504/trade, SENSEX 23 trades 65% won +Rs1,285 (both halves +).
      13-Dec: EX1T merged into EX1 - option "use_ladder": true = EX1T's exit below.
EX1T  (now EX1 option) Same entry, stop -40% + the scalp ladder x3 (+15->+9, +24->+15, +30->+24, +45->+39, +60->+54, then +15 steps):
      higher win rate (SENSEX 70% / +Rs696).  Small samples (one trade on ~1 in 8 expiry days) - paper first.
SC9   (14-Dec) Prior-day breakout: 5-min close through yesterday's high/low/close, buy the break of that candle; index stop
      = the candle's other end, target = next prior-day level (else 2x risk). Paper - see the class.
SC10  (17-Dec) RSI Turn: 5-min RSI(14) stretched <35 / >65 then hooks back > 3 pts; own exits 20/30/5. Paper.
SC8   Inside-bar breakout in trend: 5-min inside bar, EMA20 sloping with the trend, VWAP side; buy the mother bar's break
      within 2 bars.                                                       5 yrs (model): 70-71% / 64%, ~2.4 a day.

EXITS (from 05-Dec, the same for paper alerts and real orders): no fixed target except SC3V (+5%); stop -20% (SC4 -10%);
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
    id = "SC1"; name = "Trend-Day Pullback"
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
    id = "SC2"; name = "Trend-Day Breakout"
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


class _EmaRsi(_Scalp):
    """EMA 9/21 cross + RSI (the old SC3 rules). Only SC3V uses it now."""
    abstract = True
    first_min = 15
    momentum = False                                # option: RSI as momentum (> 70 calls, < 30 puts) - was SC3M
    params = ("momentum",)
    exits = {"NIFTY": (20, 0, 0), "SENSEX": (20, 0, 0)}     # own exit (paper / live exits off): -20% stop, +5% target
    trail_ladder = None
    premium_target = 5.0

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


class SC4(_Scalp):
    """Finest-style fade, from their 03-Dec trades: buy AGAINST a fresh 3-minute EMA 9/15 cross (calls after a down-cross,
    puts after an up-cross), same-day expiry options on expiry days (ATM/ITM, usually Rs200-320 there), stop -10%,
    tight trail (at +4% stop +2%, every +4% - about the platform's +10 pts start / 5 pts gap on a ~Rs260 option).
    5 yrs (model): no edge - about 49% won and -1% per trade on SENSEX, 61% / -0.8% on NIFTY. Kept on paper because the
    model is weakest for same-day options; live prices decide."""
    id = "SC4"; name = "EMA Cross Fade"
    source = "Pattern of the Finest platform trades on 03-Dec-2026; 5 yrs (model): ~49-61% won, about -1%/trade"
    exits = {"NIFTY": (10, 5, 2), "SENSEX": (10, 5, 2)}     # stop -10%, ladder trail
    next_week_on_expiry = False
    first_min = 15
    trend_filter = False      # option: fade only with the bigger trend (3-min EMA50) + VWAP side, none after 13:45 - was SC4T
    params = ("trend_filter",)

    def minute_entries(self, f, d, k):
        sig = self._fade(f, d, k)
        if not sig or not self.trend_filter: return sig
        if k > LAST_ENTRY: return []
        H, L, C, _ = _bars_hist(f, d, k, 3)
        if len(C) < 60: return []
        e50 = _ema(C, 50)[-1]
        o, h, l, c, _ = f.minute_data(d); v = _vwap(h[:k + 1], l[:k + 1], c[:k + 1])[-1]
        return [x for x in sig if (x.direction > 0) == (C[-1] > e50) == (c[k] > v)]

    def _fade(self, f, d, k):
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
    id = "SC5"; name = "MACD Cross"
    source = "Finest 'MACD' strategy (published rules, 04-Dec-2026); 5 yrs (model): ~60% won, about -1%/trade"
    first_min = 40                                  # MACD needs ~35 candles of today's data
    use_st = False                                  # option: only when Supertrend(10,3) agrees - was SC6
    params = ("use_st",)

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


# ---------------------------------------------------------------------------------------------- 05-Dec: Finest-pattern scalps
_HIST = {}


def _vwap(h, l, c):
    """the day's VWAP from prices (index has no volume): running average of the typical price"""
    tp = (h + l + c) / 3
    return np.cumsum(tp) / np.arange(1, len(tp) + 1)


def _bars_hist(f, d, k, tf, days=1):
    """tf-minute H, L, C: the previous `days` sessions (cached) + today's COMPLETED candles up to minute k."""
    H, L, C = [], [], []
    for dd in range(max(0, d - days), d):
        key = (getattr(f, "sym", ""), str(f.days[dd]), tf)
        if key not in _HIST:
            o, h, l, c, _ = f.minute_data(dd); n = len(c) // tf
            _HIST[key] = ([h[j * tf:(j + 1) * tf].max() for j in range(n)], [l[j * tf:(j + 1) * tf].min() for j in range(n)],
                          [c[(j + 1) * tf - 1] for j in range(n)])
            if len(_HIST) > 200: _HIST.pop(next(iter(_HIST)))
        a, b, cc = _HIST[key]; H += a; L += b; C += cc
    o, h, l, c, _ = f.minute_data(d); n = (k + 1) // tf
    for j in range(n):
        H.append(h[j * tf:(j + 1) * tf].max()); L.append(l[j * tf:(j + 1) * tf].min()); C.append(c[(j + 1) * tf - 1])
    return np.array(H, float), np.array(L, float), np.array(C, float), n


_RNG = {}


def _avg_range(f, d, n=10):
    """average full-day range (high-low) of the previous n sessions (cached per day)"""
    key = (getattr(f, "sym", ""), str(f.days[d]), n)
    if key not in _RNG:
        rs = []
        for dd in range(max(0, d - n), d):
            o, h, l, c, _ = f.minute_data(dd)
            if len(h): rs.append(float(h.max() - l.min()))
        _RNG[key] = float(np.mean(rs)) if rs else None
        if len(_RNG) > 100: _RNG.pop(next(iter(_RNG)))
    return _RNG[key]


_PRIOR = {}


def prior_levels(f, d):
    """Yesterday's high, low, close and the floor pivots P, R1, S1 for day d (cached): [(name, level), ...]"""
    key = (getattr(f, "sym", ""), str(f.days[d]))
    if key not in _PRIOR:
        out = []
        if d >= 1:
            o, h, l, c, _ = f.minute_data(d - 1)
            if len(c):
                H, L, C = float(h.max()), float(l.min()), float(c[-1]); P = (H + L + C) / 3
                out = [("yesterday's high", H), ("yesterday's low", L), ("yesterday's close", C),
                       ("pivot P", P), ("pivot R1", 2 * P - L), ("pivot S1", 2 * P - H)]
        _PRIOR[key] = out
        if len(_PRIOR) > 50: _PRIOR.pop(next(iter(_PRIOR)))
    return _PRIOR[key]


class _LevelFilter:
    """14-Dec level filter (SC3V, SC7M): a CALL with yesterday's high/low/close or a pivot (P, R1, S1) less than level_pct %
    ABOVE the entry (a PUT: that close BELOW) is buying into a wall. Study, app days 07..14-Dec, 90 live-scalp alerts, your
    exits: kept alerts +Rs111 avg, the skipped ones -Rs275 avg (SC3V -279, SC7M -285). Not for SC8 (breakouts fire AT levels
    by design - its skipped SENSEX trades were big winners).
    level_filter: "on" (default since 17-Dec) = skip it; "watch" = alert as usual, marked 'level ahead'; "off"."""
    level_filter = "on"      # 17-Dec: ON (user OK). Watch mode 15..17-Dec: 10 labelled alerts, 2 won, -Rs5,565 (17-Dec 6/6 lost)
    level_pct = 0.1

    def _levels_check(self, f, d, k, sigs):
        if not sigs or self.level_filter not in ("watch", "on"): return sigs
        o, h, l, c, _ = f.minute_data(d); px = float(c[k]); out = []
        for sg in sigs:
            hit = None
            for nm, v in prior_levels(f, d):
                dist = ((v - px) if sg.direction > 0 else (px - v)) / px * 100
                if 0 <= dist <= self.level_pct and (hit is None or dist < hit[2]): hit = (nm, v, dist)
            if hit is None: out.append(sg); continue
            if self.level_filter == "on": continue
            nm, v, dist = hit
            sg.reason += f" · ⚠ level ahead: {nm} {v:,.1f} is {dist:.2f}% {'above' if sg.direction > 0 else 'below'} (level filter would skip)"
            sg.extra["level_ahead"] = f"{nm} {v:,.1f}"
            out.append(sg)
        return out


LAST_ENTRY = 269          # 13:44 - session study: entries after 13:45 win 6-8 pts less (too little time before 15:15)


class SC3V(_LevelFilter, _EmaRsi):
    """13-Dec: the single EMA-cross scalp (SC3 merged in). 1-min EMA 9/21 cross + RSI, only on the day's VWAP side, not while
    VIX is falling since 09:20, no entries after 13:45. Options: "vwap_filter": false = plain SC3 (no VWAP / VIX / 13:45
    rules); "momentum": true = RSI as momentum (was SC3M). (13-Dec: SC3T's ladder option removed - live uses your scalp exits.)"""
    id = "SC3V"; name = "VWAP EMA Cross"
    source = "SC3 filtered by the day's VWAP side, VIX not falling, no entries after 13:45; 5 yrs (model): +2-4 pts won vs SC3"
    vwap_filter = True
    params = ("vwap_filter", "momentum", "level_filter", "level_pct")

    @property
    def last_min(self):
        return LAST_ENTRY if self.vwap_filter else 345

    def minute_entries(self, f, d, k):
        return self._levels_check(f, d, k, self._vwap_entries(f, d, k))

    def _vwap_entries(self, f, d, k):
        sig = super().minute_entries(f, d, k)
        if not sig or not self.vwap_filter: return sig
        o, h, l, c, _ = f.minute_data(d); v = _vwap(h[:k + 1], l[:k + 1], c[:k + 1])[-1]
        v0, vk = f.vix_at(d, 5, None), f.vix_at(d, k, None)
        if v0 is not None and vk is not None and vk - v0 <= -0.3: return []      # VIX falling since 09:20: skip
        return [x for x in sig if (x.direction > 0) == (c[k] > v)]


class _RsiTrend(_Scalp):
    """Trend dip, Finest pattern with Connors' RSI(2): the bigger trend (3-min EMA50) and the day's VWAP agree, and the last
    3-min candles dipped hard against it (RSI(2) < 5 in an up-trend) -> buy WITH the trend at the cheaper moment."""
    abstract = True
    first_min = 15
    last_min = LAST_ENTRY
    momentum_entries = True   # buy strength: RSI(2) > 95 in an up-trend / < 5 in a down-trend (SC7M)
    dip_entries = False       # buy the dip: RSI(2) < 5 in an up-trend / > 95 in a down-trend (was SC7)
    min_range = 0.5           # dip entries only: today's range so far >= half the 10-day average range (quiet days = noise)
    max_prior_move = 0.3      # 14-Dec: momentum entries only - skip if the index already moved > this % our way in the last
                              # 30 min (late entry at the end of a leg). App days 07..14-Dec: kept 32 -> Rs331 avg, 5/6 good days
                              # vs all 46 -> Rs194, 3/6; skipped 13 -> -Rs2,031. 0 = off.

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None or (k + 1) % 3 != 0: return []
        dip_ok = self.dip_entries
        if dip_ok and self.min_range:
            ar = _avg_range(f, d); o_, h_, l_, c_ = x
            if ar and (h_.max() - l_.min()) < self.min_range * ar: dip_ok = False
        if not (self.momentum_entries or dip_ok): return []
        H, L, C, n = _bars_hist(f, d, k, 3)
        if len(C) < 60 or n < 1: return []
        e50 = _ema(C, 50)[-1]; r = _rsi(C, 2)[-1]
        o, h, l, c = x; v = _vwap(h, l, c)[-1]; px = C[-1]
        up, dn = px > e50 and px > v, px < e50 and px < v
        mom_ok = self.momentum_entries
        if mom_ok and self.max_prior_move and len(c) >= 2:
            ref = c[-30] if len(c) >= 30 else c[0]
            mv = (c[-1] - ref) / ref * 100            # + = index went up in the last 30 min
            if (up and r > 95 and mv > self.max_prior_move) or (dn and r < 5 and -mv > self.max_prior_move):
                mom_ok = False                        # the move is already done - don't buy its end
        if mom_ok:
            if up and r > 95: return [Signal(1, f"up-trend (3-min EMA50 {e50:,.0f}, above VWAP) and RSI(2) {r:.1f} > 95: buying strength")]
            if dn and r < 5: return [Signal(-1, f"down-trend (3-min EMA50 {e50:,.0f}, below VWAP) and RSI(2) {r:.1f} < 5: buying weakness")]
        if dip_ok:
            if up and r < 5: return [Signal(1, f"up-trend (3-min EMA50 {e50:,.0f}, above VWAP), short dip RSI(2) {r:.1f} < 5: buying the dip")]
            if dn and r > 95: return [Signal(-1, f"down-trend (3-min EMA50 {e50:,.0f}, below VWAP), short bounce RSI(2) {r:.1f} > 95: buying the bounce")]
        return []


class SC7M(_LevelFilter, _RsiTrend):
    """13-Dec: the single RSI(2)-trend scalp (SC7 merged in). Options: "momentum_entries" (default on) buys strength;
    "dip_entries": true also buys the dip (was SC7, with its own moving-day check "min_range")."""
    id = "SC7M"; name = "Trend Momentum"
    source = "Connors RSI(2) + EMA50 trend + VWAP; momentum 5 yrs (model) 71% won (+5% target) / 62-63% (ladder); dip (SC7) 66-75%"
    params = ("momentum_entries", "dip_entries", "min_range", "max_prior_move", "level_filter", "level_pct")

    def minute_entries(self, f, d, k):
        return self._levels_check(f, d, k, super().minute_entries(f, d, k))


class SC8(_Scalp):
    """5-min inside bar (inside the previous bar's range) while the 5-min EMA20 slopes with the trend and price is on that
    side of it and of VWAP; buy when a 1-min candle breaks the mother bar's high (low for a put) within the next 2 bars."""
    id = "SC8"; name = "Inside-Bar Breakout"
    source = "Inside-bar breakout + EMA20 slope + VWAP; 5 yrs (model): 70-71% won (+5% target) / 64% (ladder), ~2.4 a day"
    first_min = 15
    last_min = LAST_ENTRY

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None: return []
        o, h, l, c = x
        H, L, C, n = _bars_hist(f, d, k - 1, 5)                # 5-min candles completed BEFORE this minute
        if n < 3 or len(C) < 25: return []
        e = _ema(C, 20); off = len(C) - n                     # today's first 5-min candle in the arrays
        v = _vwap(h, l, c)[-1]
        for j in (len(C) - 1, len(C) - 2):                    # the inside bar = one of the last 2 completed candles
            if j - 1 < off or j - 3 < 0: continue
            if not (H[j] < H[j - 1] and L[j] > L[j - 1]): continue
            k_in = (j - off + 1) * 5 - 1                       # minute the inside bar closed
            if not (k_in < k <= k_in + 10): continue
            seg_h, seg_l = h[k_in + 1:k], l[k_in + 1:k]
            if e[j] > e[j - 3] and C[j] > e[j] and h[k] > H[j - 1] and (len(seg_h) == 0 or seg_h.max() <= H[j - 1]) and c[k] > v:
                return [Signal(1, f"5-min inside bar in an up-trend; broke the mother bar's high {H[j - 1]:,.1f} (above VWAP)")]
            if e[j] < e[j - 3] and C[j] < e[j] and l[k] < L[j - 1] and (len(seg_l) == 0 or seg_l.min() >= L[j - 1]) and c[k] < v:
                return [Signal(-1, f"5-min inside bar in a down-trend; broke the mother bar's low {L[j - 1]:,.1f} (below VWAP)")]
        return []


class SC9(_Scalp):
    """14-Dec support/resistance study: yesterday's high, low and close are the levels. A 5-min candle that closes through
    one of them (by >= 0.05%, the candle before closed on the other side) -> buy when a 1-min candle breaks that candle's
    high (low for a put) within the next 5 minutes. Exits: index stop = the breakout candle's low (high); index target = the
    next of yesterday's levels beyond the entry, else 2x the risk; else 15:15. Premium stop -40% only as a safety net.
    Max 3 a day, one at a time, entries 09:30-14:30. App days 03..11-Dec with real ITM option prices: 20 trades, 55% won,
    +Rs15,566 (+7,729 without the best day), 4/6 good days - best of 30 support/resistance variants, so PAPER until proven."""
    id = "SC9"; name = "Prior-Day Breakout"
    enabled = False      # 17-Dec: switched OFF (user OK) - paper 15..17-Dec 0/10, -Rs13,896. settings strategies.SC9.enabled=true to retry
    source = "14-Dec support/resistance study (research/scripts/support_resistance_appdays.py): app days, real option prices"
    exits = {"NIFTY": (40, 0, 0), "SENSEX": (40, 0, 0)}   # safety net only - the index stop/target do the work
    trail_ladder = None
    exit_note = "index stop = breakout candle's other end, target = next prior-day level (else 2x risk), 15:15; -40% safety stop"
    first_min = 15                                       # 09:30 (first breakout candle 09:25-09:30)
    last_min = 315                                       # 14:30
    buf, rr, max_day = 0.0005, 2.0, 3
    params = ("buf", "rr", "max_day")

    def __init__(self):
        self._lv = {}; self._n = {}

    def _levels(self, f, d):
        key = (getattr(f, "sym", ""), str(f.days[d]))
        if key not in self._lv:
            v = None
            if d >= 1:
                o, h, l, c, _ = f.minute_data(d - 1)
                if len(c): v = (float(h.max()), float(l.min()), float(c[-1]))
            self._lv[key] = v
            if len(self._lv) > 50: self._lv.pop(next(iter(self._lv)))
        return self._lv[key]

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None: return []
        o, h, l, c = x
        LV = self._levels(f, d)
        if not LV: return []
        nkey = (getattr(f, "sym", ""), str(f.days[d]))
        if self._n.get(nkey, 0) >= self.max_day: return []
        j = (k // 5) - 1                                  # last 5-min candle completed before minute k
        if j < 1: return []
        a = j * 5; k_in = a + 4                           # candle j = minutes a..a+4, closed at k_in
        if not (k_in < k <= k_in + 5): return []
        H, L, C = h[a:a + 5].max(), l[a:a + 5].min(), c[a + 4]; pC = c[a - 1]
        seg_h, seg_l = h[k_in + 1:k], l[k_in + 1:k]
        names = {LV[0]: "yesterday's high", LV[1]: "yesterday's low", LV[2]: "yesterday's close"}
        for lvl in sorted(LV):
            if pC <= lvl and C >= lvl * (1 + self.buf) and h[k] > H and (len(seg_h) == 0 or seg_h.max() <= H):
                risk = H - L
                nxt = [v for v in LV if v > H * 1.0005]
                tgt = min(nxt) if nxt else H + self.rr * risk
                self._n[nkey] = self._n.get(nkey, 0) + 1
                return [Signal(1, f"5-min close above {names[lvl]} {lvl:,.1f}; broke that candle's high {H:,.1f}",
                               index_stop=float(L), index_target=float(tgt))]
            if pC >= lvl and C <= lvl * (1 - self.buf) and l[k] < L and (len(seg_l) == 0 or seg_l.min() >= L):
                risk = H - L
                nxt = [v for v in LV if v < L * 0.9995]
                tgt = max(nxt) if nxt else L - self.rr * risk
                self._n[nkey] = self._n.get(nkey, 0) + 1
                return [Signal(-1, f"5-min close below {names[lvl]} {lvl:,.1f}; broke that candle's low {L:,.1f}",
                               index_stop=float(H), index_target=float(tgt))]
        return []


class SC10(_Scalp):
    """17-Dec turn study (user: catch the swings, not the end of the move). 5-min RSI(14) (Wilder, warmed up on yesterday's
    candles) was stretched - below 35 in one of the 3 candles before - and the candle just closed turns it UP by more than
    3 points -> CALL; above 65 and turns DOWN by more than 3 -> PUT. Entries 09:30-14:45, one at a time.
    Own exits 20/30/5 (stop -20%; at +30% the lock is 30, then +5% steps): the move needs room - with 10/15/5 it lost.
    App days 03..11-Dec, real ITM option prices: 31 trades, 55% won, +Rs28,480, 5/7 good days (+19,345 without the best);
    index proxy 8/11 days incl. 14..17-Dec. Other turn signals (HA flip, small candles before the flip, EMA cross, SAR,
    MACD, squeeze) and OI/volume did not hold - research/scripts/turns. PAPER until it proves itself."""
    id = "SC10"; name = "RSI Turn"
    source = "17-Dec turn study (research/scripts/turns): app days, real option prices"
    exits = {"NIFTY": (20, 5, 0), "SENSEX": (20, 5, 0)}
    trail_ladder = ((30, 30), (40, 35))
    exit_note = "own exits: stop -20%; at +30% lock 30%, then +5% steps (lock = best - 5); 15:15"
    first_min = 15                                       # 09:30 (candle 09:25-09:30 just closed)
    last_min = 330                                       # 14:45
    low, high, hook = 35.0, 65.0, 3.0
    params = ("low", "high", "hook")

    def __init__(self):
        self._prev = {}

    @staticmethod
    def _rsi(c5, n=14):
        d = np.diff(c5); up = np.clip(d, 0, None); dn = np.clip(-d, 0, None)
        if len(d) < n + 2: return None
        a = 1.0 / n; au, ad = up[0], dn[0]; out = [np.nan]
        for u, w in zip(up, dn):
            au = au + a * (u - au); ad = ad + a * (w - ad)
            out.append(100.0 if ad == 0 else 100 - 100 / (1 + au / ad))
        return np.array(out)

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None or d < 1: return []
        o, h, l, c = x
        if k % 5 != 0: return []                      # first minute after a 5-min candle closes
        key = (getattr(f, "sym", ""), str(f.days[d]))
        if key not in self._prev:
            pc = f.minute_data(d - 1)[3]; self._prev[key] = np.asarray(pc[4::5], float)
            if len(self._prev) > 20: self._prev.pop(next(iter(self._prev)))
        c5 = np.concatenate([self._prev[key], np.asarray(c[4:k:5], float)])
        r = self._rsi(c5)
        if r is None or len(r) < 5: return []
        r0, r1, before = r[-1], r[-2], r[-4:-1]
        if np.nanmin(before) < self.low and r0 > r1 + self.hook:
            return [Signal(1, f"5-min RSI {np.nanmin(before):.0f} (stretched low) turned up to {r0:.0f} (+{r0 - r1:.1f})")]
        if np.nanmax(before) > self.high and r0 < r1 - self.hook:
            return [Signal(-1, f"5-min RSI {np.nanmax(before):.0f} (stretched high) turned down to {r0:.0f} ({r0 - r1:.1f})")]
        return []


# ---------------------------------------------------------------------------------------------- 07-Dec: expiry-day design
from .. import optionmodel as _OM
LADDER3 = ((15, 9), (24, 15), (30, 24), (45, 39), (60, 54))       # scalp ladder x3: same-day options move ~3x faster


class EX1(_Scalp):
    """Expiry-day gamma burst: only on the index's weekly expiry day, after 11:00, the FIRST time the index has moved
    >= 0.5% over the last 20 minutes -> buy the same-day ATM option in that direction. One trade per expiry day."""
    id = "EX1"; name = "Expiry-Day Burst"
    source = "Designed on 5 yrs of real same-day option prices (Dhan); NIFTY 45% won +Rs504, SENSEX 65% won +Rs1,285 per trade"
    next_week_on_expiry = False                       # the SAME-DAY option is the point on expiry day
    first_min = 105                                   # 11:00
    last_min = 339
    window, move = 20, 0.005
    use_ladder = False        # option: stop -40% + ladder x3, no +100% target (was EX1T)
    params = ("use_ladder",)

    @property
    def exits(self):
        return {"NIFTY": (40, 15, 6), "SENSEX": (40, 15, 6)} if self.use_ladder else {"NIFTY": (50, 0, 0), "SENSEX": (50, 0, 0)}

    @property
    def trail_ladder(self):
        return LADDER3 if self.use_ladder else None

    @property
    def premium_target(self):
        return None if self.use_ladder else 100.0

    def minute_entries(self, f, d, k):
        x = self._data(f, d, k)
        if x is None: return []
        day = f.days[d]
        if _OM.expiry_weekday(getattr(f, "sym", "NIFTY"), day) != day.weekday(): return []
        o, h, l, c = x; w = self.window
        if k < w: return []
        ks = np.arange(max(self.first_min, w), k + 1)
        mv = (c[ks] - c[ks - w]) / c[ks - w]
        hit = np.flatnonzero(np.abs(mv) >= self.move)
        if not len(hit) or ks[hit[0]] != k: return []    # only the FIRST burst of the day
        m = mv[hit[0]]
        return [Signal(1 if m > 0 else -1, f"expiry day: index moved {m * 100:+.2f}% in {w} min after 11:00 - same-day option burst")]

