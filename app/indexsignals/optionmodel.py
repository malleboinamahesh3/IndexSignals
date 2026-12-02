"""Option price model for BACKTESTS only (live alerts use real Kite option prices).
Black-Scholes on India VIX x 1.05, half a day's time decay during market hours - the calibrated model of the
5-year study. Weekly expiry weekdays follow the exchange history."""
import math
from datetime import date

import numpy as np

STEP = {"NIFTY": 50, "SENSEX": 100}
LOT = {"NIFTY": 65, "SENSEX": 20}


def _ndtr(x):
    """Standard normal CDF (Abramowitz-Stegun 7.1.26, error < 1.5e-7) - no scipy needed."""
    x = np.asarray(x, float)
    z = np.abs(x) / np.sqrt(2.0)
    t = 1.0 / (1.0 + 0.3275911 * z)
    y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(-z * z)
    return 0.5 * (1.0 + np.sign(x) * y)


def expiry_weekday(sym, d):
    d = d.date() if hasattr(d, "date") and callable(d.date) else d
    if sym == "NIFTY":
        return 3 if d < date(2025, 9, 1) else 1
    if d < date(2025, 1, 1):
        return 4
    return 1 if d < date(2025, 9, 1) else 3


def bs(spot, strike, t, vol, call, r=0.065):
    t = np.maximum(t, 1e-7); sq = vol * np.sqrt(t)
    d1 = (np.log(spot / strike) + (r + vol * vol / 2) * t) / sq; d2 = d1 - sq
    if call:
        return spot * _ndtr(d1) - strike * np.exp(-r * t) * _ndtr(d2)
    return strike * np.exp(-r * t) * _ndtr(-d2) - spot * _ndtr(-d1)


def premium_path(sym, day, k0, spot, vix_pct, call, mode="ITM", next_week_on_expiry=True, w=0.5, volm=1.05, strike=None):
    """spot: index closes from minute k0 onward (1 per minute). Returns modelled option premiums."""
    spot = np.asarray(spot, float)
    vol = max(vix_pct / 100.0, 0.08) * volm
    step = STEP[sym]; s0 = spot[0]; atm = round(s0 / step) * step
    if strike is None:
        strike = atm if mode == "ATM" else (atm - step if call else atm + step)
    days = (expiry_weekday(sym, day) - day.weekday()) % 7
    if days == 0 and next_week_on_expiry:
        days = 7
    frac_left = np.clip((375 - (k0 + np.arange(len(spot)))) / 375, 0, 1)
    tt = np.maximum((days * 5 / 7 + w * frac_left) / 252, 0.02 / 365)
    return bs(spot, strike, tt, vol, call), strike


def trail_exit(r, stop, step, gap):
    """First exit on a P&L% path: -stop% stop, and a step trail (at +step% the stop moves to +step-gap%, then every step).
    Returns (pnl%, index_in_r, reason) or None if never hit."""
    rr = r[1:]
    if len(rr) == 0: return None
    cm = np.maximum.accumulate(rr)
    lvl = np.where(cm >= step, np.floor(cm / step) * step - gap, -float(stop)) if step else np.full(len(rr), -float(stop))
    lvl = np.concatenate([[-float(stop)], lvl[:-1]])
    hit = np.flatnonzero(rr <= lvl)
    if len(hit):
        j = hit[0]
        return (float(min(rr[j], lvl[j]) if lvl[j] < 0 else lvl[j]), j + 1, "stop" if lvl[j] < 0 else "trail")
    return None
