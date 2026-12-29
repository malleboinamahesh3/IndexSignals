"""Daily Kite login, shared with TradeAlerts.

1. If TradeAlerts already logged in today, its token (in tradealerts.db) is reused - no second login.
2. Otherwise IndexSignals opens the Kite login once, and saves the new token into BOTH databases,
   so TradeAlerts started later also reuses it.
"""
import http.server
import os
import sqlite3
import threading
import time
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


def _token_from(text):
    """request_token from a pasted address (or the bare token)."""
    text = (text or "").strip()
    q = urllib.parse.parse_qs(urllib.parse.urlparse(text).query)
    tok = (q.get("request_token") or [None])[0]
    if not tok:
        import re
        m = re.search(r"request_token=([A-Za-z0-9]+)", text)
        tok = m.group(1) if m else None
    return tok or (text if text.isalnum() and len(text) > 10 else None)


REMIND_AT = ((8, 45), (9, 5))     # Telegram reminders while today's Kite login is still missing
LOGIN_POLL_S = 30                  # how often the login wait checks the clock (gives up at 15:30 / next day)


def _telegram_login(url, result, done):
    """15-Dec: log in from the PHONE. Sends the Kite login link to your Telegram chat; you log in on the phone as usual
    (your own password + TOTP - the exchange's daily manual login); the phone then shows 'can't reach this page' because
    the address points at the laptop (127.0.0.1) - you copy that address and send it to the bot; this picks the login
    code out of it. Only messages from YOUR chat id are accepted. The code works for ~5 minutes and only once.
    Runs next to the laptop browser login and the console paste: whichever comes first wins."""
    import html, requests
    from .telegram import Telegram
    tg = Telegram()
    if not tg.ready: return
    api = f"https://api.telegram.org/bot{tg.token}"
    def say(t):
        try: tg.send(t)
        except Exception: pass
    say("🔑 <b>Kite login needed for today</b> - alerts can't start until you log in.\n"
        "• <b>Laptop:</b> finish the login in the browser window that opened.\n"
        f"• <b>Phone:</b> <a href=\"{html.escape(url)}\">open the Kite login</a> and log in. The page will then say it "
        "can't be reached - that's expected. Copy the whole address from the address bar and send it here "
        "(within 5 minutes).")
    offset = None
    try:      # skip anything sent before this login started (an old address would be expired anyway)
        r = requests.get(f"{api}/getUpdates", params={"offset": -1, "timeout": 0}, timeout=15).json()
        if r.get("result"): offset = r["result"][-1]["update_id"] + 1
    except Exception as ex:
        print(f"(Telegram login: {tg._hide(ex)})")
    now = config.now_ist()
    reminders = [t for t in REMIND_AT if now.hour * 60 + now.minute < t[0] * 60 + t[1]]
    while not done.is_set():
        now = config.now_ist()
        if reminders and now.hour * 60 + now.minute >= reminders[0][0] * 60 + reminders[0][1]:
            reminders.pop(0)
            say(f"⏰ {now:%H:%M} - still not logged in to Kite, so no alerts yet. Log in on the laptop, or by phone with the "
                "link above (send me the address it lands on).")
        try:
            p = {"timeout": 20, "allowed_updates": '["message"]'}
            if offset is not None: p["offset"] = offset
            r = requests.get(f"{api}/getUpdates", params=p, timeout=30).json()
        except Exception as ex:
            print(f"(Telegram login: {tg._hide(ex)})"); time.sleep(5); continue
        for u in r.get("result", []):
            offset = u["update_id"] + 1
            msg = u.get("message") or {}
            if str((msg.get("chat") or {}).get("id")) != str(tg.chat): continue      # only your own chat
            tok = _token_from(msg.get("text", ""))
            if tok and not done.is_set():
                result["token"], result["src"] = tok, "phone"; done.set(); break
            elif not done.is_set():
                say("That message has no Kite login code. Send the whole address the phone landed on after the login "
                    "(it contains <code>request_token=</code>).")


def _wait_for_request_token(port, url=None):
    """Local listener for Kite's redirect (http://127.0.0.1:<port>/kite), a pasted address, or (15-Dec) the address sent
    from your phone to the Telegram bot - whichever comes first."""
    result = {}
    done = threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            tok = (q.get("request_token") or [None])[0]
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
            msg = "Kite login received - you can close this tab." if tok else "No request_token in this address."
            self.wfile.write(f"<html><body style='font-family:sans-serif'><h3>{msg}</h3></body></html>".encode())
            if tok and not done.is_set():
                result["token"], result["src"] = tok, "laptop"; done.set()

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
            tok = _token_from(text)
            if tok and not done.is_set():
                result["token"], result["src"] = tok, "laptop"; done.set()
            else:
                print("No request_token found in that text. Try again.")

    threading.Thread(target=ask, daemon=True).start()
    if url:
        threading.Thread(target=_telegram_login, args=(url, result, done), daemon=True, name="tg-login").start()
    start_day = config.now_ist().date()
    while not done.wait(LOGIN_POLL_S):
        now = config.now_ist()
        # 29-Dec: on 25-Dec (holiday) the 08:30 start waited for a login for days; the 09:10 check then saw it as "running"
        # and 28-Dec got no alerts. Give up after the market closes or when the day changes - the copy exits, the next
        # start (08:30 / 09:10 / by hand) runs normally.
        if now.date() != start_day or now.hour * 60 + now.minute >= 15 * 60 + 30:
            if server: server.shutdown()
            print(f"No Kite login by {now:%d-%b %H:%M} - stopping this copy (holiday or nobody logged in). "
                  "The next start (08:30 task, 09:10 check or by hand) runs normally.")
            raise SystemExit(0)
    if server:
        server.shutdown()
    return result["token"], result.get("src", "laptop")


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
    req, src = _wait_for_request_token(port, url)
    try:
        s = kite.generate_session(req, api_secret)
    except KiteError as ex:
        _tg_say(f"❌ Kite login code was not accepted ({ex}). It works only once and for ~5 minutes - "
                "restart IndexSignals and log in again.")
        raise
    _write(_ta_db(), kite.access_token, today)
    _write(config.DB_PATH, kite.access_token, today)
    print(f"Logged in as {s.get('user_name', '')}. Token saved for today.")
    _tg_say(f"✅ Kite login done ({'from your phone' if src == 'phone' else 'on the laptop'}) at {config.now_ist():%H:%M}. "
            "IndexSignals is starting.")
    return kite


def _tg_say(text):
    try:
        from .telegram import Telegram
        tg = Telegram()
        if tg.ready: tg.send(text)
    except Exception:
        pass
