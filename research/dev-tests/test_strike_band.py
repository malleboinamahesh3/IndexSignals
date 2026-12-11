"""11-Dec: SENSEX alerts use ONE strike priced ₹180-250 (nearest the money inside the band, liquid)."""
import os, sys, types, tempfile
os.environ["INDEXSIGNALS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import engine as E
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
# fake chain: SENSEX spot 84,050; call premiums fall 60/strike out of the money from ATM 600
spot = 84050
prices = {k: max(600 - (k - 84000) / 100 * 60, 5) for k in range(83700, 86200, 100)}
def contract(ix, exp, k, typ): return {"tradingsymbol": f"SENSEX{int(k)}{typ}", "exchange": "BFO", "strike": k, "lot_size": 20} if k in prices else None
def quote(names):
    out = {}
    for n in names:
        k = int(n.split("SENSEX")[1][:-2]); p = prices[k]
        wide = (k == 84600)                                     # 84600 has a wide spread -> must be skipped
        out[n] = {"last_price": p, "oi": 1000, "volume": 500, "depth": {"buy": [{"price": p * (0.9 if wide else 0.995)}], "sell": [{"price": p}]}}
    return out
self = types.SimpleNamespace(options=types.SimpleNamespace(contract=contract), kite=types.SimpleNamespace(quote=quote), quote_pause=0, max_spread=3.0)
E.quote_name = lambda c: f"{c['exchange']}:{c['tradingsymbol']}"
c = E.Engine._band_contract(self, "SENSEX", None, +1, spot, (180, 250))
# 84600 = 240 (wide spread, skipped); 84700 = 180 -> nearest the money inside band with ok spread
check("B1 call: nearest-the-money strike priced 180-250 with a tight spread", c and c["strike"] == 84700, str(c))
c = E.Engine._band_contract(self, "SENSEX", None, +1, spot, (2000, 3000))
check("B2 none in band -> None (alert is skipped)", c is None)
print("\nALL PASSED" if ok else "\nSOME FAILED")
