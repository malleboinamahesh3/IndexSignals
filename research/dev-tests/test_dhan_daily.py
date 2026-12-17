"""17-Dec daily Dhan download (no network, fake API): D1 new day saved + reported; D2 empty answer for a recent day NOT saved
(asked again next run); D3 token refused -> False + Telegram notice; D4 days already on disk are not asked again."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from datetime import date, timedelta
from indexsignals import dhan, config, telegram
tmp = tempfile.mkdtemp(); dhan.OUT = tmp; dhan.PAUSE = 0
dhan.creds = lambda: ("cid", "tok")
config.local_settings = lambda: {"dhan": {"date_end": 1}}
sent = []
class TG:
    ready = True
    def send(self, t): sent.append(t)
telegram.Telegram = lambda *a, **k: TG()
days = [d for d in dhan.trading_days(0.06)]
d_new, d_unpub = days[1], days[0]          # newest first: days[0] = yesterday-ish (not published), days[1] has data
asked = []
def fake_post(cid, tok, body):
    d = body.get("_day") or body
    asked.append(str(body))
    return {"data": {}}, None
# patch day_body / rows to know which day was asked
real_body = dhan.day_body
dhan.day_body = lambda sym, st, side, d: {"sym": sym, "day": d.isoformat()}
def post(cid, tok, body):
    asked.append((body["sym"], body["day"]))
    return ({"ok": 1} if body["day"] != d_unpub.isoformat() else {}), None
dhan._post = post
dhan.rows = lambda js, side: [["2026-12-17 09:15", 1, 1, 1, 1, 0, 0, 0, 25000, 25000]] if js.get("ok") else []
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
r = dhan.download(years=0.06, wide=True, daily=True)
check("D1 new days saved and returned", os.path.exists(dhan._day_path("NIFTY", d_new)) and any(d_new.strftime("%d-%b") in x for x in r), r[:2])
check("D2 unpublished recent day not saved", not os.path.exists(dhan._day_path("NIFTY", d_unpub)))
asked.clear(); dhan.download(years=0.06, wide=True, daily=True)
check("D4 saved days not asked again, unpublished asked again", (("NIFTY", d_new.isoformat()) not in asked) and (("NIFTY", d_unpub.isoformat()) in asked))
dhan._post = lambda cid, tok, body: (None, "401 token expired")
for f in os.listdir(os.path.join(tmp, "NIFTY", str(d_new.year))): pass
sent.clear(); res = dhan.daily_task()
check("D3 token refused -> False + Telegram notice", res is False and any("refused the token" in t for t in sent), sent[-1:] )
print("ALL PASSED" if ok else "FAIL")
