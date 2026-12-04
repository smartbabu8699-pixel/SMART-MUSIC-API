import hashlib
import html
import os
import re
import secrets
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

import httpx
import yt_dlp
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.background import BackgroundTask

APP_NAME = "SMART MUSIC API"
VERSION = "2.0.0"
DATA_DIR = Path(os.getenv("DATA_DIR", "/app/data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.getenv("DATABASE_PATH", str(DATA_DIR / "keys.db")))
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_PATH", str(DATA_DIR / "downloads")))
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "")
OWNER_PASSWORD = os.getenv("OWNER_PASSWORD", "")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
security = HTTPBasic()

app = FastAPI(title=APP_NAME, version=VERSION, description="Owner-managed API keys, YouTube metadata search, and authorized media downloads.")

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS api_keys (
            id TEXT PRIMARY KEY,
            key_hash TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            requests_total INTEGER NOT NULL DEFAULT 0
        )""")

@app.on_event("startup")
def startup():
    init_db()

def hash_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def require_owner(credentials: HTTPBasicCredentials = Depends(security)):
    if not OWNER_USERNAME or not OWNER_PASSWORD:
        raise HTTPException(status_code=503, detail="Owner panel is not configured. Set OWNER_USERNAME and OWNER_PASSWORD.")
    import secrets as _secrets
    user_ok = _secrets.compare_digest(credentials.username, OWNER_USERNAME)
    pass_ok = _secrets.compare_digest(credentials.password, OWNER_PASSWORD)
    if not (user_ok and pass_ok):
        raise HTTPException(status_code=401, detail="Incorrect owner credentials", headers={"WWW-Authenticate": "Basic"})
    return credentials.username

def require_api_key(api_key: Optional[str] = Query(default=None), x_api_key: Optional[str] = Header(default=None)):
    supplied = api_key or x_api_key
    if not supplied:
        raise HTTPException(status_code=401, detail="API key required")
    digest = hash_key(supplied)
    with db() as conn:
        row = conn.execute("SELECT id, active FROM api_keys WHERE key_hash=?", (digest,)).fetchone()
        if not row or not row["active"]:
            raise HTTPException(status_code=403, detail="Invalid or revoked API key")
        conn.execute("UPDATE api_keys SET requests_total=requests_total+1 WHERE id=?", (row["id"],))
    return row["id"]

@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse(f"""<!doctype html><html><head><title>{APP_NAME}</title>
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>body{{font:16px Arial;background:#101522;color:#eef2ff;margin:0;padding:32px}}main{{max-width:760px;margin:auto;background:#1b2435;padding:28px;border-radius:18px}}h1{{color:#70e1c1}}code{{background:#0d1320;padding:4px 8px;border-radius:6px}}a{{color:#70e1c1}}</style></head>
    <body><main><h1>SMART MUSIC API</h1><p>Version {VERSION} · Online</p>
    <p>Owner panel: <a href="/owner">/owner</a></p><p>API docs: <a href="/docs">/docs</a></p>
    <p>Health: <a href="/api/v1/health">/api/v1/health</a></p></main></body></html>""")

@app.get("/health")
@app.get("/api/v1/health")
def health():
    return {"ok": True, "service": APP_NAME, "version": VERSION}

@app.get("/owner", response_class=HTMLResponse)
def owner_panel(_: str = Depends(require_owner)):
    with db() as conn:
        rows = conn.execute("SELECT id,label,active,created_at,requests_total FROM api_keys ORDER BY created_at DESC").fetchall()
    items = "".join(
        f"<tr><td>{html.escape(r['id'])}</td><td>{html.escape(r['label'])}</td><td>{'Active' if r['active'] else 'Revoked'}</td><td>{r['requests_total']}</td></tr>"
        for r in rows
    )
    return HTMLResponse(f"""<!doctype html><html><head><title>SMART MUSIC OWNER</title><meta name="viewport" content="width=device-width,initial-scale=1">
    <style>body{{font:15px Arial;background:#101522;color:#eef2ff;padding:24px}}main{{max-width:850px;margin:auto}}input,button{{padding:12px;border-radius:8px;border:0;margin:4px}}button{{background:#70e1c1;cursor:pointer}}table{{width:100%;border-collapse:collapse;margin-top:20px}}td,th{{padding:10px;border-bottom:1px solid #39445a;text-align:left}}</style></head>
    <body><main><h1>SMART MUSIC · OWNER PANEL</h1>
    <form method="post" action="/owner/keys"><input name="label" placeholder="Key label" required><button>Create API Key</button></form>
    <p>For revoke use POST /owner/keys/{{key_id}}/revoke</p>
    <table><tr><th>ID</th><th>Label</th><th>Status</th><th>Requests</th></tr>{items}</table>
    <p><a href="/docs">API documentation</a></p></main></body></html>""")

@app.post("/owner/keys")
async def create_key(request: Request, _: str = Depends(require_owner)):
    content_type = request.headers.get("content-type", "")
    label = "SMART MUSIC BOT"
    if "application/json" in content_type:
        payload = await request.json()
        label = str(payload.get("label") or label)[:80]
    elif "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        label = str(form.get("label") or label)[:80]
    raw_key = "sm_" + secrets.token_urlsafe(36)
    key_id = secrets.token_hex(6)
    with db() as conn:
        conn.execute("INSERT INTO api_keys(id,key_hash,label,active) VALUES(?,?,?,1)", (key_id, hash_key(raw_key), label))
    return {"ok": True, "key_id": key_id, "api_key": raw_key, "label": label, "note": "Copy this key now; it cannot be shown again."}

@app.post("/owner/keys/{key_id}/revoke")
def revoke_key(key_id: str, _: str = Depends(require_owner)):
    with db() as conn:
        cur = conn.execute("UPDATE api_keys SET active=0 WHERE id=?", (key_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Key not found")
    return {"ok": True, "revoked": key_id}

@app.get("/api/v1/search")
async def search_music(q: str = Query(min_length=2, max_length=200), _: str = Depends(require_api_key)):
    if not YOUTUBE_API_KEY:
        raise HTTPException(status_code=503, detail="Set your own YOUTUBE_API_KEY to enable search.")
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get("https://www.googleapis.com/youtube/v3/search", params={
            "part": "snippet", "q": q, "type": "video", "maxResults": 10, "key": YOUTUBE_API_KEY
        })
    if response.status_code != 200:
        raise HTTPException(status_code=502, detail=f"YouTube search provider returned {response.status_code}")
    data = response.json()
    return {"ok": True, "results": [
        {"id": item["id"].get("videoId"), "title": item["snippet"].get("title"),
         "channel": item["snippet"].get("channelTitle"), "url": "https://www.youtube.com/watch?v=" + item["id"].get("videoId", "")}
        for item in data.get("items", [])
    ]}

@app.get("/download")
def download_media(
    url: str = Query(min_length=3, max_length=2048),
    type: str = Query(default="video", pattern="^(audio|video)$"),
    _: str = Depends(require_api_key)
):
    # This endpoint is intended only for content the caller owns or is authorized to download.
    video_id = url.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        video_url = "https://www.youtube.com/watch?v=" + video_id
    elif video_id.startswith(("https://www.youtube.com/", "https://youtu.be/", "https://m.youtube.com/")):
        video_url = video_id
    else:
        raise HTTPException(status_code=400, detail="Provide a valid YouTube URL or 11-character video ID.")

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
    }
    if type == "audio":
        options.update({"format": "bestaudio[ext=m4a]/bestaudio", "postprocessors": [{
            "key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"
        }]})
    else:
        options.update({
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "merge_output_format": "mp4",
            "postprocessors": [{
                "key": "FFmpegVideoConvertor",
                "preferedformat": "mp4"
            }]
        })

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(video_url, download=True)
            file_path = Path(ydl.prepare_filename(info))
            if type == "audio":
                file_path = file_path.with_suffix(".mp3")
            elif not file_path.exists():
                candidates = list(Path(temp_dir).glob("*"))
                media = [p for p in candidates if p.is_file() and p.suffix.lower() == ".mp4"]
                if media:
                    file_path = media[0]
            if not file_path.exists() or file_path.stat().st_size < 1024:
                raise RuntimeError("Downloader did not produce a valid media file.")
        return FileResponse(
            path=str(file_path),
            media_type="audio/mpeg" if type == "audio" else "video/mp4",
            filename=(str(info.get("id") or "media") + (".mp3" if type == "audio" else ".mp4")),
            background=BackgroundTask(lambda: __import__("shutil").rmtree(temp_dir, ignore_errors=True))
        )
    except HTTPException:
        __import__("shutil").rmtree(temp_dir, ignore_errors=True)
        raise
    except Exception as exc:
        __import__("shutil").rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(status_code=502, detail=f"Media provider failed: {exc.__class__.__name__}: {str(exc)[:240]}")

