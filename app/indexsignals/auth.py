"""Daily Kite login, shared with TradeAlerts.

1. If TradeAlerts already logged in today, its token (in tradealerts.db) is reused - no second login.
2. Otherwise IndexSignals opens the Kite login once, and saves the new token into BOTH databases,
   so TradeAlerts started later also reuses it.
"""
import http.server
import os
import sqlite3
import threading
import urllib.parse
import webbrowser
from datetime import datetime

from . import config
from .kite import KiteClient, KiteError

TOKEN_KEY = "kite_access_token"
DAY_KEY = "kite_access_token_day"


def _ta_db():
    return os.path.join(config.TRADEALERTS_ROOT, "tradealerts.db")


def _read(db_path):
    if not os.path.exists(db_path):
        return None, None
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        rows = dict(con.execute("SELECT key, value FROM settings WHERE key IN (?, ?)", (TOKEN_KEY, DAY_KEY)).fetchall())
        con.close()
        return rows.get(TOKEN_KEY), rows.get(DAY_KEY)
    except sqlite3.Error:
        return None, None


def _write(db_path, token, day):
    if db_path == _ta_db() and not os.path.exists(db_path):
        return                      # no TradeAlerts install on this machine
    try:
        con = sqlite3.connect(db_path, timeout=10)
        con.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)")
        at = datetime.now(config.IST).strftime("%Y-%m-%dT%H:%M:%S")
        for k, v in ((TOKEN_KEY, token), (DAY_KEY, day)):
            con.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at", (k, v, at))
        con.commit(); con.close()
    except sqlite3.Error as ex:
        print(f"(could not save the token to {db_path}: {ex})")


def _wait_for_request_token(port):
    """Local listener for Kite's redirect (http://127.0.0.1:<port>/kite) or a pasted address, whichever comes first."""
    result = {}
    done = threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            tok = (q.get("request_token") or [None])[0]
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
            msg = "Kite login received - you can close this tab." if tok else "No request_token in this address."
            self.wfile.write(f"<html><body style='font-family:sans-serif'><h3>{msg}</h3></body></html>".encode())
            if tok:
                result["token"] = tok; done.set()

        def log_message(self, *a):
            pass

    server = None
    try:
        server = http.server.HTTPServer(("127.0.0.1", port), H)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    except OSError:
        print(f"(port {port} is busy - paste the address instead)")

    def ask():
        while not done.is_set():
            try:
                text = input("Paste the address the browser landed on (or just finish the login in the browser): ").strip()
            except EOFError:
                return
            q = urllib.parse.parse_qs(urllib.parse.urlparse(text).query)
            tok = (q.get("request_token") or [None])[0] or (text if text.isalnum() and len(text) > 10 else None)
            if tok:
                result["token"] = tok; done.set()
            else:
                print("No request_token found in that text. Try again.")

    threading.Thread(target=ask, daemon=True).start()
    done.wait()
    if server:
        server.shutdown()
    return result["token"]


def get_client(force_new=False, interactive=True):
    """Returns a KiteClient with a working access token."""
    api_key, api_secret = config.kite_keys()
    settings = config.load_settings()
    today = config.token_day()
    kite = KiteClient(api_key)
    if not force_new:
        for src in (_ta_db(), config.DB_PATH):
            tok, day = _read(src)
            if tok and day == today:
                kite.access_token = tok
                try:
                    name = kite.profile().get("user_name", "")
                    print(f"Kite session OK for {name} (shared login from {'TradeAlerts' if src == _ta_db() else 'IndexSignals'}).")
                    return kite
                except KiteError as ex:
                    if not ex.is_token_error: raise
    if not interactive:
        raise SystemExit("No valid Kite login for today.")
    port = settings["kite"]["login_port"]
    url = f"https://kite.zerodha.com/connect/login?v=3&api_key={urllib.parse.quote(api_key)}"
    print("\n=== Kite login needed ===")
    print("Log in to Zerodha in the browser window that opens (or open this link):")
    print(f"  {url}")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    req = _wait_for_request_token(port)
    s = kite.generate_session(req, api_secret)
    _write(_ta_db(), kite.access_token, today)
    _write(config.DB_PATH, kite.access_token, today)
    print(f"Logged in as {s.get('user_name', '')}. Token saved for today.")
    return kite
