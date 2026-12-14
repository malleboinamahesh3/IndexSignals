import sys, sqlite3, re, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/indexsignals/research/scripts"); sys.path.insert(0, "/home/claude/indexsignals/app")
import real_lab as R
from indexsignals.strategies.base import SCALP_LADDER
c = sqlite3.connect('/tmp/is14.db')
t = pd.read_sql("select * from trades where status='closed' and (strategy like 'SC%' or strategy like 'EX%') and day>='2026-12-03' and day<='2026-12-11'", c, parse_dates=['signal_time'])
LOT = {"NIFTY": 65, "SENSEX": 20}
DH = {}
def day(sym, d):
    k = (sym, d)
    if k not in DH:
        try: DH[k] = pd.read_csv(f"/home/claude/work/dh/{sym}/2026/{d}.csv.gz")
        except FileNotFoundError: DH[k] = None
    return DH[k]
rows = []
for r in t.itertuples():
    sym_ = r.itm_symbol if isinstance(r.itm_symbol, str) and pd.notna(r.itm_entry) else r.atm_symbol
    e_app = r.itm_entry if pd.notna(r.itm_entry) else r.atm_entry
    m = re.search(r'(\d{5})(CE|PE)$', sym_ or '')
    if not m: continue
    K, side = float(m.group(1)), ('CALL' if m.group(2) == 'CE' else 'PUT')
    x = day(r.idx, r.day)
    if x is None: continue
    y = x[(x.side == side) & (x.strike == K)].copy()
    y['m'] = ((pd.to_datetime(y.time) - pd.to_datetime(r.day + ' 09:15')).dt.total_seconds() // 60).astype(int)
    y = y.groupby('m').first()
    arr = {f: np.full(376, np.nan) for f in ('open', 'high', 'low', 'close')}
    for f in arr: arr[f][y.index.values.clip(0, 375)] = y[f].values
    m0 = int((r.signal_time - pd.Timestamp(r.day + ' 09:15')).total_seconds() // 60)
    if m0 >= 375 or not np.isfinite(arr['close'][m0]): continue
    px = arr['open'][m0] if np.isfinite(arr['open'][m0]) else arr['close'][m0]
    if abs(px / e_app - 1) > 0.06: continue          # Dhan weekly series is a different expiry than the app's contract
    rows.append(dict(id=r.id, day=r.day, strategy=r.strategy, idx=r.idx, tier=r.tier, m0=m0, K=K, side=side, e_app=e_app, e_dh=px,
                     arr=arr, own=(r.stop, r.step, r.gap)))
T = pd.DataFrame(rows)
print("trades with option prices:", len(T), "of", len(t), "| by day", T.groupby('day').size().to_dict())
OWN = {}
def own_rule(sid):
    from indexsignals.strategies import scalp as S
    cls = {"SC3": "SC3V", "SC7": "SC7M", "SC6": "SC5", "SC3T": "SC3V", "SC4T": "SC4", "SC3M": "SC3V", "EX1T": "EX1"}.get(sid, sid)
    s = getattr(S, cls)(); st, stp, g = s.exits["NIFTY"]
    return st, s.premium_target, s.trail_ladder, stp or 5
V = {"strategy's own exits": None}
for stop in (10, 15, 20):
    V[f"stop {stop} | lock 5 once +5 crossed, every 5 (your now)" if stop == 20 else f"stop {stop} | lock 5 once +5 crossed, every 5"] = (stop, None, ((5, 5), (15, 10)), 5)
    V[f"stop {stop} | lock 5 once +8 reached, every 5"] = (stop, None, ((8, 5), (13, 10)), 5)
    V[f"stop {stop} | lock 3 at +5, 8 at +10, then every 5 (ladder)"] = (stop, None, ((5, 3), (10, 8)), 5)
    V[f"stop {stop} | lock 8 once +12 reached, every 5"] = (stop, None, ((12, 8), (17, 13)), 5)
out = []
for vn, v in V.items():
    for r in T.itertuples():
        a = r.arr
        st, tg, lad, step = own_rule(r.strategy) if v is None else v
        pct, j, why = R.trade(a['open'], a['high'], a['low'], a['close'], r.m0, st, tg, lad, step)
        rs = pct / 100 * r.e_dh * (1 + R.COST) * LOT[r.idx] - R.CHARGES
        out.append(dict(var=vn, id=r.id, day=r.day, strategy=r.strategy, idx=r.idx, tier=r.tier, pct=pct, rs=rs, mins=j - r.m0, why=why))
O = pd.DataFrame(out); O.to_pickle('exit_results.pkl')
def S_(x): return pd.Series(dict(n=len(x), won=round((x.rs > 0).mean() * 100), avg_win=round(x.rs[x.rs > 0].mean()), avg_loss=round(x.rs[x.rs <= 0].mean()),
                                  avg=round(x.rs.mean()), total=round(x.rs.sum()), good_days=f"{(x.groupby('day').rs.sum() > 0).sum()}/{x.day.nunique()}",
                                  hold=round(x.mins.median())))
pd.set_option('display.width', 250)
print("\n== ALL scalp alerts (every strategy, every tier)"); print(O.groupby('var').apply(S_).sort_values('total', ascending=False).to_string())
L = O[O.strategy.isin(['SC3V', 'SC7M', 'SC8'])]
print("\n== Your live set only: SC3V, SC7M, SC8"); print(L.groupby('var').apply(S_).sort_values('total', ascending=False).to_string())
for sid in ('SC3V', 'SC7M', 'SC8', 'SC4', 'SC5'):
    x = O[O.strategy == sid]
    if len(x): print(f"\n-- {sid}"); print(x.groupby('var').apply(S_).sort_values('total', ascending=False).head(4).to_string())
