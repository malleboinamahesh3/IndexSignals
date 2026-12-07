exec(open('swing_lab3.py').read().split("INTRA = dict")[0])
f = open('/home/claude/work/swing/lab4.txt', 'w')
LAD = tuple((s, s - 6) for s in range(10, 200, 10))
LAD8 = tuple((s, s - 8) for s in range(12, 200, 10))
def X(stop=22, tgt=60, lad=LAD, eb=69, md=0): return dict(maxdays=md, stop=stop, target=tgt, trail=lad, exit_bar=eb)
setup_up = (prior(C) >= HI20 * 0.97) & (prior(C) > SMA50) & (SMA50 > SMA200)
setup_dn = (prior(C) <= LO20 * 1.03) & (prior(C) < SMA50) & (SMA50 < SMA200)
level_up = np.fmax(HI20, PH); level_dn = np.fmin(LO20, PL)
def mk(side, chg=None, brd=None, near=None):
    def e(i, d, b):
        c = C5[i, d, b]; ch = (c / PC[i, d] - 1) * 100
        if chg is not None and side * ch < chg: return False
        if brd is not None and (br_b[d, b] < brd if side > 0 else br_b[d, b] > 100 - brd): return False
        if near is not None:
            ext = np.nanmax(H5[i, d, :b + 1]) if side > 0 else np.nanmin(L5[i, d, :b + 1])
            if abs(ext - c) / c * 100 > near: return False
        return True
    return e
for lab, ex in (('chg1', mk(-1, 1)), ('chg1.5 br40', mk(-1, 1.5, 60)), ('chg1 near0.5', mk(-1, 1, None, 0.5)), ('none', None)):
    for xl, xx in (('X22/60', X()), ('X15/60', X(15)), ('X22 lad8', X(lad=LAD8)), ('X22 no tgt 2d', X(tgt=None, md=1, eb=72))):
        rep(f'PUT WL breakdown rv1.5 {lab} {xl}', intraday(setup_dn, level_dn, -1, 1, 21, 1.5, 4, ex, **xx), f)
for lab, ex in (('chg1.5 br60', mk(1, 1.5, 60)), ('chg2 near0.5 br60', mk(1, 2, 60, 0.5)), ('chg1 near0.5', mk(1, 1, None, 0.5))):
    for xl, xx in (('X22/60', X()), ('X15/60', X(15)), ('X22 lad8', X(lad=LAD8))):
        rep(f'CALL WL breakout rv2 {lab} {xl}', intraday(setup_up, level_up, 1, 1, 21, 2.0, 4, ex, **xx), f)
