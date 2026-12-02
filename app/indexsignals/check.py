"""Phase 1 check: prints the last closed candles and indicator values for NIFTY and SENSEX, so they can be
compared with the Kite chart (same candle, same settings). Also saved to reports/phase1_check_<time>.txt."""
import os

import numpy as np

from . import config, indicators as I
from .context import day_context
from .market import Market


def _f(x, d=2):
    try:
        return f"{float(x):,.{d}f}"
    except (TypeError, ValueError):
        return str(x)


def indicator_lines(b, label):
    o, h, l, c = (b[k].to_numpy(float) for k in "ohlc")
    e9, e20 = I.ema(c, 9), I.ema(c, 20)
    r = I.rsi(c, 14); rma = I.ema(np.nan_to_num(r, nan=50), 20)
    m, s, hist = I.macd(c)
    st_up, st_line = I.supertrend(h, l, c, 10, 3.0)
    bu, bm, bl = I.bollinger(c)
    a, pdi, ndi = I.adx(h, l, c)
    sar, below = I.psar(h, l, c)
    k = -1
    t = b.index[k]
    return [
        f"{label}  candle {t:%d-%b %H:%M}  O {_f(o[k])}  H {_f(h[k])}  L {_f(l[k])}  C {_f(c[k])}",
        f"    EMA 9 {_f(e9[k])}   EMA 20 {_f(e20[k])}   RSI(14) {_f(r[k])}   RSI-MA(20 EMA) {_f(rma[k])}",
        f"    MACD(12,26,9) {_f(m[k])}  signal {_f(s[k])}  histogram {_f(hist[k])}",
        f"    Supertrend(10,3) {_f(st_line[k])} {'UP' if st_up[k] else 'DOWN'}   Parabolic SAR {_f(sar[k])} ({'below' if below[k] else 'above'} candles)",
        f"    Bollinger(20,2) upper {_f(bu[k])} mid {_f(bm[k])} lower {_f(bl[k])}   ADX(14) {_f(a[k])}  +DI {_f(pdi[k])}  -DI {_f(ndi[k])}",
    ]


def report(market):
    now = config.now_ist()
    out = [f"IndexSignals - Phase 1 check   {now:%d-%b-%Y %H:%M:%S} IST", ""]
    for sym in config.INDICES:
        out.append(f"=== {sym} ===   live price {_f(market.ltp.get(sym, (np.nan,))[0])}")
        for n in (5, 15):
            b = market.bars(sym, n)
            if len(b) < 50:
                out.append(f"  not enough {n}-min candles yet"); continue
            out += indicator_lines(b, f"  {n}-min regular  ")
            out += indicator_lines(market.bars(sym, n, ha=True), f"  {n}-min Heikin Ashi")
        b15 = market.bars(sym, 15)
        up73, line73 = I.supertrend(*(b15[k].to_numpy(float) for k in "hlc"), 7, 3.0)
        out.append(f"  15-min Supertrend(7,3) {_f(line73[-1])} {'UP' if up73[-1] else 'DOWN'}")
        m1 = market.m1[sym]
        day = m1.index[-1].normalize()
        try:
            cx = day_context(m1, day, market.m1.get("VIX"))
            out += [f"  Day context {day:%d-%b}: yesterday H {_f(cx['prev_high'])} L {_f(cx['prev_low'])} C {_f(cx['prev_close'])}"
                    f"   open {_f(cx['open'])} (gap {_f(cx['gap_pct'])}%)",
                    f"    Pivot {_f(cx['pivot'])}  CPR {_f(cx['cpr_bottom'])}-{_f(cx['cpr_top'])}  R1 {_f(cx['r1'])}  S1 {_f(cx['s1'])}",
                    f"    Camarilla H4 {_f(cx['cam_h4'])} H3 {_f(cx['cam_h3'])} L3 {_f(cx['cam_l3'])} L4 {_f(cx['cam_l4'])}",
                    f"    20-day avg range {_f(cx['avg_range20'])}   yesterday NR4: {'yes' if cx['nr4'] else 'no'}   inside day: {'yes' if cx['inside_day'] else 'no'}"
                    f"   VIX at open {_f(cx.get('vix_open'))}"]
        except ValueError as ex:
            out.append(f"  Day context: {ex}")
        out.append("")
    out.append("Compare with Kite: open the same index, same timeframe, and hover the candle shown above.")
    out.append("Bollinger here uses the sample standard deviation (as in the backtests); Kite may differ by a few points.")
    return "\n".join(out)


def main():
    from .auth import get_client
    config.ensure_folders()
    kite = get_client()
    mk = Market(kite)
    print("Loading 1-minute history (first run takes about a minute)...")
    mk.warmup()
    now = config.now_ist()
    if 9 * 60 + 15 <= now.hour * 60 + now.minute <= 15 * 60 + 31:
        mk.refresh_today()
        mk.poll_ltp()
    text = report(mk)
    print("\n" + text)
    path = os.path.join(config.REPORTS, f"phase1_check_{now:%Y%m%d_%H%M}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"\nSaved: {path}")
