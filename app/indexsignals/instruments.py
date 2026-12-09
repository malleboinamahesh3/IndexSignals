"""Option contracts: daily download of NFO (NIFTY) and BFO (SENSEX) instruments, expiry choice and strikes."""
import json
import os
from datetime import date, datetime

from . import config


class Options:
    def __init__(self, kite, today=None):
        self.kite = kite
        self.today = today or config.now_ist().date()
        self.by_key = {}        # (index, expiry, strike, 'CE'/'PE') -> instrument row
        self.expiries = {}      # index -> sorted list of expiry dates
        self.lot = {}

    def load(self):
        cache = os.path.join(config.ROOT, f"instruments_{self.today:%Y%m%d}.json")
        rows = None
        if os.path.exists(cache):
            with open(cache, encoding="utf-8") as f:
                rows = json.load(f)
        if rows is None:
            rows = []
            for sym, info in config.INDICES.items():
                for r in self.kite.instruments(info["options_exchange"]):
                    if r.get("name") == info["name"] and r.get("instrument_type") in ("CE", "PE") and r.get("segment", "").endswith("-OPT"):
                        rows.append({k: r[k] for k in ("tradingsymbol", "exchange", "expiry", "strike", "instrument_type", "lot_size", "tick_size")} | {"index": sym})
            with open(cache, "w", encoding="utf-8") as f:
                json.dump(rows, f)
            for old in os.listdir(config.ROOT):              # keep only today's file
                if old.startswith("instruments_") and old != os.path.basename(cache):
                    try: os.remove(os.path.join(config.ROOT, old))
                    except OSError: pass
        exps = {}; self.lot_by_exp = {}
        for r in rows:
            e = datetime.strptime(r["expiry"], "%Y-%m-%d").date()
            if e < self.today: continue
            self.by_key[(r["index"], e, float(r["strike"]), r["instrument_type"])] = r
            exps.setdefault(r["index"], set()).add(e)
            self.lot_by_exp[(r["index"], e)] = int(float(r["lot_size"]))
        self.expiries = {k: sorted(v) for k, v in exps.items()}
        # 09-Dec fix: lot sizes differ by expiry (SENSEX 20 now, 25 from Jan-2027). Default = nearest expiry's lot,
        # not the last row read (which was a far expiry -> SENSEX showed 25).
        self.lot = {k: self.lot_by_exp[(k, v[0])] for k, v in self.expiries.items()}
        return self

    def lot_for(self, index, expiry):
        return self.lot_by_exp.get((index, expiry), self.lot.get(index, 1))

    def expiry_for(self, index, next_week_on_expiry=True):
        ex = self.expiries.get(index, [])
        if not ex: return None
        if ex[0] == self.today and next_week_on_expiry and len(ex) > 1:
            return ex[1]
        return ex[0]

    def contract(self, index, expiry, strike, opt_type):
        return self.by_key.get((index, expiry, float(strike), opt_type))

    def pick(self, index, spot, direction, next_week_on_expiry=True):
        """At-the-money and one-step in-the-money contracts for a call (direction +1) or put (-1)."""
        step = config.INDICES[index]["step"]
        expiry = self.expiry_for(index, next_week_on_expiry)
        atm = round(spot / step) * step
        typ = "CE" if direction > 0 else "PE"
        itm = atm - step if direction > 0 else atm + step
        out = {}
        for label, k in (("ATM", atm), ("ITM", itm)):
            c = self.contract(index, expiry, k, typ)
            if c: out[label] = c
        return expiry, out


def quote_name(row):
    return f"{row['exchange']}:{row['tradingsymbol']}"
