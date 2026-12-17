"""Strategy plug-in base.

A strategy is one file in this folder with one class derived from Strategy. It says:
  * id, name, source, which indices, real ('live') or 'paper' per index
  * exit settings (premium stop %, trail step %, trail gap %)
  * entries(f, i)  -> signals at the 5-minute candle i that just closed (f = Frame for that index)
  * minute_entries(f, d, k) -> signals at minute k of day d (for event strategies such as Oops)
  * exit_now(f, i, pos) -> True when the strategy's own exit rule fires at 5-minute candle i
The engine (live) and the backtester call exactly these methods, so live alerts follow the tested rules.
Settings in settings.json -> "strategies" -> "<id>" can switch a strategy off, change its tier per index,
or override any attribute listed in `params`.
"""
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Signal:
    direction: int                    # +1 = buy call (CE), -1 = buy put (PE)
    reason: str                       # plain-English why, shown in the alert
    label: str = ""                   # e.g. "STRONG"
    index_stop: Optional[float] = None    # index level where the idea is wrong (exit if touched)
    index_target: Optional[float] = None  # optional index target
    stop_on_close: bool = False       # index stop checked on 1-minute closes instead of highs/lows
    extra: dict = field(default_factory=dict)


class Strategy:
    id = "base"
    name = "Base"
    source = ""
    indices = ("NIFTY", "SENSEX")
    tiers = {"NIFTY": "live", "SENSEX": "live"}   # 'live' -> Telegram alert, 'paper' -> dashboard only
    exits = {"NIFTY": (20, 8, 5), "SENSEX": (20, 8, 5)}  # premium stop %, trail step %, trail gap %
    uses_minutes = False              # True -> minute_entries() is called every minute
    first_k = 5                       # earliest entry minute (09:20 close = 4, 09:20 = 5)
    last_k = 345                      # latest entry minute (15:00)
    exit_k = 360                      # time exit (15:15)
    params = ()                       # attribute names that settings.json may override
    next_week_on_expiry = True        # on expiry day use next week's expiry (as tested)
    section = "index"                 # "index" or "scalp" (shown on its own dashboard tab)
    trail_ladder = None               # ((at %, lock %), ...) - replaces the step trail when set (scalps)
    premium_target = None             # take profit at +X% on the option (None = no fixed target)
    one_at_a_time = False             # True -> no new entry while this strategy has an open trade on the index

    def entries(self, f, i):
        return []

    def minute_entries(self, f, d, k):
        return []

    def exit_now(self, f, i, pos):
        return False

    # helpers
    @property
    def title(self):
        """How alerts show the strategy: scalps 'SC7M-Trend Momentum', others 'A1 <name>'."""
        return f"{self.id}-{self.name}" if getattr(self, "section", "") == "scalp" else f"{self.id} {self.name}"

    def tier(self, sym):
        return self.tiers.get(sym, "paper")

    def exit_rule(self, sym):
        return self.exits.get(sym, (20, 8, 5))


def fresh(arr, i):
    """True if the condition is true at i and was false at i-1."""
    return bool(arr[i]) and not (i > 0 and bool(arr[i - 1]))


SCALP_LADDER = ((5, 3), (8, 5), (10, 8), (15, 13), (20, 18))   # then every further +5% locks that level -2% (25->23 ...)


def trail_level(best, stop, step, gap, ladder=None):
    """Stop level in % from entry for the best % reached. Ladder: locks from the table, beyond its last row every +step%
    (default 5) moves the lock up by the same amount. Without a ladder: the step trail (at +step move to +step-gap, every
    +step). Below the first step: -stop."""
    if ladder:
        lv = -float(stop)
        for at, lock in ladder:
            if best >= at: lv = float(lock)
        last_at, last_lock = ladder[-1]; ex = float(step or 5)
        if best >= last_at + ex:
            lv = float(last_lock) + int((best - last_at) // ex) * ex
        return lv
    if step and best >= step:
        return float(int(best // step) * step - gap)
    return -float(stop)


SCALP_EXIT_DEFAULT = {"on": True, "stop": 20.0, "min_lock": 5.0, "lock_step": 5.0}


def scalp_exit_plan(cfg):
    """Your own stop-loss and minimum-profit lock for LIVE scalp trades (settings auto.scalp_exit).
    Once profit crosses min_lock%, the lock is min_lock% (back to it = sell). Each further +lock_step% beyond the next
    level raises the lock by lock_step%: e.g. min 5, step 5 -> +5% locks 5, +15% locks 10, +20% locks 15.
    Returns (stop, step, gap, ladder, target) or None when switched off."""
    c = {**SCALP_EXIT_DEFAULT, **(cfg or {})}
    if not c.get("on"): return None
    stop = max(1.0, float(c["stop"])); m = max(0.5, float(c["min_lock"])); s = max(0.5, float(c["lock_step"]))
    return stop, s, 0.0, ((m, m), (m + 2 * s, m + s)), None


OWN_EXIT_SCALPS = ("SC9", "SC10")   # keep their own tested exits: SC9 (index stop/target), SC10 (20/30/5); EX1 is not "SC"


def uses_scalp_exit(s):
    """14-Dec night (user): every scalp - live, paper and auto orders - follows your scalp exit settings, so paper results
    show what the strategy would earn with your real exits. Exceptions: OWN_EXIT_SCALPS and the EX expiry strategies."""
    return s.id.startswith("SC") and s.id not in OWN_EXIT_SCALPS


def scalp_exit_text(stop, ladder, step):
    m = ladder[0][1]
    return (f"Your exits: stop −{stop:g}% · once +{m:g}% is crossed, +{m:g}% is locked (falls back to it = sell) · "
            f"at +{m + 2 * step:g}% lock +{m + step:g}%, then every +{step:g}% (no fixed target)")


def trail_text(stop, step, gap, ladder=None):
    if ladder:
        return "Trail: " + ", ".join(f"+{a}%→+{b}%" for a, b in ladder) + f", then every +{step or 5:.0f}% (no fixed target)"
    return f"Trail: at +{step:.0f}% move stop to +{step - gap:.0f}%, then every +{step:.0f}%"
