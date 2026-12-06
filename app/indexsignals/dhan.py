"""Dhan Data API: credentials setup and the 5-year expired-options download.

Data: POST https://api.dhan.co/v2/charts/rollingoption - expired index options on a ROLLING basis: the strike is chosen
relative to spot each minute (ATM, ATM+1, ATM-1 ...), 1-minute candles with open/high/low/close, volume, OI, IV, the
strike actually used and spot. Up to 30 days per call, up to 5 years back, index options up to ATM+/-10.

Commands (from the app folder):  python -m indexsignals dhan setup      (Setup-Dhan.bat)
                                 python -m indexsignals dhan download   (Download-DhanData.bat)  [--wide] [--years N]
Credentials are kept only in settings.local.json (never committed, never printed).
Files: dhan_data/<INDEX>/<CALL|PUT>_<ATM+n>/<YYYY-MM-DD>.csv.gz per 30-day window (resumable), and at the end
       dhan_data/combined/<INDEX>_<CALL|PUT>_<ATM+n>.csv.gz (one file per series) - dhan_data/ is not sent to GitHub.
"""
import csv
import gzip
import io
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

import requests

from . import config

URL = "https://api.dhan.co/v2/charts/rollingoption"
UNDERLYING = {"NIFTY": ("NSE_FNO", 13), "SENSEX": ("BSE_FNO", 51)}     # Dhan security ids of the indices
FIELDS = ["open", "high", "low", "close", "volume", "oi", "iv", "strike", "spot"]
OUT = os.path.join(config.ROOT, "dhan_data")
IST = timezone(timedelta(hours=5, minutes=30))
WINDOW = 30                                  # days per call (Dhan: up to 30)
PAUSE = 0.6                                  # seconds between calls (gentle on rate limits)


def creds():
    d = config.local_settings().get("dhan", {})
    return d.get("client_id"), d.get("access_token")


def _post(cid, tok, body, tries=5):
    h = {"Accept": "application/json", "Content-Type": "application/json", "access-token": tok, "client-id": str(cid)}
    for i in range(tries):
        try:
            r = requests.post(URL, headers=h, data=json.dumps(body), timeout=60)
        except requests.RequestException as ex:
            time.sleep(5 * (i + 1)); last = f"network: {type(ex).__name__}"; continue
        if r.status_code == 200:
            try: return r.json(), None
            except ValueError: return None, "reply was not JSON"
        last = f"HTTP {r.status_code}: {r.text[:200]}"
        if r.status_code in (401, 403): return None, last            # bad / expired token: no point retrying
        if r.status_code == 400: return None, last                   # bad request (e.g. no data for that window)
        time.sleep(10 * (i + 1) if r.status_code == 429 else 3 * (i + 1))
    return None, last


def body(sym, strike, side, frm, to):
    seg, sid = UNDERLYING[sym]
    return {"exchangeSegment": seg, "interval": "1", "securityId": sid, "instrument": "OPTIDX", "expiryFlag": "WEEK",
            "expiryCode": 1, "strike": strike, "drvOptionType": side, "requiredData": FIELDS,
            "fromDate": frm.isoformat(), "toDate": to.isoformat()}


def rows(js, side):
    """Dhan reply -> list of rows [time_IST, open, high, low, close, volume, oi, iv, strike, spot]"""
    data = (js or {}).get("data") or {}
    part = data.get("ce" if side == "CALL" else "pe") or {}
    ts = part.get("timestamp") or []
    out = []
    for i, t in enumerate(ts):
        row = [datetime.fromtimestamp(int(t), IST).strftime("%Y-%m-%d %H:%M")]
        for f in FIELDS:
            arr = part.get(f) or part.get("open_interest" if f == "oi" else f) or []
            row.append(arr[i] if i < len(arr) else "")
        out.append(row)
    return out


# ------------------------------------------------------------------------------------------------ setup
def setup():
    print("Dhan Data API setup. Your Client ID and Access Token are saved ONLY in settings.local.json on this PC")
    print("(never sent to GitHub, never shown again). Find them in Dhan Web > Profile > DhanHQ Trading APIs.\n")
    cid = input("Dhan Client ID: ").strip()
    tok = input("Dhan Access Token (paste with right-click or Ctrl+V, then Enter): ").strip()
    os.system("cls" if os.name == "nt" else "clear")
    if not cid or not tok:
        print("Nothing saved - both values are needed."); return False
    config.save_local("dhan", {"client_id": cid, "access_token": tok})
    print("Saved. Testing with one small request (NIFTY ATM call, a few days last month)...")
    return test()


def test():
    cid, tok = creds()
    if not cid or not tok:
        print("No Dhan credentials yet - run Setup-Dhan.bat."); return False
    to = date.today() - timedelta(days=20); frm = to - timedelta(days=5)
    js, err = _post(cid, tok, body("NIFTY", "ATM", "CALL", frm, to))
    if err:
        print(f"Test FAILED: {err}")
        print("Check: Data API subscription active, Client ID correct, token not expired (generate a new one in Dhan Web).")
        return False
    r = rows(js, "CALL")
    print(f"Test OK: {len(r)} one-minute candles received" + (f", e.g. {r[0][0]} strike {r[0][8]} close {r[0][4]}" if r else ""))
    return bool(r)


