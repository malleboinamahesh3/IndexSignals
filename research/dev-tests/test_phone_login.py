"""15-Dec Kite login from the phone via Telegram (auth._telegram_login) + laptop redirect still works. No network:
requests.get/post are faked. P1 wrong chat ignored, P2 text without a code -> help reply, P3 phone address -> token,
P4 old messages before the login are skipped, P5 laptop browser redirect wins when it comes first, P6 token never printed."""
import sys, threading, time, io, contextlib, urllib.request
sys.path.insert(0, "/home/claude/indexsignals/app")
from indexsignals import auth, telegram, config
import requests

ME, OTHER = "111", "999"
telegram.load = lambda: {"bot_token": "123:ABC", "chat_id": ME}
sent, calls = [], {"n": 0}
QUEUE = []

class R:
    def __init__(self, j): self._j = j; self.ok = True; self.status_code = 200; self.text = ""
    def json(self): return self._j

def fake_post(url, data=None, timeout=None): sent.append(data["text"]); return R({"ok": True})
def fake_get(url, params=None, timeout=None):
    calls["n"] += 1
    if params.get("offset") == -1: return R({"ok": True, "result": [{"update_id": 50, "message": {"chat": {"id": int(ME)}, "text": "OLD request_token=OLDOLDOLDOLD1"}}]})
    time.sleep(0.05)
    if QUEUE: return R({"ok": True, "result": [QUEUE.pop(0)]})
    return R({"ok": True, "result": []})
requests.get, requests.post = fake_get, fake_post
ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

URL = "https://kite.zerodha.com/connect/login?v=3&api_key=KEY"
QUEUE += [{"update_id": 51, "message": {"chat": {"id": int(OTHER)}, "text": "http://127.0.0.1:5005/?request_token=EVILTOKEN12345"}},
          {"update_id": 52, "message": {"chat": {"id": int(ME)}, "text": "hello"}},
          {"update_id": 53, "message": {"chat": {"id": int(ME)}, "text": "http://127.0.0.1:5005/kite?action=login&type=login&status=success&request_token=GoodToken123456"}}]
res, done = {}, threading.Event()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    th = threading.Thread(target=auth._telegram_login, args=(URL, res, done), daemon=True); th.start(); done.wait(5)
check("P1 other chat ignored / P3 phone token accepted", res.get("token") == "GoodToken123456" and res.get("src") == "phone")
check("P2 help reply for a message without a code", any("no Kite login code" in t for t in sent))
check("P4 old message before the login skipped", res.get("token") != "OLDOLDOLDOLD1")
check("first message has the login link (HTML-escaped)", "&amp;api_key=KEY" in sent[0] and "Phone" in sent[0])
check("P6 nothing printed with the token", "GoodToken" not in buf.getvalue())

# P5: laptop browser redirect through the real local listener (Telegram has nothing)
QUEUE.clear(); sent.clear()
out = {}
def run(): out["r"] = auth._wait_for_request_token(5099, URL)
auth.input = lambda *_: (time.sleep(30), "")[1]
th = threading.Thread(target=run, daemon=True); th.start(); time.sleep(0.5)
urllib.request.urlopen("http://127.0.0.1:5099/kite?request_token=LaptopTok12345").read()
th.join(5)
check("P5 laptop redirect -> (token, 'laptop')", out.get("r") == ("LaptopTok12345", "laptop"))
check("token parser: bare token / text with address", auth._token_from("abcDEF1234567") == "abcDEF1234567" and auth._token_from("see https://x/?a=1&request_token=Zz99Zz99Zz") == "Zz99Zz99Zz")

# reminders: start 08:40 -> 08:45 reminder sent once while waiting
import datetime as dt
clock = {"t": dt.datetime(2026, 12, 15, 8, 40, tzinfo=config.IST)}
config.now_ist = lambda: clock["t"]
sent.clear(); res2, done2 = {}, threading.Event()
th = threading.Thread(target=auth._telegram_login, args=(URL, res2, done2), daemon=True); th.start(); time.sleep(0.3)
clock["t"] = dt.datetime(2026, 12, 15, 8, 46, tzinfo=config.IST); time.sleep(0.4)
clock["t"] = dt.datetime(2026, 12, 15, 8, 50, tzinfo=config.IST); time.sleep(0.4)
n845 = sum("still not logged in" in t for t in sent)
clock["t"] = dt.datetime(2026, 12, 15, 9, 6, tzinfo=config.IST); time.sleep(0.4)
n905 = sum("still not logged in" in t for t in sent)
done2.set()
check(f"reminders 08:45 once ({n845}) then 09:05 ({n905})", n845 == 1 and n905 == 2)
print("ALL PASSED" if ok else "FAIL")
