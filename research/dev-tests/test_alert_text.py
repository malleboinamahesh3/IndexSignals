"""14-Dec: '<' / '>' in an alert reason made Telegram refuse the message (SC7M 'RSI(2) 5 < 5') - escaped now, plain-text fallback;
scalps ticked for auto orders follow your scalp exits even when their alert tier is paper (SC4 real order used SC4's own -10%)."""
import os, sys, types, tempfile
from datetime import datetime
os.environ["INDEXSIGNALS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import engine as E, telegram as T
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
strat = types.SimpleNamespace(id="SC7M", name="Trend Momentum", title="SC7M-Trend Momentum", section="scalp")
leg = E.Leg("ATM", "BFO:SENSEX26D1783500PE", 83500, 231.85, 20, last=231.85)
t = E.Trade(1, strat, "SENSEX", "live", -1, "normal", "down-trend and RSI(2) 4.6 < 5: buying weakness", 0, datetime(2026, 12, 14, 10, 54),
            84383.8, datetime(2026, 12, 17).date(), {"ATM": leg}, 20, 5, 0, ladder=((5, 5), (15, 10)), own_exit=True)
self = types.SimpleNamespace(budget_on=False, market=types.SimpleNamespace(ltp={}), _budget_text=lambda t: [], options=None)
try:
    txt = E.Engine._entry_text(self, t, 0.3)
except Exception as ex:
    txt = f"ERR {ex}"
check("T1 '<' in the reason is escaped", "RSI(2) 4.6 &lt; 5" in txt and " < 5" not in txt, txt.split(chr(10))[1] if chr(10) in txt else txt)
sent = []
class R:
    def __init__(s, ok, code, text): s.ok, s.status_code, s.text = ok, code, text
def post(url, data, timeout):
    sent.append(data)
    if data.get("parse_mode") == "HTML": return R(False, 400, '{"description":"Bad Request: can\'t parse entities: Unsupported start tag"}')
    return R(True, 200, "{}")
T.requests.post = post
tg = T.Telegram.__new__(T.Telegram); tg.token, tg.chat, tg.outbox = "1:x", "1", False
r = T.Telegram._post(tg, "<b>BUY</b> RSI 4 < 5 &amp; more")
check("T2 refused formatting -> resent once as plain text", r is True and len(sent) == 2 and "parse_mode" not in sent[1]
      and sent[1]["text"] == "BUY RSI 4 < 5 & more", sent[-1])
eng = types.SimpleNamespace(auto=types.SimpleNamespace(cfg={"strategies": ["SC3V", "SC4"]}), settings={})
check("T3 scalps ticked for auto orders", E.Engine._scalp_auto_ids(eng) == {"SC3V", "SC4"})
print("\nALL PASSED" if ok else "\nSOME FAILED")
