"""5-year backtest of the app's strategies with REAL option prices (Dhan expired-options minute data, ATM+-3).
Signals: the app's own strategy classes on the app's own Frame (same loop as indexsignals.backtest.run).
Trade: ATM rounded, one step ITM (as instruments.pick), followed as that fixed contract. Index expiry days skipped
(on expiry day the app trades next week's contract; Dhan's history holds only the nearest expiry).
Exits (the user's settings from 22-Dec): index strategies 15/15/5 premium (no strategy exits, no index stop/target -
like index_exit on), 15:15; scalps 20/30/5 premium + their index stop/target; SC10 own 20/30/5; strategies with a
premium_target (EX1) keep stop + target. Lock rule: at +lock lock it, then lock = best - step in step increments.
Costs: 0.3% slippage each way + Rs 60. One trade at a time per strategy and index (one_at_a_time) as in BT.run."""
import sys, os, sqlite3, glob, time, json, numpy as np, pandas as pd
sys.path.insert(0, '/home/claude/indexsignals/app')
from indexsignals.frame import Frame
from indexsignals.strategies import load_all
from indexsignals.strategies.base import uses_scalp_exit
from indexsignals import backtest as BT
from indexsignals import optionmodel as OM
STEP = {'NIFTY': 50, 'SENSEX': 100}
LOT = {"NIFTY": 65, "SENSEX": 20}
OPT = {}
PATHS = []
def load_opt(sym):
    if sym in OPT: return OPT[sym]
    D = {}
    for side in ("CALL", "PUT"):
        fr = [pd.read_csv(p, usecols=['time', 'high', 'low', 'close', 'strike', 'volume']) for p in glob.glob(f'/home/claude/work/bt5/opt/{sym}_{side}_ATM*.csv.gz')
              if p.split('_ATM')[1].replace('.csv.gz', '') in ('', '-1', '+1', '-2', '+2', '-3', '+3')]
        x = pd.concat(fr).drop_duplicates(['time', 'strike']); x['day'] = x.time.str[:10]; x['k'] = (x.time.str[11:13].astype(int) * 60 + x.time.str[14:16].astype(int)) - 555
        D[side] = {d: g.sort_values('k') for d, g in x.groupby('day')}
    OPT[sym] = D; return D
def plan(s):
    if s.section != 'scalp': return ('ladder', 15, 15, 5)
    if getattr(s, 'premium_target', None) is not None: return ('target', s.exit_rule('NIFTY')[0], s.premium_target, 0)
    if uses_scalp_exit(s) or s.id == 'SC10': return ('ladder', 20, 30, 5)
    st, step, gap = s.exit_rule('NIFTY'); return ('ladder', st, 30, 5)
def trade_real(s, f, d, k, i, sig, idx, rows, day, P):
    sym = f.sym; kx, why = 360, '15:15'
    if s.section == 'scalp':
        if i is not None:
            for j in idx:
                if j <= i: continue
                if f.kclose[j] > s.exit_k: break
                if s.exit_now(f, j, BT.Pos(sig.direction, k, i, sig)): kx, why = f.kclose[j], 'strategy exit'; break
        ke, w2 = BT._index_exit(f, d, k, kx, sig)
        if w2: kx, why = ke, w2
    side = 'CALL' if sig.direction > 0 else 'PUT'
    g = load_opt(sym)[side].get(str(day.date()))
    if g is None: return k
    at = g[g.k == k]
    if at.empty: return k
    spot = f.minute_data(d)[3][k]
    atm = round(spot / STEP[sym]) * STEP[sym]                       # exactly as instruments.pick: ATM, then one step ITM
    K = atm - STEP[sym] if side == 'CALL' else atm + STEP[sym]
    if K not in set(at.strike): return k
    o = g[(g.strike == K) & (g.k >= k) & (g.k <= kx)].drop_duplicates('k')
    if len(o) < 2: return k
    e = o.close.iloc[0] * 1.003; best = 0; lk = None; px = o.close.iloc[-1]; kexit = int(o.k.iloc[-1])
    mode, stop, lock, step = P
    for r in o.iloc[1:].itertuples():
        lo, hi = (r.low * .997 - e) / e * 100, (r.high * .997 - e) / e * 100
        if mode == 'target':
            if lo <= -stop: px, kexit, why = e * (1 - stop / 100) / .997, r.k, 'stop'; break
            if hi >= lock: px, kexit, why = e * (1 + lock / 100) / .997, r.k, 'target'; break
            continue
        if lk is None and lo <= -stop: px, kexit, why = e * (1 - stop / 100) / .997, r.k, 'stop'; break
        if lk is not None and lo <= lk: px, kexit, why = e * (1 + lk / 100) / .997, r.k, f'lock {lk:.0f}'; break
        best = max(best, hi)
        if best >= lock: lk = lock if best < lock + 2 * step else lock + step * np.floor((best - lock - step) / step)
    rs = (px * .997 - e) * LOT[sym] - 60
    rows.append((s.id, sym, str(day.date()), d, k, sig.direction, kexit, why, round((px * .997 - e) / e * 100, 2), round(rs), round(e, 2), K))
    PATHS.append((s.id, sym, str(day.date()), k, sig.direction, o.k.to_numpy(np.int16), o.high.to_numpy(np.float32), o.low.to_numpy(np.float32), o.close.to_numpy(np.float32)))
    return kexit
