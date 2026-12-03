"""SC4 study: is the Finest pattern of 03-Dec (buy AGAINST a fresh short-term EMA cross / RSI swing, same-day expiry,
premium Rs200-320, stop -10%, trail starting +10 pts with a 5-pt gap) profitable over 5 years? Compared with following the cross.
Run:  RESEARCH_DATA=<folder with F_live.pkl> python research/scripts/finest_fade.py"""
import os, sys, pickle
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM
SP = os.environ.get('RESEARCH_DATA', 'research_data')
F = pickle.load(open(f'{SP}/F_live.pkl', 'rb'))
BAND = (200, 320); FIRST, LAST = 15, 330          # entries 09:30 - 14:45


def ema(x, n): return pd.Series(x).ewm(span=n, adjust=False).mean().values


def rsi(c, n=14):
    d = np.diff(c, prepend=c[0]); up = pd.Series(np.clip(d, 0, None)).ewm(alpha=1/n, adjust=False).mean()
    dn = pd.Series(np.clip(-d, 0, None)).ewm(alpha=1/n, adjust=False).mean()
    return (100 - 100 / (1 + up / dn.replace(0, 1e-9))).values


def tf_close(c, n):
    """n-minute closes, placed at the minute the candle closes (index n-1, 2n-1, ...); other minutes NaN."""
    out = np.full(len(c), np.nan); out[n-1::n] = c[n-1::n]; return out


def cross_events(c, n, a, b):
    """+1 / -1 at the minute an n-minute EMA a/b cross happens (on candle close)."""
    k = np.arange(n-1, len(c), n); cc = c[k]; s = np.sign(ema(cc, a) - ema(cc, b))
    ev = np.zeros(len(c), int); ch = np.flatnonzero(np.diff(s) != 0) + 1
    ev[k[ch]] = s[ch].astype(int); return ev


def rsi_events(c, n, up_lv=60, dn_lv=40):
    k = np.arange(n-1, len(c), n); r = rsi(c[k]); ev = np.zeros(len(c), int)
    for i in range(1, len(k)):
        if r[i-1] < up_lv <= r[i]: ev[k[i]] = 1
        if r[i-1] > dn_lv >= r[i]: ev[k[i]] = -1
    return ev


def stretch_events(c, h, l, rsi_lo=30, rsi_hi=70, k_atr=2.0):
    """+1 when the market is stretched UP (1-min RSI >= rsi_hi and close > VWAP + k x 14-min ATR), -1 stretched DOWN;
    fires on the first minute RSI turns back (fade = buy the opposite)."""
    tp = (h + l + c) / 3; vw = np.cumsum(tp) / np.arange(1, len(c) + 1); r = rsi(c)
    tr = np.maximum(h - l, np.abs(h - np.r_[c[0], c[:-1]])); atr = pd.Series(tr).rolling(14, min_periods=1).mean().values
    ev = np.zeros(len(c), int)
    for k in range(2, len(c)):
        if r[k-1] >= rsi_hi and c[k-1] > vw[k-1] + k_atr * atr[k-1] and r[k] < r[k-1]: ev[k] = 1
        if r[k-1] <= rsi_lo and c[k-1] < vw[k-1] - k_atr * atr[k-1] and r[k] > r[k-1]: ev[k] = -1
    return ev


SIGNALS = {   # name -> fn(c) returning +1 (market went UP) / -1 events; 'fade' buys the opposite option
    "3m EMA9/15 cross": lambda c: cross_events(c, 3, 9, 15),
    "5m EMA9/21 cross": lambda c: cross_events(c, 5, 9, 21),
    "2m EMA5/20 cross": lambda c: cross_events(c, 2, 5, 20),
    "2m RSI 60/40": lambda c: rsi_events(c, 2),
}
def trend_pullback_events(c, h, l, tf=5, a=9, b=21, lo=35, hi=60):
    """Finest hypothesis 2: trend from the tf-minute EMA a/b (state, last CLOSED candle), entry on a 1-minute pullback:
    up-trend and 1-min RSI turns up from below `lo` -> event -1 (fade buys a CALL); down-trend and RSI turns down from
    above `hi` -> +1 (fade buys a PUT). So run it in 'fade' mode."""
    r = rsi(c); ev = np.zeros(len(c), int); state = np.zeros(len(c))
    k = np.arange(tf - 1, len(c), tf); s = np.sign(ema(c[k], a) - ema(c[k], b))
    for i, kk in enumerate(k): state[kk + 1:] = s[i]
    for t in range(2, len(c)):
        if state[t] > 0 and r[t-1] < lo and r[t] > r[t-1]: ev[t] = -1
        if state[t] < 0 and r[t-1] > hi and r[t] < r[t-1]: ev[t] = 1
    return ev


