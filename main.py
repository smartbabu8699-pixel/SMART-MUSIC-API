import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from html import escape
from typing import Optional

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

APP_NAME = "SMART MUSIC API"
DB_PATH = os.getenv("DATABASE_PATH", "/app/data/keys.db")
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "owner")
OWNER_PASSWORD = os.getenv("OWNER_PASSWORD", "")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
API_PREFIX = "/api/v1"

app = FastAPI(title=APP_NAME, version="1.0.0", description="Owner-managed API keys and music/video search.")
basic = HTTPBasic()

def db():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS api_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT NOT NULL,
            key_hash TEXT NOT NULL UNIQUE,
            key_prefix TEXT NOT NULL,
            created_at TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            requests INTEGER NOT NULL DEFAULT 0
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS usage_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key_prefix TEXT NOT NULL,
            endpoint TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")

@app.on_event("startup")
def startup():
    init_db()

def require_owner(credentials: HTTPBasicCredentials = Depends(basic)):
    if not OWNER_PASSWORD:
        raise HTTPException(status_code=503, detail="Set OWNER_PASSWORD in Railway variables before using the owner panel.")
    user_ok = hmac.compare_digest(credentials.username.encode(), OWNER_USERNAME.encode())
    pass_ok = hmac.compare_digest(credentials.password.encode(), OWNER_PASSWORD.encode())
    if not (user_ok and pass_ok):
        raise HTTPException(status_code=401, detail="Invalid owner credentials", headers={"WWW-Authenticate": "Basic"})
    return credentials.username

def key_digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()

def require_api_key(x_api_key: Optional[str] = Header(default=None)):
    if not x_api_key:
        raise HTTPException(status_code=401, detail="Missing X-API-Key header")
    digest = key_digest(x_api_key.strip())
    with db() as con:
        row = con.execute("SELECT id, key_prefix FROM api_keys WHERE key_hash=? AND active=1", (digest,)).fetchone()
        if not row:
            raise HTTPException(status_code=403, detail="Invalid or revoked API key")
        con.execute("UPDATE api_keys SET requests=requests+1 WHERE id=?", (row["id"],))
        con.execute("INSERT INTO usage_log(key_prefix, endpoint, created_at) VALUES(?,?,?)",
                    (row["key_prefix"], "request", datetime.now(timezone.utc).isoformat()))
    return row["key_prefix"]

@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse("""<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><title>SMART MUSIC API</title>
    <style>body{font:16px Arial;background:#0b1020;color:#edf2ff;margin:0;padding:32px}main{max-width:760px;margin:auto;background:#151d33;padding:28px;border-radius:18px}a{color:#7dd3fc}code{background:#080d18;padding:4px 8px;border-radius:6px}.tag{color:#86efac}</style></head>
    <body><main><h1>🎵 SMART MUSIC API</h1><p class='tag'>Service online</p><p>Owner-managed API keys for compatible Telegram music bots.</p>
    <p><a href='/owner'>Owner panel</a> · <a href='/docs'>API documentation</a></p><h3>Health</h3><code>/api/v1/health</code>
    <h3>Search</h3><code>GET /api/v1/search?q=artist&type=all</code><p>Send your key in the <code>X-API-Key</code> header.</p></main></body></html>""")

@app.get("/owner", response_class=HTMLResponse)
def owner_panel(_: str = Depends(require_owner)):
    with db() as con:
        rows = con.execute("SELECT id,label,key_prefix,created_at,active,requests FROM api_keys ORDER BY id DESC").fetchall()
    table = "".join(
        ("<tr><td>{}</td><td><code>{}••••</code></td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            r["id"], escape(r["key_prefix"]), escape(r["label"]), "Active" if r["active"] else "Revoked", r["requests"],
            ("<form method='post' action='/owner/keys/{}/revoke'><button type='submit'>Revoke</button></form>".format(r["id"]) if r["active"] else "—")
        )) for r in rows
    ) or "<tr><td colspan='6'>No API keys yet</td></tr>"
    html = """<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><title>SMART Owner Panel</title>
    <style>body{font:15px Arial;background:#0b1020;color:#edf2ff;padding:24px}main{max-width:900px;margin:auto;background:#151d33;padding:24px;border-radius:16px}input,button{padding:12px;border-radius:8px;border:0;margin:5px}button{background:#38bdf8;cursor:pointer}table{width:100%;border-collapse:collapse;margin-top:20px}td,th{padding:10px;border-bottom:1px solid #34405c;text-align:left}code{color:#86efac}</style></head><body><main><h1>SMART MUSIC API — Owner</h1>
    <form method='post' action='/owner/keys'><input name='label' placeholder='Key label (e.g. Main Music Bot)' required><button type='submit'>Generate API Key</button></form>
    <p>New keys are shown only once. Copy and store them safely.</p><table><tr><th>ID</th><th>Key prefix</th><th>Label</th><th>Status</th><th>Requests</th><th>Action</th></tr>__ROWS__</table>
    <p><a href='/docs'>API docs</a></p></main></body></html>"""
    return HTMLResponse(html.replace("__ROWS__", table))

