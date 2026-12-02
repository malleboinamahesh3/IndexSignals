"""Fake Kite client serving the 5-year study data, for offline tests."""
import pickle, sys
from datetime import datetime
import pandas as pd
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..', 'scripts')); import study2  # noqa
SP = __import__('os').environ.get('RESEARCH_DATA', 'research_data')


class FakeKite:
    def __init__(self, now):
        self.now = now
        mN = pickle.load(open(f'{SP}/mk5_NIFTY.pkl', 'rb')); mS = pickle.load(open(f'{SP}/mk5_SENSEX.pkl', 'rb'))
        vix = mN.vix * 100
        v = pd.DataFrame({"o": vix, "h": vix, "l": vix, "c": vix})
        self.data = {256265: mN.m, 265: mS.m, 264969: v}
        self.calls = 0

    def historical(self, token, interval, start, end, oi=False):
        self.calls += 1
        df = self.data[token]
        df = df[(df.index >= pd.Timestamp(start)) & (df.index <= pd.Timestamp(min(end, self.now.replace(tzinfo=None))))]
        if interval == "day":
            g = df.groupby(df.index.normalize()).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"))
            g["c"] = g["c"] + 7.0          # pretend the official close differs from the last candle
            return [(t.to_pydatetime(), r.o, r.h, r.l, r.c, 0.0) for t, r in g.iterrows()]
        return [(t.to_pydatetime(), r.o, r.h, r.l, r.c, 0.0) for t, r in df.iterrows()]

    def ltp(self, names):
        out = {}
        for n, tok in (("NSE:NIFTY 50", 256265), ("BSE:SENSEX", 265), ("NSE:INDIA VIX", 264969)):
            if n in names:
                df = self.data[tok]; out[n] = float(df[df.index <= pd.Timestamp(self.now.replace(tzinfo=None))].c.iloc[-1])
        return out


# ---------------- option support for replay tests
import numpy as np
from datetime import date, timedelta
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'app'))
from indexsignals import optionmodel as OM


class FakeKiteOptions(FakeKite):
    def __init__(self, now):
        super().__init__(now)
        self.opt = {}

    def _price(self, tok):
        df = self.data[tok]; t = pd.Timestamp(self.now.replace(tzinfo=None)).floor('min')
        s = df[df.index <= t]
        return float(s.c.iloc[-1])

    def instruments(self, exchange):
        idx = "NIFTY" if exchange == "NFO" else "SENSEX"; tok = 256265 if idx == "NIFTY" else 265
        day = self.now.date(); spot = self._price(tok); step = OM.STEP[idx]
        exps = []
        d = day
        while len(exps) < 3:
            if d.weekday() == OM.expiry_weekday(idx, d): exps.append(d)
            d += timedelta(days=1)
        rows = []
        for e in exps:
            for k in np.arange(round(spot / step) * step - 40 * step, round(spot / step) * step + 41 * step, step):
                for typ in ("CE", "PE"):
                    ts = f"{idx}{e:%y%m%d}{int(k)}{typ}"
                    self.opt[f"{exchange}:{ts}"] = (idx, e, float(k), typ)
                    rows.append(dict(tradingsymbol=ts, exchange=exchange, expiry=f"{e:%Y-%m-%d}", strike=str(float(k)), instrument_type=typ,
                                     lot_size=str(OM.LOT[idx]), tick_size="0.05", name=idx, segment=f"{exchange}-OPT"))
        return rows

    def _opt_price(self, name):
        idx, e, k, typ = self.opt[name]
        spot = self._price(256265 if idx == "NIFTY" else 265); vix = self._price(264969)
        now = self.now.replace(tzinfo=None)
        mins_left = max(0, (15 * 60 + 30) - (now.hour * 60 + now.minute))
        days = (e - now.date()).days
        tt = max((days * 5 / 7 + 0.5 * mins_left / 375) / 252, 0.02 / 365)
        return float(OM.bs(np.array([spot]), k, tt, max(vix / 100, 0.08) * 1.05, typ == "CE")[0])

    def ltp(self, names):
        out = super().ltp([n for n in names if n not in self.opt])
        for n in names:
            if n in self.opt: out[n] = round(self._opt_price(n), 2)
        return out

    def quote(self, names):
        out = {}
        for n in names:
            p = self._opt_price(n)
            out[n] = {"last_price": round(p, 2), "depth": {"buy": [{"price": round(p * 0.998, 2)}], "sell": [{"price": round(p * 1.002, 2)}]}, "oi": 1000}
        return out
