#!/usr/bin/env python3
"""
reel_to_keep.py - take an Instagram reel link, find the book / movie / series
recommendations in it, and add them to your existing Google Keep lists.

Usage:
    python reel_to_keep.py https://www.instagram.com/reel/XXXX/
    python reel_to_keep.py <url> --dry-run      # show what would be added

Settings (put them in the .env file, or export them as environment variables):
    KEEP_EMAIL          your Google account email
    KEEP_MASTER_TOKEN   master token (see get_master_token.py)
    GEMINI_API_KEY      free API key from https://aistudio.google.com/apikey
    IG_COOKIES          (optional) path to a cookies.txt exported from your browser;
                        Instagram often blocks downloads without it
    GEMINI_MODEL        (optional) default: gemini-3.5-flash
    GEMINI_FALLBACK_MODEL (optional) backup model to alternate with when busy
    WHISPER_MODEL       (optional) default: base  (try "small" for better accuracy)

Needs ffmpeg + ffprobe installed on the system.
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import gkeepapi
import yt_dlp
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from faster_whisper import WhisperModel

load_dotenv()  # reads variables from a .env file next to this script

# type -> title of the existing checklist in Google Keep (must match exactly, ignoring case)
LIST_NAMES = {"book": "Books", "movie": "Movies", "series": "Series"}

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL")  # optional backup if MODEL is overloaded
MAX_TRIES = 6
WHISPER_SIZE = os.getenv("WHISPER_MODEL", "base")
MAX_FRAMES = 8


# ---------------------------------------------------------------- 1. download
def download_reel(url: str, workdir: Path) -> tuple[Path, str]:
    opts = {
        "outtmpl": str(workdir / "reel.%(ext)s"),
        "format": "mp4/best",
        "quiet": True,
        "no_warnings": True,
    }
    cookies = os.getenv("IG_COOKIES")
    if cookies:
        opts["cookiefile"] = cookies

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)

    video = next(workdir.glob("reel.*"))
    caption = info.get("description") or info.get("title") or ""
    return video, caption


# ----------------------------------------------------- 2. audio -> transcript
def transcribe(video: Path) -> str:
    try:
        model = WhisperModel(WHISPER_SIZE, device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(video), vad_filter=True)
        return " ".join(s.text.strip() for s in segments)
    except Exception as e:  # silent reels, odd codecs, etc.
        print(f"  (transcription skipped: {e})", file=sys.stderr)
        return ""


# ------------------------------------------------------ 3. frames (on-screen text)
def extract_frames(video: Path, workdir: Path) -> list[Path]:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(video)],
        capture_output=True, text=True,
    )
    try:
        duration = max(float(probe.stdout.strip()), 1.0)
    except ValueError:
        duration = 30.0

    fps = MAX_FRAMES / duration  # spread frames across the whole reel
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", str(video),
         "-vf", f"fps={fps:.4f},scale=720:-2", "-frames:v", str(MAX_FRAMES),
         "-q:v", "4", str(workdir / "frame_%02d.jpg")],
        check=True,
    )
    return sorted(workdir.glob("frame_*.jpg"))


# ------------------------------------------------------------ 4. ask Gemini
PROMPT = """These are materials from an Instagram reel that recommends books, movies or TV series.

CAPTION:
{caption}

SPOKEN TRANSCRIPT:
{transcript}

The attached images are frames from the video (titles are often shown as on-screen text).

List every book, movie, or TV series the reel recommends or features by title.
Rules:
- Only include real titles clearly present in the materials. Do not guess or add similar titles.
- Fix obvious transcription spelling mistakes in titles.
- "type" must be one of: book, movie, series.
- "creator" is the author (books) or director (movies/series) if clearly stated or well known, else null.

Respond with ONLY JSON, no other text:
{{"items": [{{"type": "book", "title": "...", "creator": "..."}}]}}"""


def extract_titles(caption: str, transcript: str, frames: list[Path]) -> list[dict]:
    parts = [
        types.Part.from_bytes(data=f.read_bytes(), mime_type="image/jpeg")
        for f in frames
    ]
    parts.append(PROMPT.format(caption=caption or "(none)", transcript=transcript or "(none)"))

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    config = types.GenerateContentConfig(response_mime_type="application/json")

    models = [MODEL] + ([FALLBACK_MODEL] if FALLBACK_MODEL else [])
    resp = None
    for attempt in range(1, MAX_TRIES + 1):
        model = models[(attempt - 1) % len(models)]
        try:
            resp = client.models.generate_content(model=model, contents=parts, config=config)
            break
        except (errors.ServerError, errors.ClientError) as e:
            retryable = isinstance(e, errors.ServerError) or getattr(e, "code", None) == 429
            if not retryable or attempt == MAX_TRIES:
                raise
            wait = min(5 * 2 ** (attempt - 1), 60)
            print(f"  Gemini busy ({getattr(e, 'code', '?')}), retrying in {wait}s "
                  f"({attempt}/{MAX_TRIES})...")
            time.sleep(wait)
    text = resp.text or ""

    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"Model did not return JSON:\n{text}")
    items = json.loads(text[start:end + 1]).get("items", [])
    return [i for i in items if i.get("type") in LIST_NAMES and i.get("title")]


# --------------------------------------------------------- 5. write to Keep
def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def add_to_keep(items: list[dict], dry_run: bool) -> None:
    keep = gkeepapi.Keep()
    keep.authenticate(os.environ["KEEP_EMAIL"], os.environ["KEEP_MASTER_TOKEN"])

    lists = {}
    for kind, name in LIST_NAMES.items():
        found = list(keep.find(
            func=lambda n, name=name: isinstance(n, gkeepapi.node.List)
            and (n.title or "").strip().lower() == name.lower(),
            trashed=False,
        ))
        lists[kind] = found[0] if found else None

    for item in items:
        kind, title, creator = item["type"], item["title"].strip(), item.get("creator")
        text = f"{title} ({creator})" if creator else title
        lst = lists[kind]

        if lst is None:
            print(f"  [{kind}] would create list '{LIST_NAMES[kind]}'" if dry_run
                  else f"  [{kind}] creating missing list '{LIST_NAMES[kind]}'")
            if not dry_run:
                lst = keep.createList(LIST_NAMES[kind])
                lists[kind] = lst

        existing = [norm(i.text) for i in lst.items] if lst else []
        if any(norm(title) in e or (e and e in norm(title)) for e in existing):
            print(f"  [{kind}] already there, skipping: {text}")
            continue

        print(f"  [{kind}] {'would add' if dry_run else 'adding'}: {text}")
        if not dry_run:
            lst.add(text, checked=False)
            existing.append(norm(title))

    if not dry_run:
        keep.sync()


# --------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description="Add reel recommendations to Google Keep")
    ap.add_argument("url", help="Instagram reel URL")
    ap.add_argument("--dry-run", action="store_true", help="don't change Keep")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        print("Downloading reel...")
        video, caption = download_reel(args.url, work)
        print("Transcribing audio...")
        transcript = transcribe(video)
        print("Grabbing frames...")
        frames = extract_frames(video, work)
        print("Finding titles...")
        items = extract_titles(caption, transcript, frames)

    if not items:
        print("No titles found in this reel.")
        return

    print(f"Found {len(items)} title(s):")
    add_to_keep(items, args.dry_run)
    print("Done.")


if __name__ == "__main__":
    main()
