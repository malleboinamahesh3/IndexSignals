"""Paths and settings.

Everything lives inside the IndexSignals folder this app was installed/cloned into (the folder that holds
app\\, the .bat files and README.md): database, stock history, logs, reports and private settings.
Private keys are in settings.local.json (never committed to git). If an old TradeAlerts install is present,
its Kite login is shared, but it is not required.
"""
import json
import os
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def documents_folder():
    home = os.path.expanduser("~")
    for name in ("Documents", "My Documents"):
        p = os.path.join(home, name)
        if os.path.isdir(p):
            return p
    return home


APP_FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # ...\\IndexSignals\\app
ROOT = os.environ.get("INDEXSIGNALS_HOME") or os.path.dirname(APP_FOLDER)         # ...\\IndexSignals
LOCAL_SETTINGS = os.path.join(ROOT, "settings.local.json")
TRADEALERTS_ROOT = os.environ.get("TRADEALERTS_HOME") or os.path.join(documents_folder(), "TradeAlerts")
DB_PATH = os.path.join(ROOT, "indexsignals.db")
LOGS = os.path.join(ROOT, "logs")
REPORTS = os.path.join(ROOT, "reports")
SETTINGS_PATH = os.path.join(ROOT, "settings.json")

# Index instruments (Kite instrument tokens are fixed for these)
INDICES = {
    "NIFTY": {"quote": "NSE:NIFTY 50", "token": 256265, "options_exchange": "NFO", "name": "NIFTY", "step": 50},
    "SENSEX": {"quote": "BSE:SENSEX", "token": 265, "options_exchange": "BFO", "name": "SENSEX", "step": 100},
}
VIX = {"quote": "NSE:INDIA VIX", "token": 264969}

DEFAULTS = {
    "kite": {"login_port": 5005},
    "market": {
        "poll_seconds": 2,             # live price check
        "candle_fetch_delay_seconds": 3,  # wait after a minute closes before asking Kite for that candle
        "warmup_days": 15,             # 1-minute history loaded at start for indicators
    },
    "ticker": {"mode": "compare"},     # live price stream: off | compare (measure only) | on (use it; normal calls as backup)
}


def now_ist():
    return datetime.now(IST)


def token_day(t=None):
    """Kite tokens expire about 06:00 IST, so a token belongs to the date of (now - 6 hours) - same rule as TradeAlerts."""
    t = t or now_ist()
    return (t - timedelta(hours=6)).strftime("%Y-%m-%d")


def ensure_folders():
    for p in (ROOT, LOGS, REPORTS):
        os.makedirs(p, exist_ok=True)


def _merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_settings():
    s = DEFAULTS
    if os.path.exists(SETTINGS_PATH):
        with open(SETTINGS_PATH, encoding="utf-8-sig") as f:
            s = _merge(s, json.load(f))
    return s


def local_settings():
    if os.path.exists(LOCAL_SETTINGS):
        with open(LOCAL_SETTINGS, encoding="utf-8-sig") as f:
            return json.load(f)
    return {}


def save_local(section, values):
    data = local_settings()
    data[section] = {**data.get(section, {}), **values}
    with open(LOCAL_SETTINGS, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def kite_keys():
    """Kite API key / secret (never printed). From settings.local.json (Setup-Kite.bat); an old TradeAlerts
    install is used as a fallback."""
    k = local_settings().get("kite", {})
    if k.get("api_key") and k.get("api_secret"):
        return k["api_key"], k["api_secret"]
    p = os.path.join(TRADEALERTS_ROOT, "appsettings.local.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8-sig") as f:
            t = json.load(f).get("Kite", {})
        if t.get("ApiKey") and t.get("ApiSecret"):    # copy once into this folder, so it no longer needs TradeAlerts
            save_local("kite", {"api_key": t["ApiKey"], "api_secret": t["ApiSecret"]})
            return t["ApiKey"], t["ApiSecret"]
    raise SystemExit("Kite API key/secret not set. Run Setup-Kite.bat once (see README.md).")


def setup_kite():
    """Interactive: store this user's own Kite Connect API key and secret in settings.local.json."""
    print("Kite Connect setup (your own Zerodha developer app - https://developers.kite.trade)")
    print("In your Kite Connect app, set the Redirect URL to:  http://127.0.0.1:5005/kite")
    key = input("API key: ").strip()
    secret = input("API secret: ").strip()
    if not key or not secret:
        print("Nothing saved."); return
    save_local("kite", {"api_key": key, "api_secret": secret})
    print(f"Saved to {LOCAL_SETTINGS} (private - never shared or committed). Next: Setup-Telegram.bat")
