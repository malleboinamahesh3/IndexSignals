"""Telegram alerts. Bot token and chat id live in IndexSignals\\settings.local.json (in this folder) (private)."""
import json
import os
import threading
import time

import requests

from . import config

LOCAL = config.LOCAL_SETTINGS


def load():
    if os.path.exists(LOCAL):
        with open(LOCAL, encoding="utf-8-sig") as f:
            return json.load(f).get("telegram", {})
    return {}


def save(token, chat_id):
    data = {}
    if os.path.exists(LOCAL):
        with open(LOCAL, encoding="utf-8-sig") as f:
            data = json.load(f)
    data["telegram"] = {"bot_token": token, "chat_id": chat_id}
    with open(LOCAL, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


OUTBOX = os.path.join(config.LOGS, "telegram_outbox.json")   # git-ignored folder


class Telegram:
    """outbox=True (the running app only): a message that cannot be sent because the internet is down is kept and
    re-sent automatically when the connection is back, marked as delayed (10-Dec: day summary was lost at 15:36)."""

    def __init__(self, outbox=False):
        c = load()
        self.token, self.chat = c.get("bot_token"), c.get("chat_id")
        self.outbox = outbox; self._lock = threading.Lock(); self._thread = None
        if outbox and self._pending(): self._start()

    def _pending(self):
        try:
            with open(OUTBOX, encoding="utf-8") as f: return json.load(f)
        except (OSError, ValueError):
            return []

    def _save(self, items):
        try:
            os.makedirs(os.path.dirname(OUTBOX), exist_ok=True)
            with open(OUTBOX, "w", encoding="utf-8") as f: json.dump(items, f)
        except OSError as ex:
            print(f"[telegram] outbox not saved: {ex}")

    def _queue(self, text):
        with self._lock:
            items = self._pending(); items.append({"t": time.time(), "text": text}); self._save(items[-200:])
        print(f"[telegram] not sent (no connection) - kept, will be re-sent when the internet is back ({len(items)} waiting)")
        self._start()

    def _start(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._flush_loop, daemon=True, name="telegram-outbox"); self._thread.start()

    def _flush_loop(self):
        while True:
            time.sleep(30)
            with self._lock:
                items = self._pending()
                if not items: return
                keep = []
                for i, it in enumerate(items):
                    if time.time() - it["t"] > 3 * 86400: continue          # older than 3 days: drop
                    when = time.strftime("%d-%b %H:%M", time.localtime(it["t"]))
                    if self._post(f"⏳ <i>Delayed message from {when} (no internet then)</i>\n{it['text']}") is None:
                        keep = items[i:]; break                               # still offline: try again later
                self._save(keep)
                if not keep: print("[telegram] waiting messages delivered"); return

    @property
    def ready(self):
        return bool(self.token and self.chat)

    def send(self, text):
        if not self.ready:
            return False
        r = self._post(text)
        if r is None and self.outbox: self._queue(text)
        return bool(r)

    def _post(self, text):
        """True = sent, False = Telegram refused it (don't retry), None = network problem"""
        for attempt in range(3):
            try:
                r = requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage",
                                  data={"chat_id": self.chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"}, timeout=10)
                if r.ok: return True
                if r.status_code == 400 and "parse entities" in r.text:   # 14-Dec: a stray < or > - never lose the alert:
                    import html as _h, re as _re                             # resend once as plain text
                    plain = _h.unescape(_re.sub(r"</?(b|i|u|s|code|pre|a)( [^>]*)?>", "", text))
                    r2 = requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage",
                                       data={"chat_id": self.chat, "text": plain, "disable_web_page_preview": "true"}, timeout=10)
                    print(f"[telegram] formatting refused - resent as plain text: {'ok' if r2.ok else r2.status_code}")
                    return bool(r2.ok)
                if r.status_code == 429: time.sleep(int(r.json().get("parameters", {}).get("retry_after", 2)))
                else: print(f"[telegram] {r.status_code} {r.text[:120]}"); return False
            except requests.RequestException as ex:
                print(f"[telegram] {self._hide(ex)}"); time.sleep(2)
        return None

    def _hide(self, ex):
        """error text without the bot token (the request URL contains it) - 10-Dec fix: logs must never hold secrets"""
        import re
        t = str(ex)
        if self.token: t = t.replace(self.token, "<token>")
        return re.sub(r"/bot[0-9]+:[A-Za-z0-9_-]+", "/bot<token>", t)


def setup():
    """Interactive: paste the bot token from @BotFather, send any message to the bot, and the chat id is found."""
    config.ensure_folders()
    print("Telegram setup\n1. In Telegram, open @BotFather, send /newbot, pick a name; it gives you a token like 123456:ABC-...")
    token = input("Paste the bot token here: ").strip()
    r = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=10).json()
    if not r.get("ok"):
        print("That token was not accepted by Telegram. Copy it again from @BotFather."); return
    name = r["result"]["username"]
    print(f"\n2. Now open your bot @{name} in Telegram and send it any message (for example: hi).")
    input("   Press Enter here after sending the message...")
    chat = None
    for _ in range(10):
        u = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=10).json()
        for upd in reversed(u.get("result", [])):
            msg = upd.get("message") or upd.get("channel_post")
            if msg: chat = msg["chat"]["id"]; break
        if chat: break
        time.sleep(2)
    if not chat:
        print("No message found. Send the bot a message and run this again."); return
    save(token, chat)
    ok = Telegram().send("✅ IndexSignals is connected. Alerts will arrive here.")
    print("Saved. A test message was sent - check Telegram." if ok else "Saved, but the test message failed.")
