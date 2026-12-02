"""python -m indexsignals backtest [years]  - downloads Kite 1-minute history (first time ~2 minutes, then only
new days), replays every strategy plug-in with the live rules, and writes reports/backtest_<date>.txt + trades CSV."""
import os
import sys
from datetime import datetime, timedelta

import pandas as pd

from . import config
from . import backtest as BT
from .frame import Frame
from .market import Market
from .strategies import load_all


def main(argv):
    years = float(argv[0]) if argv else 5
    from .auth import get_client
    config.ensure_folders()
    mk = Market(get_client())
    now = config.now_ist().replace(tzinfo=None)
    start = (now - timedelta(days=int(365 * years) + 40)).replace(hour=9, minute=0, second=0, microsecond=0)
    print(f"Updating 1-minute history from {start:%d-%b-%Y} (first run takes a few minutes)...")
    for sym in mk.SYMS:
        have = mk.store.load(sym, start)
        frm = start if len(have) == 0 or have.index[0] > start + timedelta(days=7) else have.index[-1].to_pydatetime().replace(hour=0, minute=0)
        rows = mk._fetch(sym, frm, now)
        mk.store.save(sym, rows)
        print(f"  {sym}: +{len(rows)} candles")
    data = {s: mk._clean(mk.store.load(s, start), now) for s in mk.SYMS}
    F = {n: Frame(n, data[n], data["VIX"]) for n in config.INDICES}
    F["NIFTY"].other, F["SENSEX"].other = F["SENSEX"], F["NIFTY"]
    strategies = load_all(config.load_settings())
    rows, trades = [], []
    for s in strategies:
        for n in s.indices:
            t = BT.run(s, F[n]); trades.append(t)
            rows.append(dict(id=s.id, strategy=s.name, index=n, tier=s.tier(n), **BT.summary(t, len(F[n].days))))
    R = pd.DataFrame(rows)
    R["_o"] = R.tier.map({"live": 0, "paper": 1}); R = R.sort_values(["_o", "win%"], ascending=[True, False]).drop(columns="_o")
    days = len(F["NIFTY"].days)
    head = (f"IndexSignals backtest  {now:%d-%b-%Y %H:%M}  |  {F['NIFTY'].days[0]:%d-%b-%Y} to {F['NIFTY'].days[-1]:%d-%b-%Y} ({days} days)\n"
            f"Option prices modelled (Black-Scholes on India VIX). Rs per lot after 0.3% slippage each way and Rs 60 charges.\n")
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 45)
    text = head + "\n" + R.round(1).to_string(index=False)
    print("\n" + text)
    stamp = now.strftime("%Y%m%d_%H%M")
    path = os.path.join(config.REPORTS, f"backtest_{stamp}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    pd.concat(trades).to_csv(os.path.join(config.REPORTS, f"backtest_trades_{stamp}.csv"), index=False)
    print(f"\nSaved: {path}")
