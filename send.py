import asyncio, json, math, os, re, subprocess, urllib.request, urllib.parse
from pathlib import Path

import yt_dlp
from telethon import TelegramClient

URL = os.environ["URL"]
QUALITY = int(os.environ.get("QUALITY", "1080"))
MAX = 1900 * 1024 * 1024
WORK = Path("work"); WORK.mkdir(exist_ok=True)


def notify(text):
    """Коротке повідомлення в чат через Bot API (без Telethon)."""
    try:
        data = urllib.parse.urlencode(
            {"chat_id": os.environ["CHAT_ID"], "text": text[:3500]}).encode()
        urllib.request.urlopen(
            f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
            data=data, timeout=30)
    except Exception as e:
        print("notify failed:", e)


def download():
    opts = {
        "outtmpl": f"{WORK}/%(title).80B [%(id)s].%(ext)s",
        "format": f"bv*[height<={QUALITY}]+ba/b[height<={QUALITY}]/b",
        "merge_output_format": "mp4",
        "noplaylist": True, "retries": 5,
        "concurrent_fragment_downloads": 8,
        "external_downloader": "aria2c",
        "external_downloader_args": {"aria2c": ["-x16", "-s16", "-k1M"]},
        "nocheckcertificate": os.environ.get("INSECURE") == "1",
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(URL, download=True)
        return Path(info["requested_downloads"][0]["filepath"])


def split(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", str(path)], capture_output=True, text=True, check=True)
    dur = float(json.loads(r.stdout)["format"]["duration"])
    size = path.stat().st_size
    factor = 0.85
    for _ in range(4):
        for old in WORK.glob("part*.mp4"):
            old.unlink()
        n = math.ceil(size / (MAX * factor))
        seg = max(1, int(dur / n) + 1)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(path), "-map", "0:v:0", "-map", "0:a?",
             "-c", "copy", "-f", "segment", "-segment_time", str(seg),
             "-reset_timestamps", "1", str(WORK / "part%02d.mp4")],
            check=True, capture_output=True)
        parts = sorted(WORK.glob("part*.mp4"))
        if parts and all(p.stat().st_size <= MAX for p in parts):
            return parts
        factor -= 0.15
    raise RuntimeError("частини виходять завеликими")


async def main():
    path = download()
    files = [path] if path.stat().st_size <= MAX else split(path)
    client = TelegramClient("bot", int(os.environ["TG_API_ID"]),
                            os.environ["TG_API_HASH"])
    await client.start(bot_token=os.environ["BOT_TOKEN"])
    chat = int(os.environ["CHAT_ID"])
    for i, f in enumerate(files, 1):
        cap = path.stem[:150] + (f"\nЧастина {i}/{len(files)}" if len(files) > 1 else "")
        await client.send_file(chat, str(f), caption=cap,
                               supports_streaming=True, part_size_kb=512)
    await client.disconnect()


try:
    asyncio.run(main())
except Exception as e:
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e))
    if "недоступно" in msg or "not available" in msg or "geo" in msg.lower():
        notify("❌ Відео недоступне з серверів GitHub (обмеження за країною).")
    elif "Sign in to confirm" in msg:
        notify("❌ YouTube заблокував завантаження з серверів GitHub.")
    else:
        notify("❌ Не вдалося завантажити:\n" + msg[-400:])
    raise