SIGNALS_HLC = {"stretch RSI30/70+2ATR from VWAP": lambda c, h, l: stretch_events(c, h, l),
               "stretch RSI35/65+1ATR from VWAP": lambda c, h, l: stretch_events(c, h, l, 35, 65, 1.0),
               "5m trend + 1m pullback RSI35/60": lambda c, h, l: trend_pullback_events(c, h, l),
               "5m trend + 1m pullback RSI30/65": lambda c, h, l: trend_pullback_events(c, h, l, 5, 9, 21, 30, 65),
               "15m trend + 1m pullback RSI35/60": lambda c, h, l: trend_pullback_events(c, h, l, 15)}


def pick_strike(sym, day, k, spot, vx, call):
    step = OM.STEP[sym]; atm = round(spot / step) * step; best = None
    for n in range(-1, 9):                         # 1 OTM .. 8 ITM
        K = atm - n * step if call else atm + n * step
        p, _ = OM.premium_path(sym, day, k, [spot], vx, call, "X", False, 0.5, 1.05, strike=K)
        p = float(p[0])
        if BAND[0] <= p <= BAND[1] and (best is None or abs(p - 260) < abs(best[1] - 260)): best = (K, p)
    return best


def run_points(prem, stop_pct, start_pts, gap_pts):
    """prem path incl. costs model; stop -stop_pct %, trail in POINTS: once +start_pts reached, exit gap_pts below the best."""
    e = prem[0] * 1.003; best = -1e9
    for j in range(1, len(prem)):
        x = prem[j] * 0.997 - e
        if x <= -e * stop_pct / 100: return x, j
        best = max(best, x)
        if best >= start_pts and x <= best - gap_pts: return x, j
    return prem[-1] * 0.997 - e, len(prem) - 1


def run_pct(prem, stop, step, gap):
    e = prem[0] * 1.003; lvl = -stop; best = -1e9
    for j in range(1, len(prem)):
        v = (prem[j] * 0.997 - e) / e * 100
        if v <= lvl: return v / 100 * e, j
        best = max(best, v)
        if best >= step: lvl = max(lvl, np.floor(best / step) * step - gap)
    return (prem[-1] * 0.997 - e), len(prem) - 1


def study(sym, sig_name, mode, exits, expiry_only=False):
    f = F[sym]; rows = []
    for d in range(21, len(f.days)):
        o, h, l, c, mins = f.minute_data(d)
        if len(c) < 361: continue
        day = pd.Timestamp(f.days[d])
        if expiry_only and OM.expiry_weekday(sym, day) != day.weekday(): continue
        vx = f.vix_at(d, 15, f.vix0[d] if np.isfinite(f.vix0[d]) else 15)
        ev = SIGNALS[sig_name](c) if sig_name in SIGNALS else SIGNALS_HLC[sig_name](c, h, l); busy = -1
        for k in range(FIRST, LAST + 1):
            if k <= busy or ev[k] == 0: continue
            call = (ev[k] < 0) if mode == "fade" else (ev[k] > 0)
            pk = pick_strike(sym, day, k + 1, c[k], vx, call)
            if pk is None: continue
            prem, _ = OM.premium_path(sym, day, k + 1, c[k + 1:361], vx, call, "X", False, 0.5, 1.05, strike=pk[0])
            if len(prem) < 3: continue
            pts, j = run_points(prem, *exits[1:]) if exits[0] == "pts" else run_pct(prem, *exits[1:])
            busy = k + 1 + j
            rows.append((d, pts, pts / prem[0] * 100, pts * OM.LOT[sym] - 60, j))
    return pd.DataFrame(rows, columns=["d", "pts", "pct", "rs", "mins"])


def report(lab, r, nd):
    if len(r) < 30: print(f"{lab:62s} {len(r)} trades"); return
    sp = int(nd * 0.6); i, o = r[r.d < sp], r[r.d >= sp]
    print(f"{lab:62s} {len(r)/(nd-21):4.1f}/day hold {r.mins.median():3.0f}m win {(r.rs>0).mean()*100:5.1f}% "
          f"(in {(i.rs>0).mean()*100:4.1f}/out {(o.rs>0).mean()*100:4.1f})  avg/lot ₹{r.rs.mean():5.0f} (in {i.rs.mean():5.0f}/out {o.rs.mean():5.0f})  "
          f"avg {r.pct.mean():+5.2f}%", flush=True)


if __name__ == "__main__":
    EX = {"Finest exits (stop -10%, trail +10/5 pts)": ("pts", 10, 10, 5), "our exits (-20%, trail 10/6 %)": ("pct", 20, 10, 6)}
    only = sys.argv[1:] or list(SIGNALS) + list(SIGNALS_HLC)
    for sym in ("SENSEX", "NIFTY"):
        nd = len(F[sym].days)
        for sname in only:
            for mode in ("fade", "follow"):
                for en, ex in EX.items():
                    report(f"{sym} {mode:6s} {sname[:24]:24s} {en[:14]}", study(sym, sname, mode, ex), nd)
                    if mode == "fade" and en.startswith("Finest"):
                        report(f"{sym} {mode:6s} {sname[:24]:24s} EXPIRY DAYS ONLY", study(sym, sname, mode, ex, True), nd)
