import numpy as np, pandas as pd, turns as T
from common import B
def sim_trail(sym, d, te, s, mode, k):
    """ride the swing: initial stop = the last 3 candles' extreme (beyond the turn); then
    sar : stop trails the SAR once the SAR is on the right side of price (never loosens)
    ema9: exit at a 5-min close back through EMA9. Exit 15:15 otherwise. Stops are checked on 1-min bars."""
    kd = k.loc[te - pd.Timedelta(minutes=5):f'{d} 15:15']
    m = B[sym].loc[te:f'{d} 15:15']; e = m.c.iloc[0]; i0 = kd.index[0]
    stop = k.l.loc[:i0].iloc[-3:].min() if s > 0 else k.h.loc[:i0].iloc[-3:].max()
    if (s > 0 and stop >= e) or (s < 0 and stop <= e): return None
    for j in range(1, len(kd)):
        bt = kd.index[j]
        for t, r in m.loc[bt:bt + pd.Timedelta(minutes=4)].iterrows():
            if (s > 0 and r.l <= stop) or (s < 0 and r.h >= stop): return (stop - e) / e * 100 * s, t
        row = kd.iloc[j]
        if mode == 'sar':
            if s > 0 and row.sar < row.c: stop = max(stop, row.sar)
            if s < 0 and row.sar > row.c: stop = min(stop, row.sar)
        elif (s > 0 and row.c < row.ema9) or (s < 0 and row.c > row.ema9):
            return (row.c - e) / e * 100 * s, bt + pd.Timedelta(minutes=5)
    return (m.c.iloc[-1] - e) / e * 100 * s, m.index[-1]
def run(name, exitmode, P=None):
    f = T.SIGS[name]; out = []
    for sym in ('NIFTY', 'SENSEX'):
        for d in T.DAYS:
            k = T.K(sym, d); idx = np.where(k.index.strftime('%Y-%m-%d') == d)[0]; busy = None
            for i in idx:
                if i < 30: continue
                tc = k.index[i] + pd.Timedelta(minutes=5); hm = tc.strftime('%H:%M')
                if hm < '09:30' or hm > '14:45' or (busy is not None and tc <= busy): continue
                s = f(k, i)
                if not s: continue
                if exitmode in ('sar', 'ema9'): r = sim_trail(sym, d, tc, s, exitmode, k)
                else:
                    T.STOP, T.LOCK, T.STEP = P; r = T.sim_index(sym, d, tc, s)
                if r is None: continue
                out.append(dict(sym=sym, day=d, t=hm, side=s, pct=round(r[0], 3), out=r[1].strftime('%H:%M'))); busy = r[1]
    return pd.DataFrame(out)
rows = []
for name in ('sar_flip', 'rsi_hook', 'ha_flip', 'ha_flip_after_leg', 'ema_cross', 'macd_hist_turn', 'squeeze_break', 'ha_flip_small_candles'):
    for ex, P in [('10/15 now', (0.13, 0.19, 0.065)), ('15/25', (0.2, 0.32, 0.065)), ('20/30', (0.26, 0.39, 0.065)), ('sar', None), ('ema9', None)]:
        R = run(name, 'idx' if P else ex, P); 
        if R.empty: continue
        R.to_csv(f'ex_{name}_{ex.split()[0].replace("/","-")}.csv', index=False)
        rows.append(dict(signal=name, exit=ex, **T.summ(R), avg_mins=round((pd.to_datetime(R.out, format='%H:%M') - pd.to_datetime(R.t, format='%H:%M')).dt.seconds.mean() / 60)))
pd.set_option('display.width', 220); X = pd.DataFrame(rows); print(X.to_string(index=False)); X.to_csv('turn_exits.csv', index=False)
