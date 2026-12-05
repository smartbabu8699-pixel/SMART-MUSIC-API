import hashlib
import html
import logging
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import yt_dlp
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.background import BackgroundTask

logger = logging.getLogger("uvicorn.error")

APP_NAME = "SMART MUSIC API"
VERSION = "3.0.0"
DATA_DIR = Path(os.getenv("DATA_DIR", "/app/data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.getenv("DATABASE_PATH", str(DATA_DIR / "keys.db")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_PATH", str(DATA_DIR / "downloads")))
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "").strip()
OWNER_PASSWORD = os.getenv("OWNER_PASSWORD", "")
security = HTTPBasic()

@contextmanager
def connect():
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    with connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""CREATE TABLE IF NOT EXISTS api_keys (
            id TEXT PRIMARY KEY, key_hash TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            requests_total INTEGER NOT NULL DEFAULT 0
        )""")
        conn.commit()

@asynccontextmanager
async def lifespan(app):
    init_db()
    yield

app = FastAPI(
    title=APP_NAME,
    version=VERSION,
    description="Owner-managed API keys, YouTube music search, stream resolution and authorized downloads.",
    lifespan=lifespan,
)

def digest_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def owner_auth(credentials: HTTPBasicCredentials = Depends(security)):
    if not OWNER_USERNAME or not OWNER_PASSWORD:
        raise HTTPException(503, "Set OWNER_USERNAME and OWNER_PASSWORD in Railway Variables.")
    if not (secrets.compare_digest(credentials.username, OWNER_USERNAME)
            and secrets.compare_digest(credentials.password, OWNER_PASSWORD)):
        raise HTTPException(401, "Invalid owner credentials", headers={"WWW-Authenticate": "Basic"})
    return credentials.username

def api_auth(x_api_key: str | None = Header(default=None, alias="X-API-Key"),
             api_key: str | None = Query(default=None)):
    supplied = x_api_key or api_key
    if not supplied:
        raise HTTPException(401, "API key required. Send X-API-Key header.")
    with connect() as conn:
        row = conn.execute("SELECT id, active FROM api_keys WHERE key_hash=?",
                           (digest_key(supplied),)).fetchone()
        if row is None or not row["active"]:
            raise HTTPException(403, "Invalid or revoked API key")
        conn.execute("UPDATE api_keys SET requests_total=requests_total+1 WHERE id=?",
                     (row["id"],))
        conn.commit()
    return row["id"]

def youtube_url(value: str) -> str:
    value = value.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return "https://www.youtube.com/watch?v=" + value
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        host = ""
        parsed = None
    allowed = {"youtube.com", "www.youtube.com", "m.youtube.com",
               "music.youtube.com", "youtu.be", "www.youtube-nocookie.com"}
    if parsed and parsed.scheme == "https" and host in allowed:
        return value
    raise HTTPException(400, "Use a YouTube HTTPS URL or 11-character video ID.")

def ydl_extract(options, target):
    """Extract YouTube media using public player clients only (no account cookies).

    The API server may be running on a datacenter IP, where some YouTube
    player clients are challenged. Try several supported clients and retain
    the last extractor error in Railway logs for diagnosis.
    """
    last_error = None
    client_profiles = (
        ["android_vr"],
        ["ios"],
        ["web_safari"],
        ["mweb"],
        ["tv"],
        ["android"],
        ["web"],
    )
    for clients in client_profiles:
        attempt_options = dict(options)
        extractor_args = dict(attempt_options.get("extractor_args") or {})
        youtube_args = dict(extractor_args.get("youtube") or {})
        youtube_args["player_client"] = clients
        extractor_args["youtube"] = youtube_args
        attempt_options["extractor_args"] = extractor_args
        attempt_options.setdefault("extractor_retries", 3)
        attempt_options.setdefault("retries", 3)
        attempt_options.setdefault("fragment_retries", 3)
        attempt_options.setdefault("socket_timeout", 25)
        try:
            with yt_dlp.YoutubeDL(attempt_options) as ydl:
                result = ydl.extract_info(
                    target,
                    download=bool(attempt_options.get("outtmpl"))
                )
                if result:
                    logger.info("YouTube extraction succeeded with player_client=%s", clients[0])
                    return result
                last_error = RuntimeError(
                    "yt-dlp returned no media information for player_client=" + clients[0]
                )
        except Exception as exc:
            last_error = exc
            logger.warning(
                "YouTube extraction failed with player_client=%s: %s",
                clients[0], str(exc)[:500]
            )
            continue

    logger.error("All unauthenticated YouTube player clients failed for target=%s", target)
    if last_error:
        logger.exception("Last YouTube extraction error", exc_info=last_error)
    raise HTTPException(
        502,
        "YouTube rejected all unauthenticated player clients. The video may require sign-in, a PO token, or may be blocked for this server IP."
    ) from last_error

@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse(f"""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>{APP_NAME}</title>
<style>body{{font:16px Arial;background:#101522;color:#eef2ff;padding:30px}}main{{max-width:720px;margin:auto;background:#1b2435;padding:26px;border-radius:16px}}a{{color:#70e1c1}}</style></head>
<body><main><h1>🎵 SMART MUSIC API</h1><p>Version {VERSION} · Service online</p>
<p><a href="/docs">API documentation</a> · <a href="/owner">Owner panel</a> · <a href="/health">Health check</a></p></main></body></html>""")

@app.get("/health")
@app.get("/api/v1/health")
def health():
    try:
        with connect() as conn:
            conn.execute("SELECT 1").fetchone()
        return {"ok": True, "service": APP_NAME, "version": VERSION, "database": "ok"}
    except sqlite3.Error as exc:
        raise HTTPException(503, "Database unavailable") from exc

@app.get("/owner", response_class=HTMLResponse)
def owner_panel(_: str = Depends(owner_auth)):
    with connect() as conn:
        rows = conn.execute("SELECT id,label,active,created_at,requests_total FROM api_keys ORDER BY created_at DESC").fetchall()
    body = "".join(f"<tr><td>{html.escape(r['id'])}</td><td>{html.escape(r['label'])}</td><td>{'Active' if r['active'] else 'Revoked'}</td><td>{r['requests_total']}</td><td>{html.escape(r['created_at'])}</td></tr>" for r in rows)
    return HTMLResponse("""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>SMART MUSIC OWNER</title>
<style>body{font:15px Arial;background:#101522;color:#eef2ff;padding:20px}main{max-width:900px;margin:auto}input,button{padding:12px;border:0;border-radius:8px;margin:4px}button{background:#70e1c1}table{width:100%;border-collapse:collapse;margin-top:20px}td,th{padding:9px;border-bottom:1px solid #39445a;text-align:left}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style></head><body><main><h1>SMART MUSIC · OWNER</h1>
<input id="label" placeholder="Key label"><button onclick="makeKey()">Create API Key</button><pre id="result"></pre>
<table><tr><th>ID</th><th>Label</th><th>Status</th><th>Requests</th><th>Created</th></tr>""" + body + """</table><script>
async function makeKey(){const r=await fetch('/owner/keys',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({label:document.getElementById('label').value})});document.getElementById('result').textContent=JSON.stringify(await r.json(),null,2);}
</script><p><a href="/docs">API docs</a></p></main></body></html>""")

@app.post("/owner/keys")
def create_key(payload: dict, _: str = Depends(owner_auth)):
    label = re.sub(r"[\x00-\x1f\x7f]", "", str(payload.get("label") or "SMART MUSIC BOT")).strip()[:80]
    raw = "sm_" + secrets.token_urlsafe(36)
    key_id = secrets.token_hex(6)
    with connect() as conn:
        conn.execute("INSERT INTO api_keys(id,key_hash,label,active) VALUES(?,?,?,1)",
                     (key_id, digest_key(raw), label or "SMART MUSIC BOT"))
        conn.commit()
    return {"ok": True, "key_id": key_id, "api_key": raw, "label": label, "note": "Save this key now; it is shown only once."}

@app.post("/owner/keys/{key_id}/revoke")
def revoke_key(key_id: str, _: str = Depends(owner_auth)):
    with connect() as conn:
        cur = conn.execute("UPDATE api_keys SET active=0 WHERE id=?", (key_id,))
        conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(404, "Key not found")
    return {"ok": True, "revoked": key_id}

@app.get("/api/v1/search")
@app.get("/search")
def search_music(q: str = Query(min_length=2, max_length=200), _: str = Depends(api_auth)):
    info = ydl_extract({"quiet": True, "no_warnings": True, "extract_flat": True,
                        "skip_download": True, "noplaylist": True, "ignoreerrors": True},
                       "ytsearch10:" + q)
    entries = (info or {}).get("entries") or []
    results = []
    for item in entries:
        if not item:
            continue
        video_id = item.get("id")
        if not video_id:
            continue
        results.append({
            "id": video_id, "title": item.get("title") or "",
            "channel": item.get("channel") or item.get("uploader") or "",
            "duration": item.get("duration"), "thumbnail": item.get("thumbnail"),
            "url": "https://www.youtube.com/watch?v=" + video_id,
            "webpage_url": item.get("webpage_url") or "https://www.youtube.com/watch?v=" + video_id
        })
    return {"ok": True, "query": q, "count": len(results), "results": results}

@app.get("/api/v1/stream/{video_id}")
def stream_by_id(video_id: str, _: str = Depends(api_auth)):
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise HTTPException(400, "Invalid YouTube video ID")
    target = "https://www.youtube.com/watch?v=" + video_id
    info = ydl_extract({"quiet": True, "no_warnings": True, "format": "bestaudio/best",
                        "noplaylist": True, "skip_download": True}, target)
    return {"ok": True, "id": video_id, "title": info.get("title"),
            "duration": info.get("duration"), "url": info.get("url"),
            "ext": info.get("ext"), "http_headers": info.get("http_headers") or {},
            "expires_note": "Stream URLs are temporary; resolve again when they expire."}

@app.get("/api/v1/download")
@app.get("/download")
def download_media(url: str = Query(min_length=3, max_length=2048),
                   type: str = Query(default="audio", pattern="^(audio|video)$"),
                   _: str = Depends(api_auth)):
    target = youtube_url(url)
    temp_dir = tempfile.mkdtemp(prefix="smartmusic_", dir=str(DOWNLOAD_DIR))
    template = str(Path(temp_dir) / "%(id)s.%(ext)s")
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "outtmpl": template, "retries": 2, "fragment_retries": 2,
            "socket_timeout": 25}
    if type == "audio":
        opts.update({"format": "bestaudio/best", "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]})
    else:
        # Prefer compatible MP4/H.264 + M4A streams, then a ready-made MP4.
        # Only use other codecs/containers as a last resort and convert them
        # with the FFmpeg binary installed in the Railway Docker image.
        # This avoids choosing AV1/WebM first when the Telegram worker expects MP4.
        opts.update({
            "format": (
                "bestvideo[ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/"
                "best[ext=mp4]/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo*+bestaudio/best"
            ),
            "merge_output_format": "mp4",
            "postprocessors": [{
                "key": "FFmpegVideoConvertor",
                "preferedformat": "mp4",
            }],
            "postprocessor_args": {
                "ffmpeg": ["-movflags", "+faststart"],
            },
        })
    try:
        ydl_extract(opts, target)
        # Return only the container promised by this endpoint. Never label a
        # WebM/partial/sidecar file as MP3 or MP4 for the Telegram bot.
        expected_ext = ".mp3" if type == "audio" else ".mp4"
        candidates = [
            p for p in Path(temp_dir).iterdir()
            if p.is_file() and p.suffix.lower() == expected_ext and p.stat().st_size >= 1024
        ]
        if not candidates:
            raise HTTPException(502, f"Download did not produce a valid {expected_ext} media file.")
        output = max(candidates, key=lambda p: p.stat().st_size)
        return FileResponse(str(output), filename=output.name,
                            background=BackgroundTask(shutil.rmtree, temp_dir, ignore_errors=True))
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise