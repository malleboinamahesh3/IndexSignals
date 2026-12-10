"""10-Dec: day summary lost when the internet was down. Messages that fail for network reasons are kept and re-sent."""
import os, sys, tempfile, time, types
T = tempfile.mkdtemp(); os.environ["INDEXSIGNALS_HOME"] = T
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import telegram as tgm
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
tgm.OUTBOX = os.path.join(T, "logs", "outbox.json"); tgm.time.sleep = lambda s: None
net = {"up": False}; sent = []
class R:
    ok = True; status_code = 200
def post(url, data, timeout):
    if not net["up"]: raise tgm.requests.ConnectionError("Failed to resolve api.telegram.org /bot123:ABC/sendMessage")
    sent.append(data["text"]); return R()
tgm.requests.post = post
t = tgm.Telegram.__new__(tgm.Telegram); t.token, t.chat = "123:ABC", "1"; t.outbox = True
import threading; t._lock = threading.Lock(); t._thread = None; t._start = lambda: None
check("O1 offline send returns False and is queued", t.send("📊 Day summary") is False and len(t._pending()) == 1)
t.send("second")
net["up"] = True
t._flush_loop()
check("O2 delivered in order when back online, marked delayed", len(sent) == 2 and "Delayed" in sent[0] and "Day summary" in sent[0] and "second" in sent[1], str(sent))
check("O3 outbox empty afterwards", t._pending() == [])
d = tgm.Telegram.__new__(tgm.Telegram); d.token, d.chat = "123:ABC", "1"; d.outbox = False; d._lock = threading.Lock(); d._thread = None
net["up"] = False
check("O4 dashboard instance (outbox off) does not queue", d.send("test") is False and t._pending() == [])
print("\nALL PASSED" if ok else "\nSOME FAILED")
