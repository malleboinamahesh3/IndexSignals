"""Support/resistance scalps on the app's days 03..11-Dec, real ITM option minute prices (Dhan).
Level sets: prior-day H/L/C, classic floor pivots (P,R1,S1,R2,S2), intraday swing highs/lows (5-min fractals), round numbers.
Setups: BOUNCE = 5-min candle touches a level and closes back on the right side with a rejection (close in top/bottom 40%)
        -> enter on break of the candle's high/low, stop beyond the candle (or level), target rr x risk, or next level.
        BREAK  = 5-min candle closes beyond a level by >= buf -> enter on break of that candle's high/low, stop at the level.
        RETEST = after a break, price comes back to the level within 30 min and a candle closes away from it -> enter."""
import sqlite3, numpy as np, pandas as pd
c = sqlite3.connect('/tmp/is14.db')
LOT = {"NIFTY": 65, "SENSEX": 20}; STEP = {"NIFTY": 50, "SENSEX": 100}; ROUND = {"NIFTY": 100, "SENSEX": 500}
DAYS = ['2026-12-03', '2026-12-04', '2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11']
B = {s: pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{s}' and ts>='2026-11-20' order by ts", c, parse_dates=['ts']).set_index('ts') for s in LOT}
OD = {}
def opt(sym, d):
    if (sym, d) not in OD:
        od = pd.read_csv(f"/home/claude/work/dh/{sym}/2026/{d}.csv.gz"); od['tm'] = pd.to_datetime(od.time); OD[sym, d] = od
    return OD[sym, d]
def levels(sym, d, k5_upto, sets):
    b = B[sym]; days = sorted(set(b.index.normalize())); pd_ = [x for x in days if x < pd.Timestamp(d)][-1]
    y = b.loc[pd_.strftime('%Y-%m-%d')]; H, L, C = y.h.max(), y.l.min(), y.c.iloc[-1]; P = (H + L + C) / 3
    lv = []
    if 'pdl' in sets: lv += [H, L, C]
    if 'piv' in sets: lv += [P, 2 * P - L, 2 * P - H, P + (H - L), P - (H - L)]
    if 'swing' in sets and len(k5_upto) >= 5:
        k = k5_upto.iloc[:-2]  # confirmed fractals only (2 bars each side)
        for j in range(2, len(k) - 2 + 2):
            if j + 2 >= len(k5_upto) - 0: break
            w = k5_upto.iloc[j - 2:j + 3]
            if k5_upto.h.iloc[j] == w.h.max(): lv.append(k5_upto.h.iloc[j])
            if k5_upto.l.iloc[j] == w.l.min(): lv.append(k5_upto.l.iloc[j])
    if 'round' in sets:
        x = k5_upto.c.iloc[-1]; r = ROUND[sym]; lv += [np.floor(x / r) * r + r * i for i in (-1, 0, 1, 2)]
    return sorted(set(round(v, 2) for v in lv))
def run(sym, setup='bounce', sets=('pdl', 'piv'), tol=0.0006, buf=0.0005, rr=2.0, tgt_mode='rr', max_trades=3, last='14:30', stop_mode='candle'):
    out = []
    for d in DAYS:
        try: od = opt(sym, d)
        except FileNotFoundError: continue
        m1 = B[sym].loc[d]
        k5 = m1.resample('5min', label='left', closed='left').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last'}).dropna()
        n = 0; busy = None; broken = {}
        for i in range(2, len(k5) - 1):
            r = k5.iloc[i]; tc = k5.index[i] + pd.Timedelta(minutes=5)
            if tc.strftime('%H:%M') > last or n >= max_trades: break
            if busy is not None and tc < busy: continue
            LV = levels(sym, d, k5.iloc[:i + 1], sets); prev = k5.iloc[i - 1]
            sig = None
            for L in LV:
                rng = r.h - r.l
                if rng <= 0: continue
                if setup == 'bounce':
                    if r.l <= L * (1 + tol) and r.c > L and r.l >= L * (1 - 3 * tol) and (r.c - r.l) / rng >= 0.6: sig = (1, L)
                    elif r.h >= L * (1 - tol) and r.c < L and r.h <= L * (1 + 3 * tol) and (r.h - r.c) / rng >= 0.6: sig = (-1, L)
                elif setup == 'break':
                    if prev.c <= L and r.c >= L * (1 + buf): sig = (1, L)
                    elif prev.c >= L and r.c <= L * (1 - buf): sig = (-1, L)
                elif setup == 'retest':
                    if prev.c <= L and r.c >= L * (1 + buf): broken[L] = (1, i)
                    elif prev.c >= L and r.c <= L * (1 - buf): broken[L] = (-1, i)
                    if L in broken and 1 <= i - broken[L][1] <= 6:
                        s = broken[L][0]
                        if s > 0 and r.l <= L * (1 + tol) and r.c > L and r.c > r.o: sig = (1, L)
                        if s < 0 and r.h >= L * (1 - tol) and r.c < L and r.c < r.o: sig = (-1, L)
                if sig: break
            if not sig: continue
            s, L = sig
            trig = r.h if s > 0 else r.l
            stop = (r.l if s > 0 else r.h) if stop_mode == 'candle' else L * (1 - s * tol)
            risk = abs(trig - stop)
            if risk <= 0: continue
            if tgt_mode == 'next':
                nxt = [x for x in LV if (x > trig * 1.0005 if s > 0 else x < trig * 0.9995)]
                tgt = (min(nxt) if s > 0 else max(nxt)) if nxt else trig + s * rr * risk
            else: tgt = trig + s * rr * risk
            win = m1.loc[tc:tc + pd.Timedelta(minutes=4)]
            hit = win[win.h >= trig] if s > 0 else win[win.l <= trig]
            if hit.empty: continue
            te = hit.index[0]
            K = np.floor(trig / STEP[sym]) * STEP[sym] if s > 0 else np.ceil(trig / STEP[sym]) * STEP[sym]
            side = 'CALL' if s > 0 else 'PUT'
            o = od[(od.side == side) & (od.strike == K)].groupby('tm').first().sort_index()
            if te not in o.index: continue
            pe = o.loc[te].close; why, tx = '15:15', m1.loc[:f'{d} 15:15'].index[-1]
            for tt, x in m1.loc[te:f'{d} 15:15'].iloc[1:].iterrows():
                if (s > 0 and x.l <= stop) or (s < 0 and x.h >= stop): why, tx = 'stop', tt; break
                if (s > 0 and x.h >= tgt) or (s < 0 and x.l <= tgt): why, tx = 'target', tt; break
            oo = o.loc[:tx]
            if oo.empty: continue
            px = oo.close.iloc[-1]
            out.append(dict(sym=sym, day=d, setup=setup, side=side, level=L, entry=te.strftime('%H:%M'), exit=tx.strftime('%H:%M'), why=why,
                            risk=round(risk, 1), pct=round((px * .997 - pe * 1.003) / pe * 100, 1), rs=round((px * .997 - pe * 1.003) * LOT[sym] - 60)))
            n += 1; busy = tx
    return pd.DataFrame(out)
def summ(T):
    if T.empty: return dict(trades=0)
    g = T.groupby('day').rs.sum()
    return dict(trades=len(T), won=round((T.rs > 0).mean() * 100), avg=round(T.rs.mean()), total=round(T.rs.sum()), good_days=f"{(g > 0).sum()}/{len(g)}",
                nifty=round(T[T.sym == 'NIFTY'].rs.sum()), sensex=round(T[T.sym == 'SENSEX'].rs.sum()), targets=(T.why == 'target').sum(), stops=(T.why == 'stop').sum())
if __name__ == "__main__":
    rows = []; allT = []
    for setup in ('bounce', 'break', 'retest'):
        for sets in (('pdl',), ('piv',), ('pdl', 'piv'), ('swing',), ('round',)):
            for tgt in ('rr', 'next'):
                T = pd.concat([run(s, setup, sets, tgt_mode=tgt) for s in LOT])
                T['variant'] = f"{setup}|{'+'.join(sets)}|{tgt}"; allT.append(T)
                rows.append(dict(setup=setup, levels='+'.join(sets), target='1:2' if tgt == 'rr' else 'next level', **summ(T)))
    R = pd.DataFrame(rows); pd.set_option('display.width', 250); print(R.to_string(index=False))
    R.to_csv('sr_grid.csv', index=False); pd.concat(allT).to_csv('sr_trades.csv', index=False)
