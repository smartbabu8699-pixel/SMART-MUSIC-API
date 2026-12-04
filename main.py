import hashlib
import html
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

import httpx
import yt_dlp
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.background import BackgroundTask

APP_NAME = "SMART MUSIC API"
VERSION = "2.1.0"

DATA_DIR = Path(os.getenv("DATA_DIR", "/app/data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.getenv("DATABASE_PATH", str(DATA_DIR / "keys.db")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_PATH", str(DATA_DIR / "downloads")))
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

OWNER_USERNAME = os.getenv("OWNER_USERNAME", "").strip()
OWNER_PASSWORD = os.getenv("OWNER_PASSWORD", "")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()

security = HTTPBasic()
app = FastAPI(
    title=APP_NAME,
    version=VERSION,
    description="Owner-managed API keys, YouTube metadata search, and downloads of media you own or are authorized to download.",
)


@contextmanager
def db():
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with db() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS api_keys (
                id TEXT PRIMARY KEY,
                key_hash TEXT NOT NULL UNIQUE,
                label TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                requests_total INTEGER NOT NULL DEFAULT 0
            )"""
        )


@app.on_event("startup")
def startup():
    init_db()


def hash_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def require_owner(credentials: HTTPBasicCredentials = Depends(security)):
    if not OWNER_USERNAME or not OWNER_PASSWORD:
        raise HTTPException(status_code=503, detail="Owner panel is not configured. Set OWNER_USERNAME and OWNER_PASSWORD.")
    user_ok = secrets.compare_digest(credentials.username, OWNER_USERNAME)
    pass_ok = secrets.compare_digest(credentials.password, OWNER_PASSWORD)
    if not (user_ok and pass_ok):
        raise HTTPException(
            status_code=401,
            detail="Incorrect owner credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


def require_api_key(
    api_key: Optional[str] = Query(default=None),
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
):
    supplied = x_api_key or api_key
    if not supplied:
        raise HTTPException(status_code=401, detail="API key required. Send X-API-Key header or api_key query parameter.")
    digest = hash_key(supplied)
    with db() as conn:
        row = conn.execute(
            "SELECT id, active FROM api_keys WHERE key_hash = ?", (digest,)
        ).fetchone()
        if row is None or not row["active"]:
            raise HTTPException(status_code=403, detail="Invalid or revoked API key")
        conn.execute(
            "UPDATE api_keys SET requests_total = requests_total + 1 WHERE id = ?",
            (row["id"],),
        )
    return row["id"]


def clean_label(value) -> str:
    label = re.sub(r"[\x00-\x1f\x7f]", "", str(value or "SMART MUSIC BOT")).strip()
    return (label or "SMART MUSIC BOT")[:80]


def get_youtube_url(value: str) -> str:
    value = value.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return "https://www.youtube.com/watch?v=" + value
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        host = ""
        parsed = None
    allowed_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
    if parsed and parsed.scheme == "https" and host in allowed_hosts:
        return value
    raise HTTPException(status_code=400, detail="Provide an HTTPS YouTube URL or an 11-character video ID.")


@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse(
        f"""<!doctype html><html><head><title>{APP_NAME}</title>
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <style>
        body{{font:16px Arial;background:#101522;color:#eef2ff;margin:0;padding:32px}}
        main{{max-width:760px;margin:auto;background:#1b2435;padding:28px;border-radius:18px}}
        h1{{color:#70e1c1}}code{{background:#0d1320;padding:4px 8px;border-radius:6px}}
        a{{color:#70e1c1}}
        </style></head><body><main><h1>SMART MUSIC API</h1>
        <p>Version {VERSION} · Online</p>
        <p>Owner panel: <a href="/owner">/owner</a></p>
        <p>API docs: <a href="/docs">/docs</a></p>
        <p>Health: <a href="/api/v1/health">/api/v1/health</a></p>
        </main></body></html>"""
    )


@app.get("/health")
@app.get("/api/v1/health")
def health():
    try:
        with db() as conn:
            conn.execute("SELECT 1").fetchone()
        return {"ok": True, "service": APP_NAME, "version": VERSION, "database": "ok"}
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="Database unavailable")


@app.get("/owner", response_class=HTMLResponse)
def owner_panel(_: str = Depends(require_owner)):
    with db() as conn:
        rows = conn.execute(
            "SELECT id,label,active,created_at,requests_total FROM api_keys ORDER BY created_at DESC"
        ).fetchall()
    items = "".join(
        "<tr>"
        f"<td>{html.escape(r['id'])}</td>"
        f"<td>{html.escape(r['label'])}</td>"
        f"<td>{'Active' if r['active'] else 'Revoked'}</td>"
        f"<td>{r['requests_total']}</td>"
        f"<td>{html.escape(r['created_at'])}</td>"
        "</tr>"
        for r in rows
    )
    return HTMLResponse(
        """<!doctype html><html><head><title>SMART MUSIC OWNER</title>
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <style>
        body{font:15px Arial;background:#101522;color:#eef2ff;padding:24px}
        main{max-width:900px;margin:auto}input,button{padding:12px;border-radius:8px;border:0;margin:4px}
        button{background:#70e1c1;cursor:pointer}table{width:100%;border-collapse:collapse;margin-top:20px}
        td,th{padding:10px;border-bottom:1px solid #39445a;text-align:left}
        a{color:#70e1c1}
        </style></head><body><main><h1>SMART MUSIC · OWNER PANEL</h1>
        <form method="post" action="/owner/keys">
        <input name="label" placeholder="Key label" maxlength="80" required>
        <button>Create API Key</button></form>
        <p>New keys are shown once after creation. Revoke with POST /owner/keys/{key_id}/revoke.</p>
        <table><tr><th>ID</th><th>Label</th><th>Status</th><th>Requests</th><th>Created</th></tr>"""
        + items
        + """</table><p><a href="/docs">API documentation</a></p></main></body></html>"""
    )


@app.post("/owner/keys")
async def create_key(request: Request, _: str = Depends(require_owner)):
    content_type = request.headers.get("content-type", "").lower()
    label = "SMART MUSIC BOT"
    if "application/json" in content_type:
        try:
            payload = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON body")
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="JSON body must be an object")
        label = clean_label(payload.get("label"))
    elif "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        label = clean_label(form.get("label"))
    raw_key = "sm_" + secrets.token_urlsafe(36)
    key_id = secrets.token_hex(6)
    with db() as conn:
        conn.execute(
            "INSERT INTO api_keys(id,key_hash,label,active) VALUES(?,?,?,1)",
            (key_id, hash_key(raw_key), label),
        )
    return {
        "ok": True,
        "key_id": key_id,
        "api_key": raw_key,
        "label": label,
        "note": "Copy this key now; it cannot be shown again.",
    }


@app.post("/owner/keys/{key_id}/revoke")
def revoke_key(key_id: str, _: str = Depends(require_owner)):
    with db() as conn:
        cur = conn.execute("UPDATE api_keys SET active=0 WHERE id=?", (key_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Key not found")
    return {"ok": True, "revoked": key_id}


@app.get("/api/v1/search")
async def search_music(
    q: str = Query(min_length=2, max_length=200),
    _: str = Depends(require_api_key),
):
    if not YOUTUBE_API_KEY:
        raise HTTPException(status_code=503, detail="Search is disabled. Set your own YOUTUBE_API_KEY.")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as client:
            response = await client.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "q": q,
                    "type": "video",
                    "maxResults": 10,
                    "key": YOUTUBE_API_KEY,
                },
            )
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as exc:
        provider_status = exc.response.status_code
        raise HTTPException(status_code=502, detail=f"YouTube search provider returned HTTP {provider_status}")
    except (httpx.HTTPError, ValueError):
        raise HTTPException(status_code=502, detail="YouTube search provider is temporarily unavailable")
    results = []
    for item in data.get("items", []):
        video_id = (item.get("id") or {}).get("videoId")
        snippet = item.get("snippet") or {}
        if video_id:
            results.append(
                {
                    "id": video_id,
                    "title": snippet.get("title", ""),
                    "channel": snippet.get("channelTitle", ""),
                    "url": "https://www.youtube.com/watch?v=" + video_id,
                }
            )
    return {"ok": True, "results": results}


@app.get("/download")
@app.get("/api/v1/download")
def download_media(
    url: str = Query(min_length=3, max_length=2048),
    type: str = Query(default="video", pattern="^(audio|video)$"),
    _: str = Depends(require_api_key),
):
    video_url = get_youtube_url(url)
    temp_dir = tempfile.mkdtemp(prefix="smartmusic_", dir=str(DOWNLOAD_DIR))
    output_template = str(Path(temp_dir) / "%(id)s.%(ext)s")
    options = {
        "outtmpl": output_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": True,
        "socket_timeout": 25,
        "retries": 2,
        "fragment_retries": 2,
        "overwrites": True,
    }
    if type == "audio":
        options.update(
            {
                "format": "bestaudio[ext=m4a]/bestaudio",
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "192",
                    }
                ],
            }
        )
    else:
        options.update(
            {
                "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
                "merge_output_format": "mp4",
                "postprocessors": [
                    {"key": "FFmpegVideoConvertor", "preferedformat": "mp4"}
                ],
            }
        )

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(video_url, download=True)
            if not info:
                raise RuntimeError("No media information returned")
            prepared = Path(ydl.prepare_filename(info))
            if type == "audio":
                file_path = prepared.with_suffix(".mp3")
            else:
                file_path = prepared
                if not file_path.exists():
                    mp4_files = list(Path(temp_dir).glob("*.mp4"))
                    if mp4_files:
                        file_path = mp4_files[0]
            if not file_path.is_file() or file_path.stat().st_size < 1024:
                raise RuntimeError("No completed media file was produced")
        filename = (str(info.get("id") or "media") + (".mp3" if type == "audio" else ".mp4"))
        return FileResponse(
            path=str(file_path),
            media_type="audio/mpeg" if type == "audio" else "video/mp4",
            filename=filename,
            background=BackgroundTask(shutil.rmtree, temp_dir, ignore_errors=True),
        )
    except HTTPException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(temp_dir, ignore_errors=True)
        # Keep provider internals and source URLs out of public error responses.
        raise HTTPException(
            status_code=502,
            detail=f"Media provider failed ({exc.__class__.__name__}). Check that the video is public and downloadable.",
        )
