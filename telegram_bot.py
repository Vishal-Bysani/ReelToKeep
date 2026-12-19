#!/usr/bin/env python3
"""
telegram_bot.py - a private Telegram bot that takes Instagram reel links and
runs reel_to_keep.py on them. Share a reel to your bot from your phone, and it
replies with what it added to Google Keep.
 
Settings in .env:
    TELEGRAM_BOT_TOKEN   token from @BotFather
    TELEGRAM_USER_ID     your numeric Telegram user id (only you can use the bot)
                         Leave empty on the first run: the bot will tell you your id.
 
Run:  python telegram_bot.py      (keep it running; Ctrl+C to stop)
"""
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
 
import httpx
from dotenv import load_dotenv
 
HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")
 
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ALLOWED = os.getenv("TELEGRAM_USER_ID", "").strip()
API = f"https://api.telegram.org/bot{TOKEN}"
URL_RE = re.compile(r"https?://(?:www\.)?instagram\.com/\S+")
JOB_TIMEOUT = 900  # seconds allowed per reel
 
 
def send(chat_id: int, text: str) -> None:
    try:
        httpx.post(
            f"{API}/sendMessage",
            json={"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True},
            timeout=20,
        )
    except httpx.HTTPError as e:
        print(f"(could not send message: {e})", file=sys.stderr)
 
 
def process(url: str) -> str:
    """Run reel_to_keep.py on one URL, echo its output live in this terminal,
    and turn the result into a short Telegram reply."""
    proc = subprocess.Popen(
        [sys.executable, str(HERE / "reel_to_keep.py"), url],
        cwd=HERE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,  # merge errors into the same stream
        text=True,
        bufsize=1,
        env={**os.environ, "PYTHONUNBUFFERED": "1"},  # so lines show up immediately
    )
 
    timed_out = False
 
    def kill() -> None:
        nonlocal timed_out
        timed_out = True
        proc.kill()
 
    timer = threading.Timer(JOB_TIMEOUT, kill)
    timer.start()
    output = []
    try:
        for line in proc.stdout:
            line = line.rstrip()
            output.append(line)
            print(f"  | {line}", flush=True)
        proc.wait()
    finally:
        timer.cancel()
 
    if timed_out:
        return "⏱️ That took too long and was stopped. Try again later."
 
    if proc.returncode != 0:
        tail = [l for l in output if l.strip()][-3:]
        return "❌ Failed:\n" + "\n".join(tail)
 
    results = [l.strip() for l in output if l.strip().startswith("[")]
    if not results:
        return "🤷 Couldn't find any book/movie/series titles in that reel."
    return "✅ Done:\n" + "\n".join(results)
 
 
def handle(message: dict) -> None:
    chat_id = message["chat"]["id"]
    user_id = str(message["from"]["id"])
    text = message.get("text") or message.get("caption") or ""
 
    if not ALLOWED:
        send(chat_id, f"Your Telegram user id is {user_id}.\n"
                      "Put it in .env as TELEGRAM_USER_ID, then restart the bot.")
        return
    if user_id != ALLOWED:
        return  # silently ignore everyone else
 
    if text.startswith("/start"):
        send(chat_id, "Send me an Instagram reel link and I'll add its books, "
                      "movies and series to Google Keep.")
        return
 
    urls = URL_RE.findall(text)
    if not urls:
        send(chat_id, "I didn't see an Instagram link in that message.")
        return
 
    for url in urls:
        print(f"Processing {url}")
        send(chat_id, "⏳ Working on it...")
        send(chat_id, process(url))
 
 
def main() -> None:
    print("Bot is running. Send it a reel link on Telegram. Ctrl+C to stop.")
    if not ALLOWED:
        print("TELEGRAM_USER_ID is empty: message the bot once to get your id.")
    offset = None
    while True:
        try:
            r = httpx.get(
                f"{API}/getUpdates",
                params={"timeout": 30, "offset": offset, "allowed_updates": '["message"]'},
                timeout=45,
            )
            r.raise_for_status()
            for update in r.json().get("result", []):
                offset = update["update_id"] + 1
                if "message" in update:
                    handle(update["message"])
        except httpx.HTTPError as e:
            print(f"(network hiccup: {e}; retrying in 5s)", file=sys.stderr)
            time.sleep(5)
        except KeyboardInterrupt:
            print("\nStopped.")
            return
 
 
if __name__ == "__main__":
    main()
 
