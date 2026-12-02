"""Day context computed before/at the open from 1-minute history (same definitions as the 5-year study):
yesterday's high/low/close, gap, pivots, CPR, Camarilla, Fibonacci pivots, 20-day average range, NR4,
inside day, where yesterday closed in its range (80-20), yesterday's direction, 5-day trend, VIX at open."""
import numpy as np
import pandas as pd


def daily_table(m1):
    d = m1.groupby(m1.index.normalize()).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"))
    d["rng"] = d.h - d.l
    return d


def day_context(m1, day, vix_m1=None):
    """Context for trading day `day` (a Timestamp at midnight). Uses only days before it, plus today's open."""
    D = daily_table(m1)
    past = D[D.index < day]
    if len(past) < 21:
        raise ValueError("need at least 21 earlier days of 1-minute data")
    y = past.iloc[-1]; ph, pl, pc = y.h, y.l, y.c
    today = m1[m1.index.normalize() == day]
    open_ = float(today.o.iloc[0]) if len(today) else np.nan
    P = (ph + pl + pc) / 3; BC = (ph + pl) / 2; TC = 2 * P - BC
    R = ph - pl
    rngs = past.rng.to_numpy()
    ctx = dict(
        day=day, prev_high=ph, prev_low=pl, prev_close=pc, prev_open=y.o, open=open_,
        gap_pct=(open_ / pc - 1) * 100 if np.isfinite(open_) else np.nan,
        avg_range20=float(rngs[-20:].mean()),
        nr4=bool(rngs[-1] <= rngs[-4:].min()),
        inside_day=bool(past.h.iloc[-1] <= past.h.iloc[-2] and past.l.iloc[-1] >= past.l.iloc[-2]),
        prev_close_pos=float((pc - pl) / R) if R > 0 else np.nan,       # 0 = closed at the low, 1 = at the high
        prev_dir=int(np.sign(pc - y.o)),
        prev_range_big=bool(rngs[-1] > 1.3 * rngs[-21:-1].mean()),
        close5_avg=float(past.c.iloc[-5:].mean()),
        pivot=P, cpr_top=max(TC, BC), cpr_bottom=min(TC, BC), r1=2 * P - pl, s1=2 * P - ph,
        cam_h4=pc + R * 1.1 / 2, cam_h3=pc + R * 1.1 / 4, cam_l3=pc - R * 1.1 / 4, cam_l4=pc - R * 1.1 / 2,
        fib=[P - R, P - 0.618 * R, P - 0.382 * R, P, P + 0.382 * R, P + 0.618 * R, P + R],
    )
    if vix_m1 is not None:
        vt = vix_m1[vix_m1.index.normalize() == day]
        ctx["vix_open"] = float(vt.c.iloc[0]) if len(vt) else np.nan
    return ctx
