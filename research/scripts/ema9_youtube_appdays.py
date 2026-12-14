"""'9 EMA' scalping (Bull Runner YouTube): 5-min chart of the SAME index; 9 EMA must slope clearly (no trade when flat);
a candle touches the 9 EMA and closes on the trend side as a hammer / normal / big candle; entry when the next candle breaks
that candle's high (low for puts); stop = candle low (high); target = 1:2 (risk x2); ITM option; 2-3 trades a day."""
import sqlite3, numpy as np, pandas as pd, sys
c = sqlite3.connect('/tmp/is14.db')
LOT = {"NIFTY": 65, "SENSEX": 20}; STEP = {"NIFTY": 50, "SENSEX": 100}
DAYS = ['2026-12-03', '2026-12-04', '2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11']
def opt_day(sym, d):
    try: return pd.read_csv(f"/home/claude/work/dh/{sym}/2026/{d}.csv.gz")
    except FileNotFoundError: return None
def run(sym, slope_min=0.04, touch=0.0005, rr=2.0, max_trades=3, tf=5, last_entry='14:30', kinds=('hammer', 'normal', 'big')):
    b = pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{sym}' and ts>='2026-11-20' order by ts", c, parse_dates=['ts']).set_index('ts')
    out = []
    for d in DAYS:
        od = opt_day(sym, d)
        if od is None: continue
        od['tm'] = pd.to_datetime(od.time)
        hist = b.loc[:f'{d} 15:30']
        k5 = hist.resample(f'{tf}min', label='left', closed='left').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last'}).dropna()
        k5['ema'] = k5.c.ewm(span=9, adjust=False).mean()
        k5['body'] = (k5.c - k5.o).abs(); k5['avgb'] = k5.body.rolling(10).mean().shift(1)
        day = k5.loc[d]; m1 = b.loc[d]
        n = 0; busy_until = None
        for i in range(3, len(day) - 1):
            r = day.iloc[i]; t_close = day.index[i] + pd.Timedelta(minutes=tf)
            if t_close.strftime('%H:%M') > last_entry or n >= max_trades: break
            if busy_until is not None and t_close < busy_until: continue
            e0, e3 = day.ema.iloc[i], k5.ema.loc[:day.index[i]].iloc[-4]
            slope = (e0 - e3) / e0 * 100
            for s in (1, -1):
                if s * slope < slope_min: continue
                touched = (r.l <= e0 * (1 + touch)) if s > 0 else (r.h >= e0 * (1 - touch))
                closed_ok = (r.c > e0) if s > 0 else (r.c < e0)
                if not (touched and closed_ok): continue
                rng = r.h - r.l
                lw = min(r.o, r.c) - r.l; uw = r.h - max(r.o, r.c)
                hammer = (lw >= 2 * r.body and lw >= 0.5 * rng) if s > 0 else (uw >= 2 * r.body and uw >= 0.5 * rng)
                normal = (r.c > r.o) if s > 0 else (r.c < r.o)
                big = normal and r.body >= 1.5 * (r.avgb or 1e9)
                kind = 'big' if big else 'hammer' if hammer else 'normal' if normal else None
                if kind not in kinds: continue
                trig = r.h if s > 0 else r.l; stop = r.l if s > 0 else r.h
                risk = abs(trig - stop)
                if risk <= 0: continue
                tgt = trig + s * rr * risk
                # entry: next candle (tf minutes) breaks the trigger
                win = m1.loc[t_close:t_close + pd.Timedelta(minutes=tf - 1)]
                hit = win[(win.h >= trig)] if s > 0 else win[(win.l <= trig)]
                if hit.empty: continue
                te = hit.index[0]
                spot = trig; K = (np.floor(spot / STEP[sym]) * STEP[sym]) if s > 0 else (np.ceil(spot / STEP[sym]) * STEP[sym])
                K = K - STEP[sym] if s > 0 and K == spot else K
                side = 'CALL' if s > 0 else 'PUT'
                o = od[(od.side == side) & (od.strike == K)].groupby('tm').first().sort_index()
                if te not in o.index: continue
                pe = o.loc[te].close
                after = m1.loc[te:f'{d} 15:15']; px, why, tx = None, '15:15', after.index[-1]
                for tt, rr_ in after.iloc[1:].iterrows():
                    if (s > 0 and rr_.l <= stop) or (s < 0 and rr_.h >= stop): why, tx = 'stop', tt; break
                    if (s > 0 and rr_.h >= tgt) or (s < 0 and rr_.l <= tgt): why, tx = 'target 1:%g' % rr, tt; break
                oo = o.loc[:tx]
                if oo.empty: continue
                px = oo.close.iloc[-1]
                pct = (px * 0.997 - pe * 1.003) / pe * 100
                out.append(dict(sym=sym, day=d, kind=kind, side=side, signal=t_close.strftime('%H:%M'), entry=te.strftime('%H:%M'),
                                exit=tx.strftime('%H:%M'), why=why, risk_pts=round(risk, 1), K=K, opt_in=pe, opt_out=px,
                                pct=round(pct, 1), rs=round((px * 0.997 - pe * 1.003) * LOT[sym] - 60), slope=round(slope, 3)))
                n += 1; busy_until = tx; break
    return pd.DataFrame(out)
if __name__ == "__main__":
    pd.set_option('display.width', 250)
    T = pd.concat([run('NIFTY'), run('SENSEX')])
    T.to_csv('ema9_trades.csv', index=False)
    print(T.to_string(index=False))
    def S(x): return pd.Series(dict(n=len(x), won=round((x.rs > 0).mean() * 100), avg=round(x.rs.mean()), total=round(x.rs.sum()),
                                    good_days=f"{(x.groupby('day').rs.sum() > 0).sum()}/{x.day.nunique()}", hit_target=(x.why.str.startswith('target')).sum(), stopped=(x.why == 'stop').sum()))
    print(T.groupby('sym').apply(S)); print(S(T)); print(T.groupby('kind').apply(S))
