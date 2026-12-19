# Reel to Keep
 
Share an Instagram reel about books, movies or series to a private Telegram bot, and the titles it recommends are added to your existing Google Keep lists.
 
```
Instagram reel → Telegram bot → download + transcribe + read frames → Gemini → Google Keep
```
 
## How it works
 
1. You share a reel link to your Telegram bot from your phone.
2. `telegram_bot.py` picks up the message and runs `reel_to_keep.py` on the link.
3. The script downloads the reel with [yt-dlp](https://github.com/yt-dlp/yt-dlp), transcribes the audio locally with [faster-whisper](https://github.com/SYSTRAN/faster-whisper), and grabs a few video frames with ffmpeg (titles are often shown as on-screen text).
4. The caption, transcript and frames go to Google's Gemini API, which returns the book, movie and series titles as JSON.
5. [gkeepapi](https://github.com/kiwiz/gkeepapi) adds new titles to your Keep checklists (**Books**, **Movies**, **Series**) and skips ones already on the list.
6. The bot replies on Telegram with what it added.
## Requirements
 
- Python 3.10 or newer (3.11+ recommended)
- `ffmpeg` and `ffprobe` (`sudo apt install ffmpeg` on Ubuntu/Debian/Raspberry Pi OS)
- A Google account that owns your Keep notes
- A free Gemini API key from [aistudio.google.com/apikey](https://aistudio.google.com/apikey)
- A Telegram account
## Setup
 
### 1. Install
 
```bash
git clone <your-repo-url>
cd <repo-folder>
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```
 
On a slow or unreliable connection, retry with `pip install -r requirements.txt --default-timeout=120 --retries 10`.
 
### 2. Create your `.env`
 
```bash
cp .env.example .env
```
 
Fill in the values below. **Never commit `.env`.**
 
| Variable | What it is |
| --- | --- |
| `KEEP_EMAIL` | Your Google account email |
| `KEEP_MASTER_TOKEN` | Master token for Keep (step 3) |
| `GEMINI_API_KEY` | Free key from Google AI Studio |
| `TELEGRAM_BOT_TOKEN` | Token from @BotFather (step 4) |
| `TELEGRAM_USER_ID` | Your numeric Telegram ID (step 4) |
| `IG_COOKIES` | *(optional)* Path to a `cookies.txt` exported from your browser, if Instagram blocks downloads |
| `GEMINI_MODEL` | *(optional)* Default `gemini-3.5-flash` |
| `GEMINI_FALLBACK_MODEL` | *(optional)* Backup model used when the main one is overloaded |
| `WHISPER_MODEL` | *(optional)* `tiny`, `base` (default) or `small` |
 
### 3. Get a Keep master token
 
Keep has no official API for personal accounts, so gkeepapi logs in like the Android app. This is a one-time step:
 
1. Open <https://accounts.google.com/EmbeddedSetup> (an incognito window works well), log in, and click **I agree**. The page may hang afterwards; that's expected.
2. In your browser's dev tools, open the cookies for `accounts.google.com` and copy the value of `oauth_token` (it starts with `oauth2_4/`). It is short-lived and single-use, so do the next step right away.
3. Run `python get_master_token.py you@gmail.com`, paste the cookie value, and put the printed token in `.env` as `KEEP_MASTER_TOKEN`.
> The master token gives full access to your Google account. Treat it like a password.
 
### 4. Create the Telegram bot
 
1. In Telegram, message **@BotFather**, send `/newbot`, and copy the token into `.env`.
2. Run `python telegram_bot.py`, open your bot, and send it any message. It replies with your numeric user ID.
3. Put that ID in `.env` as `TELEGRAM_USER_ID`, then restart the bot. From now on it ignores everyone except you.
### 5. Create your Keep lists
 
Make three checklists in Google Keep titled **Books**, **Movies** and **Series** (names are case-insensitive). To use other names, edit `LIST_NAMES` at the top of `reel_to_keep.py`. Missing lists are created automatically.
 
## Usage
 
**One-off from the command line** (add `--dry-run` to preview without changing Keep):
 
```bash
python reel_to_keep.py "https://www.instagram.com/reel/XXXX/" --dry-run
python reel_to_keep.py "https://www.instagram.com/reel/XXXX/"
```
 
**As a bot:**
 
```bash
python telegram_bot.py
```
 
Then, in Instagram, tap **Share → Telegram → your bot**. The bot replies when it's done, and the full log appears in the terminal.
 
To keep it running after you close the terminal:
 
```bash
nohup python -u telegram_bot.py > bot.log 2>&1 &
```
 
On a Raspberry Pi or server, run it as a `systemd` service so it starts on boot.
 
## Notes and limitations
 
- **Unofficial APIs.** gkeepapi and Instagram downloading both rely on unofficial access and can break when Google or Instagram change things. Downloading Instagram content may also go against Instagram's terms of service. Use it for your own personal lists at your own risk.
- **Instagram login walls.** If downloads fail, export your browser cookies to a `cookies.txt` and set `IG_COOKIES`.
- **Gemini free tier.** The model can return `503` when busy (the script retries with backoff), and free-tier requests may be used by Google to improve its products.
- **AI can be wrong.** Titles are extracted by a model, so occasionally check your lists.
- **First run is slow** because the Whisper model downloads once.
## Security
 
- `.env`, `cookies.txt` and `venv/` are in `.gitignore`. Check `git status` before pushing.
- If a key or token ever leaks, rotate it: make a new Gemini key, run `/revoke` with @BotFather, and change your Google password to invalidate the master token.
## Project layout
 
```
reel_to_keep.py      # reel link → titles → Google Keep
telegram_bot.py      # Telegram front end for the script
get_master_token.py  # one-time helper to get the Keep master token
requirements.txt
.env.example
```
 

