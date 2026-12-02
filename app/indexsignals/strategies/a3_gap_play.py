from .base import Strategy, Signal


class A3GapPlay(Strategy):
    """At 09:20 note the at-the-money call and put prices; buy whichever first rises 50% from that price.
    Live: real option prices from Kite. Backtest: modelled prices."""
    id = "A3"; name = "Gap play (ATM option +50% from 09:20)"
    source = "YouTube 9IADhg-bMSg (NIFTY 64.7% win over 5 years)"
    indices = ("NIFTY",)
    tiers = {"NIFTY": "live"}
    exits = {"NIFTY": (25, 10, 6)}
    uses_minutes = True
    uses_option_prices = True
    next_week_on_expiry = False
    mark_k = 5                                     # 09:20
    rise = 0.5

    def minute_entries(self, f, d, k):
        """The engine supplies f.option_marks[d] = {'CE': (strike, price_at_mark, price_now), 'PE': (...)}."""
        marks = getattr(f, "option_marks", {}).get(d)
        if not marks or k <= self.mark_k or f.memory.get("gap", {}).get(d):
            return []
        for side, s in (("CE", 1), ("PE", -1)):
            strike, p0, p = marks[side]
            if p0 > 0 and p >= p0 * (1 + self.rise):
                f.memory.setdefault("gap", {})[d] = True
                return [Signal(s, f"{int(strike)} {side} rose {p / p0 - 1:.0%} from its 09:20 price {p0:.1f}", extra={"strike": strike})]
        return []
