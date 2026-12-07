exec(open('swing_lab4.py').read().split("for lab, ex in")[0])
f = open('/home/claude/work/swing/lab5.txt', 'w')
CHGD = (C / PC - 1) * 100; BRD = np.nanmean(CHGD > 0, 0) * 100
def shift(a): b = np.zeros_like(a); b[:, 1:] = a[:, :-1]; return b
for lowN, nm in ((LO55, '55d'), (LO20, '20d')):
    for brmax in (30, 101):
        sr = shift((C < lowN) & (CHGD <= -2) & (BRD[None, :] < brmax))
        for lvl, ln in ((PH, 'prev high'), (PC, 'prev close')):
            for xl, xx in (('X22/60', X()), ('X22 2d', X(tgt=None, md=1, eb=72))):
                rep(f'CALL bounce {nm} br<{brmax} reclaim {ln} {xl}', intraday(sr, lvl, 1, 1, 21, 1.0, 4, None, **xx), f)
