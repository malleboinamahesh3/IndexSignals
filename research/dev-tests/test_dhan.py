"""Dhan downloader tests with a fake Dhan server (no internet, no real credentials).
Run:  python research/dev-tests/test_dhan.py"""
import gzip, csv, json, os, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from datetime import date


def check(name, ok, info=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {info}")
    if not ok: check.failed += 1
check.failed = 0

T = tempfile.mkdtemp()
os.environ["INDEXSIGNALS_HOME"] = T
from indexsignals import config, dhan
config.ROOT = T; config.LOCAL_SETTINGS = os.path.join(T, "settings.local.json"); dhan.OUT = os.path.join(T, "dhan_data")
dhan.PAUSE = 0
calls = []; mode = {"x": "ok"}


class R:
    def __init__(self, code, js): self.status_code = code; self._js = js; self.text = json.dumps(js)
    def json(self): return self._js


def fake_post(url, headers, data, timeout):
    b = json.loads(data); calls.append((headers, b))
    if mode["x"] == "401": return R(401, {"errorCode": "DH-901", "errorMessage": "Invalid token"})
    span = (date.fromisoformat(b["toDate"]) - date.fromisoformat(b["fromDate"])).days
    if span != 1: return R(400, {"errorType": "Input_Exception", "errorCode": "DH-905", "errorMessage": "Missing required fields"})
    if b["exchangeSegment"] == "BSE_FNO" and b["fromDate"] < "2026-10-01": return R(200, {"data": {"ce": None, "pe": None}})
    side = "ce" if b["drvOptionType"] == "CALL" else "pe"
    from datetime import datetime, timedelta, timezone
    d0 = date.fromisoformat(b["fromDate"])
    t0 = int(datetime(d0.year, d0.month, d0.day, 9, 15, tzinfo=timezone(timedelta(hours=5, minutes=30))).timestamp())
    part = {"timestamp": [t0, t0 + 60], "open": [100, 101], "high": [102, 103], "low": [99, 100], "close": [101, 102],
            "volume": [5000, 6000], "oi": [120000, 121000], "iv": [12.5, 12.6], "strike": [25700, 25700], "spot": [25712.3, 25715.1]}
    return R(200, {"data": {side: part, ("pe" if side == "ce" else "ce"): None}})


dhan.requests.post = fake_post
config.save_local("dhan", {"client_id": "1000000001", "access_token": "SECRET-TOKEN"})
dhan.DATE_MODE["end"] = 0
ok = dhan.test()
check("T0 test finds the working date format and remembers it", config.local_settings()["dhan"].get("date_end") == 1)
h, b = calls[-1]
check("T1 test call: headers carry token + client id, body as documented",
      ok and h["access-token"] == "SECRET-TOKEN" and h["client-id"] == "1000000001" and b["strike"] == "ATM"
      and b["instrument"] == "OPTIDX" and b["securityId"] == 13 and b["interval"] == "1" and "oi" in b["requiredData"])
calls.clear()
dhan.download(years=0.25)
n1 = len(calls)
f = os.path.join(T, "dhan_data", "combined", "NIFTY_CALL_ATM+1.csv.gz")
rows = list(csv.reader(gzip.open(f, "rt")))
nd = len(dhan.trading_days(0.25))
check("T2 one day per call: 7 strikes x 2 sides x weekdays x 2 indices", n1 == 2 * 7 * 2 * nd and all(
    (date.fromisoformat(b["toDate"]) - date.fromisoformat(b["fromDate"])).days == 1 for h, b in calls), f"{n1} vs {2*7*2*nd}")
check("T3 combined file: header + IST time + strike/OI/IV/spot", rows[0][:3] == ["time", "open", "high"] and rows[1][0].endswith("09:15")
      and rows[1][8] == "25700" and rows[1][6] == "120000", str(rows[:2]))
sx = [b for h, b in calls if b["exchangeSegment"] == "BSE_FNO"]
check("T4 SENSEX asked on BSE_FNO / 51; empty windows saved (not asked again)", sx and sx[0]["securityId"] == 51)
calls.clear(); dhan.download(years=0.25)
check("T5 resume: nothing re-downloaded", len(calls) == 0, str(len(calls)))
mode["x"] = "401"; import shutil; shutil.rmtree(os.path.join(T, "dhan_data", "NIFTY")); calls.clear()
ok = dhan.download(years=0.25)
check("T6 refused token: stops after the first call", ok is False and len(calls) == 1, str(len(calls)))
log = open(os.path.join(T, "dhan_data", "download_log.txt")).read() + "".join(open(os.path.join(r, f2)).read() for r, d, fs in os.walk(T) for f2 in fs if f2.endswith(".txt"))
check("T7 token never written to logs", "SECRET-TOKEN" not in log)
print(f"\n{'ALL PASSED' if not check.failed else str(check.failed) + ' FAILED'}")
sys.exit(1 if check.failed else 0)
