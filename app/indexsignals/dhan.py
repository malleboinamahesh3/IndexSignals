"""Dhan Data API: credentials setup and the 5-year expired-options download.

Data: POST https://api.dhan.co/v2/charts/rollingoption - expired index options on a ROLLING basis: the strike is chosen
relative to spot each minute (ATM, ATM+1, ATM-1 ...), 1-minute candles with open/high/low/close, volume, OI, IV, the
strike actually used and spot. Since Nov-2026 Dhan allows ONE day per call (DH-905 otherwise); up to 5 years back, index options up to ATM+/-10.

Commands (from the app folder):  python -m indexsignals dhan setup      (Setup-Dhan.bat)
                                 python -m indexsignals dhan download   (Download-DhanData.bat)  [--wide] [--years N]
Credentials are kept only in settings.local.json (never committed, never printed).
Files: dhan_data/<INDEX>/<YYYY>/<YYYY-MM-DD>.csv.gz per day, all series (resumable), and at the end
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
PAUSE = 0.25                                 # seconds between calls (gentle on rate limits)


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
DATE_MODE = {"end": 1}       # Dhan (Nov-2026): ONE day per request. end = +1 -> toDate is the next day; 0 -> same day


def day_body(sym, strike, side, d):
    return body(sym, strike, side, d, d + timedelta(days=DATE_MODE["end"]))


def setup():
    print("Dhan Data API setup. Your Client ID and Access Token are saved ONLY in settings.local.json on this PC")
    print("(never sent to GitHub, never shown again). Find them in Dhan Web > Profile > DhanHQ Trading APIs.\n")
    cid = input("Dhan Client ID: ").strip()
    tok = input("Dhan Access Token (paste with right-click or Ctrl+V, then Enter): ").strip()
    os.system("cls" if os.name == "nt" else "clear")
    if not cid or not tok:
        print("Nothing saved - both values are needed."); return False
    config.save_local("dhan", {"client_id": cid, "access_token": tok})
    print("Saved. Testing with one small request (NIFTY ATM call, one day last month)...")
    return test()


def _recent_weekday(back=20):
    d = date.today() - timedelta(days=back)
    while d.weekday() >= 5: d -= timedelta(days=1)
    return d


def test():
    """one-day request; tries both date conventions (toDate = next day / same day) and remembers the one that works"""
    cid, tok = creds()
    if not cid or not tok:
        print("No Dhan credentials yet - run Setup-Dhan.bat."); return False
    err = None
    for back in (20, 21, 22, 27):
        d = _recent_weekday(back)
        for end in (1, 0):
            DATE_MODE["end"] = end
            js, err = _post(cid, tok, day_body("NIFTY", "ATM", "CALL", d))
            if err and ("401" in err or "403" in err): break
            r = rows(js, "CALL") if not err else []
            if r:
                config.save_local("dhan", {"date_end": end})
                print(f"Test OK: {len(r)} one-minute candles for {d}, e.g. {r[0][0]} strike {r[0][8]} close {r[0][4]} OI {r[0][6]}")
                return True
        if err and ("401" in err or "403" in err): break
    print(f"Test FAILED: {err}")
    print("Check: Data API subscription active, Client ID correct, token not expired (generate a new one in Dhan Web).")
    return False


# ------------------------------------------------------------------------------------------------ download
def trading_days(years):
    end = date.today() - timedelta(days=1); d = end - timedelta(days=int(365.25 * years)); out = []
    while d <= end:
        if d.weekday() < 5: out.append(d)
        d += timedelta(days=1)
    return list(reversed(out))                                            # newest first: useful data arrives early


def _write(path, data, header=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with gzip.open(tmp, "wt", newline="", encoding="utf-8") as f:
        wr = csv.writer(f); wr.writerow(header or (["time"] + FIELDS)); wr.writerows(data)
    os.replace(tmp, path)


def _day_path(sym, d):
    return os.path.join(OUT, sym, f"{d.year}", f"{d.isoformat()}.csv.gz")


def download(years=5, wide=False, syms=("NIFTY", "SENSEX"), daily=False):
    """daily=True (17-Dec, the scheduled morning task): only recent days, no combine step, and an EMPTY answer for a day in
    the last 7 days is NOT saved - Dhan may simply not have published it yet, so it is asked again next run (a saved
    empty file is never asked again). Returns the list of new days in daily mode."""
    cid, tok = creds()
    if not cid or not tok:
        print("No Dhan credentials yet - run Setup-Dhan.bat first."); return False
    if "date_end" not in config.local_settings().get("dhan", {}):           # first run (or old setup): find the format
        if not test(): return False
    DATE_MODE["end"] = int(config.local_settings().get("dhan", {}).get("date_end", 1))
    n = 10 if wide else 3
    strikes = ["ATM"] + [f"ATM{s}{i}" for i in range(1, n + 1) for s in ("+", "-")]
    days = trading_days(years)
    todo = [(sym, d) for d in days for sym in syms if not os.path.exists(_day_path(sym, d))]
    per = len(strikes) * 2
    print(f"Dhan download (one day per request): {len(syms)} indices x {len(days)} weekdays x {per} series; "
          f"{len(days) * len(syms) - len(todo)} days already done, {len(todo)} to fetch "
          f"(~{len(todo) * per * (PAUSE + 0.35) / 3600:.1f} hours). Newest days first.")
    print("You can close this window any time - running it again continues where it stopped.\n")
    os.makedirs(OUT, exist_ok=True)
    log = open(os.path.join(OUT, "download_log.txt"), "a", encoding="utf-8")
    t0 = time.time(); got = empty = bad = 0; new_days = []
    for i, (sym, d) in enumerate(todo, 1):
        data = []; failed = False
        for st in strikes:
            for side in ("CALL", "PUT"):
                js, err = _post(cid, tok, day_body(sym, st, side, d))
                if err and ("401" in err or "403" in err):
                    print(f"\nStopped: Dhan refused the token ({err[:120]}). Generate a new token and run Setup-Dhan.bat again.")
                    log.write(f"{datetime.now():%Y-%m-%d %H:%M} STOP token refused\n"); log.close(); return False
                if err:
                    failed = True; log.write(f"{sym} {d} {st} {side}: {err[:200]}\n")
                else:
                    data += [[side, st] + r for r in rows(js, side)]
                time.sleep(PAUSE)
        if failed: bad += 1; continue                                     # day retried next run
        if not data and daily and (date.today() - d).days <= 7:
            empty += 1; continue                                          # not published yet? ask again next run
        _write(_day_path(sym, d), data, ["side", "strike_pos", "time"] + FIELDS)   # holidays saved empty (not asked again)
        if data: got += 1; new_days.append(f"{sym} {d:%d-%b}")
        else: empty += 1
        if i % 5 == 0 or i == len(todo):
            el = time.time() - t0; eta = el / i * (len(todo) - i)
            print(f"  {i}/{len(todo)} days ({sym} {d})  with data {got}, holiday/empty {empty}, failed {bad} - about {eta / 3600:.1f} h left", flush=True)
    log.close()
    print(f"\nDownload finished: {got} days with data, {empty} empty (holidays, or before SENSEX weekly options existed), {bad} failed.")
    if bad: print("Failed days are retried if you run it again.")
    if daily: return new_days
    combine(syms)
    return True


def daily_task():
    """Scheduled every morning (Enable-AutoStart.bat registers it): fetch the last ~3 weeks of missing days, wide strikes.
    Telegram only when something needs you (token refused / no credentials) or when new days arrived."""
    from .telegram import Telegram
    tg = Telegram()
    def say(t):
        try:
            if tg.ready: tg.send(t)
        except Exception: pass
    cid, tok = creds()
    if not cid or not tok:
        say("📥 Dhan daily download: no Dhan credentials - run Setup-Dhan.bat."); return False
    r = download(years=0.06, wide=True, daily=True)
    if r is False:
        say("📥 Dhan daily download stopped: Dhan refused the token (it expires). Make a new token in Dhan Web and run "
            "Setup-Dhan.bat, the next morning's run then continues."); return False
    if r: say(f"📥 Dhan data added: {', '.join(r)}")
    return True


def combine(syms=("NIFTY", "SENSEX")):
    """one gz CSV per index / side / strike position, sorted by time"""
    out = os.path.join(OUT, "combined"); os.makedirs(out, exist_ok=True); total = 0
    for sym in syms:
        base = os.path.join(OUT, sym)
        if not os.path.isdir(base): continue
        series = {}
        for yr in sorted(os.listdir(base)):
            ydir = os.path.join(base, yr)
            if not os.path.isdir(ydir): continue
            for fn in sorted(os.listdir(ydir)):
                if not fn.endswith(".csv.gz"): continue
                with gzip.open(os.path.join(ydir, fn), "rt", encoding="utf-8") as f:
                    rd = csv.reader(f); next(rd, None)
                    for r in rd: series.setdefault((r[0], r[1]), {})[r[2]] = r[2:]
        for (side, st), m in series.items():
            _write(os.path.join(out, f"{sym}_{side}_{st}.csv.gz"), [m[k] for k in sorted(m)]); total += len(m)
    print(f"Combined files written to {out} ({total:,} one-minute rows).")


# ------------------------------------------------------------------------------------------------ stock options
# Stock options (OPTSTK, monthly expiry, ATM-3..ATM+3) only for the stock-days our stock strategies traded in the
# 5-year research (research/swing/needed_days.csv): ~750 days x 7 strikes, about an hour - not the whole market.
SCRIP_URLS = ["https://images.dhan.co/api-data/api-scrip-master-detailed.csv",
              "https://images.dhan.co/api-data/api-scrip-master.csv"]
NEEDED = os.path.join(config.ROOT, "research", "swing", "needed_days.csv")
STOCK_STRIKES = ["ATM"] + [f"ATM{s}{i}" for i in range(1, 4) for s in ("+", "-")]


def _col(header, *names):
    up = [h.strip().upper() for h in header]
    for n in names:
        if n in up: return up.index(n)
    return None


def stock_ids(refresh=False):
    """Dhan security ids of the F&O stocks' underlying (cached in dhan_data/stock_ids.json)."""
    path = os.path.join(OUT, "stock_ids.json")
    if os.path.exists(path) and not refresh:
        with open(path, encoding="utf-8") as f: return json.load(f)
    ids = {}
    for url in SCRIP_URLS:
        try:
            r = requests.get(url, timeout=120)
            if r.status_code != 200: continue
            rd = csv.reader(io.StringIO(r.content.decode("utf-8", "replace"))); hd = next(rd)
            # detailed file: option rows carry UNDERLYING_SECURITY_ID + UNDERLYING_SYMBOL
            iu, isym, iins = _col(hd, "UNDERLYING_SECURITY_ID"), _col(hd, "UNDERLYING_SYMBOL"), _col(hd, "INSTRUMENT", "SEM_INSTRUMENT_NAME")
            iex, iseg, iid, its, iser = (_col(hd, "EXCH_ID", "SEM_EXM_EXCH_ID"), _col(hd, "SEGMENT", "SEM_SEGMENT"),
                                         _col(hd, "SECURITY_ID", "SEM_SMST_SECURITY_ID"), _col(hd, "SYMBOL_NAME", "SEM_TRADING_SYMBOL"),
                                         _col(hd, "SERIES", "SEM_SERIES"))
            for row in rd:
                try:
                    if iu is not None and isym is not None and iins is not None and row[iins].strip() == "OPTSTK" and row[iex].strip() == "NSE":
                        ids.setdefault(row[isym].strip().upper(), int(float(row[iu])))
                    elif iex is not None and row[iex].strip() == "NSE" and row[iseg].strip() == "E" and (iser is None or row[iser].strip() == "EQ"):
                        ids.setdefault("EQ:" + row[its].strip().upper(), int(float(row[iid])))
                except (ValueError, IndexError):
                    continue
            if ids: break
        except requests.RequestException:
            continue
    out = {k: v for k, v in ids.items() if not k.startswith("EQ:")}
    for k, v in ids.items():
        if k.startswith("EQ:"): out.setdefault(k[3:], v)
    if out:
        os.makedirs(OUT, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f: json.dump(out, f)
    return out


def stock_body(sid, strike, side, d, variant):
    seg, ins = variant
    return {"exchangeSegment": seg, "interval": "1", "securityId": sid, "instrument": ins, "expiryFlag": "MONTH",
            "expiryCode": 1, "strike": strike, "drvOptionType": side, "requiredData": FIELDS,
            "fromDate": d.isoformat(), "toDate": (d + timedelta(days=DATE_MODE["end"])).isoformat()}


STOCK_VARIANTS = [("NSE_FNO", "OPTSTK"), ("NSE_EQ", "OPTSTK")]


def stocks_test():
    cid, tok = creds()
    if not cid or not tok:
        print("No Dhan credentials yet - run Setup-Dhan.bat."); return None
    DATE_MODE["end"] = int(config.local_settings().get("dhan", {}).get("date_end", 1))
    ids = stock_ids()
    if "RELIANCE" not in ids:
        print("Could not read Dhan's instrument list (scrip master) - check the internet connection and try again."); return None
    err = None
    for back in (20, 21, 22):
        d = _recent_weekday(back)
        for v in STOCK_VARIANTS:
            js, err = _post(cid, tok, stock_body(ids["RELIANCE"], "ATM", "CALL", d, v))
            if err and ("401" in err or "403" in err):
                print(f"Dhan refused the token ({err[:120]}) - run Setup-Dhan.bat with a new token."); return None
            r = rows(js, "CALL") if not err else []
            if r:
                config.save_local("dhan", {"stock_variant": list(v)})
                print(f"Stock options test OK ({v[0]}/{v[1]}): RELIANCE {d} {len(r)} candles, e.g. {r[0][0]} strike {r[0][8]} close {r[0][4]}")
                return v
    print(f"Stock options test FAILED: {err}")
    return None


def _stock_path(sym, d, side):
    return os.path.join(OUT, "STOCKS", sym, f"{d}_{side}.csv.gz")


def stocks_download():
    if not os.path.exists(NEEDED):
        print(f"List of needed days not found ({NEEDED}). Run Update-IndexSignals.bat to get it."); return False
    v = config.local_settings().get("dhan", {}).get("stock_variant")
    v = tuple(v) if v else stocks_test()
    if not v: return False
    cid, tok = creds(); ids = stock_ids()
    with open(NEEDED, encoding="utf-8") as f: need = list(csv.DictReader(f))
    todo = [r for r in need if not os.path.exists(_stock_path(r["sym"], r["date"], r["side"]))]
    miss = sorted({r["sym"] for r in todo if r["sym"] not in ids})
    print(f"Stock options for {len(need)} stock-days ({len(need) - len(todo)} already done, {len(todo)} to fetch, "
          f"~{len(todo) * len(STOCK_STRIKES) * (PAUSE + 0.35) / 60:.0f} minutes). You can stop and re-run any time.")
    if miss: print(f"  No Dhan id for: {', '.join(miss)} (skipped)")
    log = open(os.path.join(OUT, "download_log.txt"), "a", encoding="utf-8")
    got = empty = bad = 0; t0 = time.time()
    for i, r in enumerate(todo, 1):
        sym, side = r["sym"], r["side"]; d = date.fromisoformat(r["date"])
        if sym not in ids: continue
        data = []; failed = False
        for st in STOCK_STRIKES:
            js, err = _post(cid, tok, stock_body(ids[sym], st, side, d, v))
            if err and ("401" in err or "403" in err):
                print(f"\nStopped: Dhan refused the token ({err[:120]}). Run Setup-Dhan.bat with a new token, then this again.")
                log.close(); return False
            if err: failed = True; log.write(f"{sym} {d} {st} {side}: {err[:200]}\n")
            else: data += [[side, st] + x for x in rows(js, side)]
            time.sleep(PAUSE)
        if failed: bad += 1; continue
        _write(_stock_path(sym, r["date"], side), data, ["side", "strike_pos", "time"] + FIELDS)
        if data: got += 1
        else: empty += 1
        if i % 10 == 0 or i == len(todo):
            el = time.time() - t0
            print(f"  {i}/{len(todo)}  with data {got}, empty {empty}, failed {bad} - about {el / i * (len(todo) - i) / 60:.0f} min left", flush=True)
    log.close()
    print(f"\nStock options finished: {got} stock-days with data, {empty} empty, {bad} failed (re-run to retry).")
    return True


def main(args):
    cmd = args[0] if args else "download"
    if cmd == "setup": return setup()
    if cmd == "test": return test()
    if cmd == "combine": return combine()
    if cmd == "daily": return daily_task()
    if cmd == "stocks-test": return bool(stocks_test())
    if cmd == "stocks": return stocks_download()
    years = 5
    if "--years" in args: years = float(args[args.index("--years") + 1])
    syms = tuple(a.upper() for a in args if a.upper() in UNDERLYING) or ("NIFTY", "SENSEX")
    return download(years=years, wide="--wide" in args, syms=syms)
