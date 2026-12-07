exec(open('swing_final.py').read().split("f = open")[0])
dnshare = np.nanmean(np.where(np.isfinite(SMA200), (prior(C) < SMA50) & (SMA50 < SMA200), np.nan), 0) * 100
def yrs(r):
    g = r.groupby(r.date.str[:4]).rs; return ' '.join(f"{y}:{n}/{w:.0f}%/{a:+.0f}" for y, n, w, a in zip(g.size().index, g.size(), g.apply(lambda x: (x > 0).mean() * 100), g.mean()))
def mk2(side, chg, brmax=None, regime=None, nifty_like=None):
    def e(i, d, b):
        c = C5[i, d, b]
        if side * ((c / PC[i, d] - 1) * 100) < chg: return False
        if brmax is not None and br_b[d, b] > brmax: return False
        if regime is not None and dnshare[d] < regime: return False
        return True
    return e
for lab, ex in (('chg1', mk2(-1, 1)), ('chg1 br<=50', mk2(-1, 1, 50)), ('chg1 br<=40', mk2(-1, 1, 40)), ('chg1 br<=30', mk2(-1, 1, 30)),
                ('chg1 regime>=15', mk2(-1, 1, None, 15)), ('chg1 regime>=20', mk2(-1, 1, None, 20)), ('chg1 br<=40 regime>=15', mk2(-1, 1, 40, 15)),
                ('chg1.5 br<=40', mk2(-1, 1.5, 40)), ('chg2 br<=50', mk2(-1, 2, 50))):
    r = intraday(setup_dn, level_dn, -1, 1, 21, 1.5, 4, ex, **X()); rep('WLP ' + lab, r); print('    ', yrs(r))
for lab, rvm in (('BNC rv1', 1.0), ('BNC rv1.5', 1.5)):
    r = intraday(shift((C < LO20) & (CHGD <= -2) & (BRD[None, :] < 30)), PH, 1, 1, 21, rvm, 4, None, **X()); rep(lab, r); print('    ', yrs(r))
