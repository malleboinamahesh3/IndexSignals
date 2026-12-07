exec(open('swing_edge.py').read().split("ALL = np.isfinite")[0])
LO10 = prior(roll(L, 10, 'min')); HI10 = prior(roll(H, 10, 'max'))
br = BREADTH15[None, :]
for lowN, lab in ((LO20, '20d'), (LO55, '55d')):
    for rv in (1.0, 1.5, 2.5):
        for chg in (-1, -2, -3):
            stats(f'below {lab} low, chg<={chg}, rv>={rv}', (C15 < lowN) & (rvol >= rv) & (CHG15 <= chg))
stats('below 55d low rv1.5 & >SMA200', (C15 < LO55) & (rvol >= 1.5) & (C15 > SMA200))
stats('below 55d low rv1.5 & <SMA200', (C15 < LO55) & (rvol >= 1.5) & (C15 < SMA200))
stats('below 55d low rv1.5 & breadth<30', (C15 < LO55) & (rvol >= 1.5) & (br < 30))
stats('below 55d low rv1.5 & breadth>=30', (C15 < LO55) & (rvol >= 1.5) & (br >= 30))
stats('below 55d low rv1.5 & near low', (C15 < LO55) & (rvol >= 1.5) & near_lo)
stats('below 55d low rv1.5 & bounced >0.5% off low', (C15 < LO55) & (rvol >= 1.5) & ((C15 - L15) / C15 * 100 > 0.5))
stats('below 55d low rv1.5 & 3rd+ red day', (C15 < LO55) & (rvol >= 1.5) & (prior(C) < prior(PC)) & (prior(prior(C)) < prior(prior(PC))))
stats('below 55d low, RSI14p<30', (C15 < LO55) & (RSI14p < 30))
stats('ANY stock down 4%+ rv2', (CHG15 <= -4) & (rvol >= 2))
stats('ANY stock down 4%+ rv2 near low', (CHG15 <= -4) & (rvol >= 2) & near_lo)
stats('above 55d high rv1.5 (mirror, short)', (C15 > HI55) & (rvol >= 1.5), -1)
stats('above 20d high chg>=3 rv2.5 (mirror short)', (C15 > HI20) & (rvol >= 2.5) & (CHG15 >= 3), -1)
stats('breadth<20 day: all stocks long', ALL & (br < 20))
stats('breadth<20 day: stocks below 20d low', ALL & (br < 20) & (C15 < LO20))
stats('breadth>80 day: all stocks short', ALL & (br > 80), -1)