# ------------------------------------------------------------------------------------------------ download
def windows(years):
    end = date.today() - timedelta(days=1); start = end - timedelta(days=int(365.25 * years))
    w = []; a = start
    while a <= end:
        b = min(a + timedelta(days=WINDOW - 1), end); w.append((a, b)); a = b + timedelta(days=1)
    return list(reversed(w))                                              # newest first: useful data arrives early


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with gzip.open(tmp, "wt", newline="", encoding="utf-8") as f:
        wr = csv.writer(f); wr.writerow(["time"] + FIELDS); wr.writerows(data)
    os.replace(tmp, path)


def download(years=5, wide=False, syms=("NIFTY", "SENSEX")):
    cid, tok = creds()
    if not cid or not tok:
        print("No Dhan credentials yet - run Setup-Dhan.bat first."); return False
    n = 10 if wide else 3
    strikes = ["ATM"] + [f"ATM{s}{i}" for i in range(1, n + 1) for s in ("+", "-")]
    wins = windows(years)
    jobs = [(sym, st, side, a, b) for sym in syms for st in strikes for side in ("CALL", "PUT") for a, b in wins]
    todo = [j for j in jobs if not os.path.exists(_path(*j))]
    print(f"Dhan download: {len(syms)} indices x {len(strikes)} strikes x 2 sides x {len(wins)} windows = {len(jobs)} files; "
          f"{len(jobs) - len(todo)} already done, {len(todo)} to fetch (~{len(todo) * (PAUSE + 0.8) / 60:.0f} min).")
    print("You can close this window any time - running it again continues where it stopped.\n")
    log = open(os.path.join(OUT, "download_log.txt") if os.path.isdir(OUT) else _mk_log(), "a", encoding="utf-8")
    t0 = time.time(); got = empty = bad = 0
    for i, (sym, st, side, a, b) in enumerate(todo, 1):
        js, err = _post(cid, tok, body(sym, st, side, a, b))
        if err and ("401" in err or "403" in err):
            print(f"\nStopped: Dhan refused the token ({err[:120]}). Generate a new token and run Setup-Dhan.bat again.")
            log.write(f"{datetime.now():%Y-%m-%d %H:%M} STOP token refused\n"); log.close(); return False
        data = rows(js, side) if not err else []
        if err: bad += 1; log.write(f"{sym} {st} {side} {a}..{b}: {err[:200]}\n")
        elif not data: empty += 1
        else: got += 1
        if not err: _write(_path(sym, st, side, a, b), data)              # empty windows saved too (no re-asking)
        if i % 20 == 0 or i == len(todo):
            el = time.time() - t0; eta = el / i * (len(todo) - i)
            print(f"  {i}/{len(todo)}  with data {got}, empty {empty}, failed {bad}  - about {eta / 60:.0f} min left", flush=True)
        time.sleep(PAUSE)
    log.close()
    print(f"\nDownload finished: {got} windows with data, {empty} empty (e.g. before SENSEX weekly options existed), {bad} failed.")
    if bad: print("Failed windows are retried if you run it again.")
    combine(syms, strikes)
    return True


def _mk_log():
    os.makedirs(OUT, exist_ok=True); return os.path.join(OUT, "download_log.txt")


def _path(sym, st, side, a, b):
    return os.path.join(OUT, sym, f"{side}_{st}", f"{a.isoformat()}.csv.gz")


def combine(syms=("NIFTY", "SENSEX"), strikes=None):
    """one gz CSV per index / side / strike, sorted by time, no duplicates"""
    out = os.path.join(OUT, "combined"); os.makedirs(out, exist_ok=True); total = 0
    for sym in syms:
        base = os.path.join(OUT, sym)
        if not os.path.isdir(base): continue
        for series in sorted(os.listdir(base)):
            if strikes and series.split("_", 1)[1] not in strikes: continue
            seen = {}
            for fn in sorted(os.listdir(os.path.join(base, series))):
                if not fn.endswith(".csv.gz"): continue
                with gzip.open(os.path.join(base, series, fn), "rt", encoding="utf-8") as f:
                    rd = csv.reader(f); next(rd, None)
                    for r in rd: seen[r[0]] = r
            if not seen: continue
            _write(os.path.join(out, f"{sym}_{series}.csv.gz"), [seen[k] for k in sorted(seen)]); total += len(seen)
    print(f"Combined files written to {out} ({total:,} one-minute rows).")


def main(args):
    cmd = args[0] if args else "download"
    if cmd == "setup": return setup()
    if cmd == "test": return test()
    if cmd == "combine": return combine()
    years = 5
    if "--years" in args: years = float(args[args.index("--years") + 1])
    syms = tuple(a.upper() for a in args if a.upper() in UNDERLYING) or ("NIFTY", "SENSEX")
    return download(years=years, wide="--wide" in args, syms=syms)
