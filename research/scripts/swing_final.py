"""Final definitions of the new stock-option strategies (S-WLP, S-BNC) + R1A-like reference; saves trade lists
and the list of (stock, day, side) needed for the real-price check with Dhan stock options."""
exec(open('swing_lab4.py').read().split("for lab, ex in")[0])
CHGD = (C / PC - 1) * 100; BRD = np.nanmean(CHGD > 0, 0) * 100
def shift(a): b = np.zeros_like(a); b[:, 1:] = a[:, :-1]; return b
f = open('/home/claude/work/swing/final.txt', 'w')
out = {}
dnshare = np.nanmean(np.where(np.isfinite(SMA200), (prior(C) < SMA50) & (SMA50 < SMA200), np.nan), 0) * 100
def wlp_extra(i, d, b):
    return (C5[i, d, b] / PC[i, d] - 1) * 100 <= -1 and br_b[d, b] <= 40 and dnshare[d] >= 15
out['S-WLP'] = intraday(setup_dn, level_dn, -1, 1, 21, 1.5, 4, wlp_extra, **X())
out['S-BNC'] = intraday(shift((C < LO20) & (CHGD <= -2) & (BRD[None, :] < 30)), PH, 1, 1, 21, 1.0, 4, None, **X())
def r1a_extra(i, d, b):
    ch = (C5[i, d, b] / PC[i, d] - 1) * 100; hi = np.nanmax(H5[i, d, :b + 1])
    return ch >= 2.5 and (hi - C5[i, d, b]) / C5[i, d, b] * 100 <= 0.5 and br_b[d, b] >= 75
out['R1A-ref'] = intraday(np.isfinite(PC), PH, 1, 3, 17, 4.0, 4, r1a_extra, **X())
for k, r in out.items():
    if r is None: continue
    rep(k, r, f); r['strategy'] = k
    yr = r.groupby(r.date.str[:4]).agg(n=('rs', 'size'), win=('rs', lambda x: round((x > 0).mean() * 100, 1)), avg=('rs', lambda x: round(x.mean())))
    print(yr.to_string()); f.write(yr.to_string() + '\n')
    print('days with a trade', r.date.nunique(), 'of', ND, '| exits', r.why.value_counts().to_dict())
allr = pd.concat([r for r in out.values() if r is not None])
allr.to_csv('/home/claude/work/swing/final_trades.csv', index=False)
need = allr[['sym', 'date', 'call']].drop_duplicates(); need['side'] = np.where(need.call, 'CALL', 'PUT')
need[['sym', 'date', 'side']].sort_values(['date', 'sym']).to_csv('/home/claude/work/swing/needed_days.csv', index=False)
print('needed stock-days', len(need), '| union days with any alert', allr.date.nunique())