@app.post("/owner/keys")
async def create_key(request: Request, _: str = Depends(require_owner)):
    form = await request.form()
    label = str(form.get("label", "Telegram Music Bot")).strip()[:80] or "Telegram Music Bot"
    raw = "SMART_" + secrets.token_urlsafe(36)
    prefix = raw[:14]
    with db() as con:
        con.execute("INSERT INTO api_keys(label,key_hash,key_prefix,created_at) VALUES(?,?,?,?)",
                    (label, key_digest(raw), prefix, datetime.now(timezone.utc).isoformat()))
    return HTMLResponse("<html><body style='font:16px Arial;background:#0b1020;color:white;padding:24px'><h2>API key generated</h2><p>Copy it now. It will not be shown again.</p><p style='overflow-wrap:anywhere;background:#18233b;padding:16px'>{}</p><p><a href='/owner' style='color:#7dd3fc'>Back to owner panel</a></p></body></html>".format(escape(raw)))

@app.post("/owner/keys/{key_id}/revoke")
def revoke_key(key_id: int, _: str = Depends(require_owner)):
    with db() as con:
        cur = con.execute("UPDATE api_keys SET active=0 WHERE id=?", (key_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Key not found")
    return RedirectResponse("/owner", status_code=303)

@app.get(API_PREFIX + "/health")
def health():
    return {"ok": True, "service": APP_NAME, "version": "1.0.0"}

@app.get(API_PREFIX + "/search")
async def search_music(
    q: str = Query(..., min_length=1, max_length=160),
    type: str = Query("all", pattern="^(all|audio|video)$"),
    limit: int = Query(10, ge=1, le=25),
    key_prefix: str = Depends(require_api_key),
):
    if not YOUTUBE_API_KEY:
        raise HTTPException(status_code=503, detail="Search provider is not configured. Add YOUTUBE_API_KEY in Railway variables.")
    params = {"part": "snippet", "q": q, "type": "video", "maxResults": limit, "key": YOUTUBE_API_KEY}
    if type == "audio":
        params["videoCategoryId"] = "10"
    url = "https://www.googleapis.com/youtube/v3/search"
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(url, params=params)
    if response.status_code != 200:
        raise HTTPException(status_code=502, detail="Search provider error")
    payload = response.json()
    items = []
    for item in payload.get("items", []):
        snippet = item.get("snippet", {})
        video_id = item.get("id", {}).get("videoId")
        if not video_id:
            continue
        items.append({
            "id": video_id,
            "title": snippet.get("title"),
            "channel": snippet.get("channelTitle"),
            "published_at": snippet.get("publishedAt"),
            "thumbnail": (snippet.get("thumbnails", {}).get("high") or snippet.get("thumbnails", {}).get("default") or {}).get("url"),
            "url": "https://www.youtube.com/watch?v=" + video_id,
            "type": "video"
        })
    return {"ok": True, "query": q, "count": len(items), "results": items,
            "note": "Metadata search only. Playback/streaming requires a separately configured, authorized media provider."}

@app.get(API_PREFIX + "/key/check")
def check_key(key_prefix: str = Depends(require_api_key)):
    return {"ok": True, "key": key_prefix, "status": "active"}

@app.get("/health")
def railway_health():
    return {"ok": True}
