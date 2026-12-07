import sys; exec(open('swing_lib.py').read())
f = open('/home/claude/work/swing/lab1.txt', 'w')
near_hi = (H15 - C15) / C15 * 100 <= 0.5; near_lo = (C15 - L15) / C15 * 100 <= 0.5
rvol = V15 / (AVGV * FRAC)
up = C15 > SMA50; dn = C15 < SMA50
rk = np.abs(CHG15) / np.maximum(ATR, 0.5)
# --- BT: BTST close strength
for chg in (2.0, 3.0):
    for rv in (1.5, 2.5):
        sc = (CHG15 >= chg) & near_hi & (rvol >= rv) & (C15 > HI20) & up
        sp = (CHG15 <= -chg) & near_lo & (rvol >= rv) & (C15 < LO20) & dn
        for lab, kw in (('next 09:20', dict(maxdays=1, exit_bar=0, stop=40)),
                        ('next 10:15', dict(maxdays=1, exit_bar=11, stop=30)),
                        ('next day stop30 tgt40', dict(maxdays=1, stop=30, target=40)),
                        ('3 days stop30 tgt50', dict(maxdays=3, stop=30, target=50)),
                        ('3 days stop30 trail', dict(maxdays=3, stop=30, trail=((20, 5), (30, 15), (40, 25), (60, 45))))):
            rep(f'BT chg{chg} rv{rv} {lab} CE', run((sc, None), 3, rk, **kw), f)
            rep(f'BT chg{chg} rv{rv} {lab} PE', run((sp, None), 3, rk, **{**kw}), f) if False else None
            r = run((np.zeros_like(sc), sp), 3, rk, **kw); rep(f'BT chg{chg} rv{rv} {lab} PE', r, f)
