"""Telegram alerts. Bot token and chat id live in IndexSignals\\settings.local.json (in this folder) (private)."""
import json
import os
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


class Telegram:
    def __init__(self):
        c = load()
        self.token, self.chat = c.get("bot_token"), c.get("chat_id")

    @property
    def ready(self):
        return bool(self.token and self.chat)

    def send(self, text):
        if not self.ready:
            return False
        for attempt in range(3):
            try:
                r = requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage",
                                  data={"chat_id": self.chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"}, timeout=10)
                if r.ok: return True
                if r.status_code == 429: time.sleep(int(r.json().get("parameters", {}).get("retry_after", 2)))
                else: print(f"[telegram] {r.status_code} {r.text[:120]}"); return False
            except requests.RequestException as ex:
                print(f"[telegram] {self._hide(ex)}"); time.sleep(2)
        return False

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