def run_real(s, f, start_day=21):
    sym = f.sym
    if sym not in s.indices: return pd.DataFrame()
    if s.id == 'IX' and not hasattr(f, 'breadth'): BT.attach_breadth(f)
    P = plan(s); rows = []
    bars_by_day = pd.Series(np.arange(len(f.c))).groupby(f.day).apply(list).to_dict()
    opt_days = set(load_opt(sym)['CALL'].keys())
    for d in range(start_day, len(f.days)):
        day = pd.Timestamp(f.days[d])
        if str(day.date()) not in opt_days or not np.isfinite(f.drng[d]): continue
        if OM.expiry_weekday(sym, day) == day.weekday(): continue      # app trades NEXT week's contract on expiry day; Dhan has only the nearest
        o, h, l, c, mins = f.minute_data(d)
        if len(c) < 360: continue
        busy = {1: -1, -1: -1}; idx = bars_by_day.get(d, [])
        if s.uses_minutes:
            if getattr(s, 'uses_option_prices', False): continue
            for k in range(1, 346):
                for sig in s.minute_entries(f, d, k):
                    if (max(busy.values()) if s.one_at_a_time else busy[sig.direction]) < k:
                        busy[sig.direction] = trade_real(s, f, d, k, None, sig, idx, rows, day, P)
        else:
            for i in idx:
                k = f.kclose[i]
                if k < s.first_k or k > s.last_k: continue
                for sig in s.entries(f, i):
                    if busy[sig.direction] >= k: continue
                    busy[sig.direction] = trade_real(s, f, d, k, i, sig, idx, rows, day, P)
    return pd.DataFrame(rows, columns=['strategy', 'index', 'date', 'd', 'entry_k', 'direction', 'exit_k', 'why', 'ret', 'rs', 'entry', 'strike'])
def frames():
    c = sqlite3.connect('/tmp/is18.db')
    data = {s: pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{s}' and ts<'2026-12-12' order by ts", c, parse_dates=['ts']).set_index('ts') for s in ('NIFTY', 'SENSEX', 'VIX')}
    F = {n: Frame(n, data[n], data['VIX']) for n in ('NIFTY', 'SENSEX')}
    F['NIFTY'].other, F['SENSEX'].other = F['SENSEX'], F['NIFTY']
    return F
if __name__ == '__main__':
    ids = sys.argv[1].split(',') if len(sys.argv) > 1 else None
    settings = json.load(open('/mnt/user-data/uploads/Documents/IndexSignals/settings.json'))
    for x in ('SC5', 'SC9'): settings.setdefault('strategies', {}).setdefault(x, {})['enabled'] = True    # test them too
    S = [s for s in load_all(settings) if ids is None or s.id in ids]
    F = frames()
    for s in S:
        for n in s.indices:
            out = f'/home/claude/work/bt5/out2/{s.id}_{n}.csv'
            if os.path.exists(out): continue
            t0 = time.time(); PATHS.clear(); t = run_real(s, F[n]); t.to_csv(out, index=False)
            pd.to_pickle(list(PATHS), out.replace('.csv', '.paths.pkl'))
            print(f"{s.id} {n}: {len(t)} trades, Rs {t.rs.sum() if len(t) else 0:,.0f}, {time.time() - t0:.0f}s", flush=True)
