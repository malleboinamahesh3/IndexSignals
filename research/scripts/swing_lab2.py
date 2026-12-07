exec(open('swing_edge.py').read().split("ALL = np.isfinite")[0])
f = open('/home/claude/work/swing/lab2.txt', 'w')
br = BREADTH15[None, :]
over = -CHG15 / np.maximum(ATR, 0.5)             # rank: biggest fall vs normal range
Z0 = np.zeros_like(near_hi)
EX = {'next 09:20': dict(maxdays=1, exit_bar=0, stop=50),
      'next 09:45': dict(maxdays=1, exit_bar=5, stop=40),
      'next day trail': dict(maxdays=1, stop=30, trail=((10, 3), (20, 12), (30, 22), (50, 40))),
      '2d trail': dict(maxdays=2, stop=30, trail=((10, 3), (20, 12), (30, 22), (50, 40))),
      '3d trail': dict(maxdays=3, stop=30, trail=((10, 3), (20, 12), (30, 22), (50, 40))),
      '3d stop35 tgt30': dict(maxdays=3, stop=35, target=30),
      '3d time only': dict(maxdays=3, stop=60)}
for lab, m in (('SR 55d chg<=-2 rv1-2.5 br<30', (C15 < LO55) & (CHG15 <= -2) & (rvol >= 1) & (rvol < 2.5) & (br < 30)),
               ('SR 20d chg<=-2 rv1-2.5 br<30', (C15 < LO20) & (CHG15 <= -2) & (rvol >= 1) & (rvol < 2.5) & (br < 30)),
               ('SR 55d chg<=-2 rv>=1 br<40', (C15 < LO55) & (CHG15 <= -2) & (rvol >= 1) & (br < 40)),
               ('SR 55d chg<=-3 rv>=1 any breadth', (C15 < LO55) & (CHG15 <= -3) & (rvol >= 1))):
    for el, kw in EX.items():
        rep(f'{lab} | {el}', run((m, None), 3, over, **kw), f)
