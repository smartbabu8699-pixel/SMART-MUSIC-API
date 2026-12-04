import glob
import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from html import escape
from typing import Optional

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from starlette.background import BackgroundTask
from urllib.parse import urlparse
import yt_dlp
from fastapi.security import HTTPBasic, HTTPBasicCredentials

APP_NAME = "SMART MUSIC API"
DB_PATH = os.getenv("DATABASE_PATH", "/app/data/keys.db")
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "owner")
OWNER_PASSWORD = os.getenv("OWNER_PASSWORD", "")
OWNER_NAME = os.getenv("OWNER_NAME", "SMART OWNER")
OWNER_ID = os.getenv("OWNER_ID", "9256807263")
SUPPORT_GROUP = os.getenv("SUPPORT_GROUP", "https://t.me/SMART_MUSIC_SUPPORT")
GROUP_LINK = os.getenv("GROUP_LINK", "https://t.me/GIRLS_BOYS_DP_STYLISH")
CHANNEL_LINK = os.getenv("CHANNEL_LINK", "https://t.me/SMART_OPll")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
AUTHORIZED_MEDIA_PROVIDER_URL = os.getenv("AUTHORIZED_MEDIA_PROVIDER_URL", "").strip()
AUTHORIZED_MEDIA_PROVIDER_KEY = os.getenv("AUTHORIZED_MEDIA_PROVIDER_KEY", "").strip()
API_PREFIX = "/api/v1"

app = FastAPI(title=APP_NAME, version="1.1.0", description="Owner-managed API keys and music/video search.")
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


def telegram_url(value: str) -> str:
    value = value.strip()
    return "https://t.me/" + value[1:] if value.startswith("@") else value


def page_shell(title: str, body: str) -> str:
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#090713">
<title>""" + escape(title) + """ · SMART MUSIC API</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap" rel="stylesheet">
<style>
:root{color-scheme:dark;--bg:#090713;--panel:#121020;--panel2:#17142a;--line:#292342;--text:#f5f3ff;--muted:#a6a0bd;--purple:#a78bfa;--pink:#e879f9;--green:#4ade80}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 12% 0%,#2b1452 0,transparent 34%),radial-gradient(ellipse at 100% 15%,#251044 0,transparent 30%),var(--bg);color:var(--text);font:15px 'DM Sans',sans-serif;min-height:100vh}
a{color:#c4b5fd;text-decoration:none}a:hover{color:#f0abfc}.wrap{max-width:1120px;margin:0 auto;padding:30px 20px 60px}
.top{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:30px}.brand{display:flex;align-items:center;gap:13px}.logo{width:46px;height:46px;border-radius:15px;display:grid;place-items:center;background:linear-gradient(135deg,#8b5cf6,#d946ef);box-shadow:0 8px 30px #a855f755;font-size:23px}.brand strong{font:700 18px 'Space Grotesk',sans-serif;letter-spacing:.4px}.brand small{display:block;color:var(--muted);margin-top:3px}.pill{border:1px solid #275c45;background:#10271e;color:#86efac;padding:8px 12px;border-radius:99px;font-size:12px;font-weight:700}
.hero{padding:28px;border:1px solid var(--line);border-radius:24px;background:linear-gradient(120deg,#19142d,#121020 65%,#211331);box-shadow:0 20px 70px #0005;margin-bottom:20px}.eyebrow{color:#c4b5fd;text-transform:uppercase;letter-spacing:2px;font-size:11px;font-weight:700}.hero h1{font:700 clamp(27px,5vw,40px) 'Space Grotesk',sans-serif;margin:10px 0}.hero p{color:var(--muted);max-width:650px;line-height:1.65;margin:0}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:18px 0}.stat,.card{border:1px solid var(--line);background:linear-gradient(145deg,#17142a,#100e1c);border-radius:18px;padding:20px}.stat span{color:var(--muted);font-size:13px}.stat strong{display:block;font:700 29px 'Space Grotesk',sans-serif;margin-top:9px}.section{margin-top:22px}.section-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:12px}.section h2{font:600 19px 'Space Grotesk',sans-serif;margin:0}
.card p{color:var(--muted);line-height:1.6}.form{display:flex;gap:10px;flex-wrap:wrap}.input{flex:1;min-width:190px;background:#0c0a16;border:1px solid #393052;color:var(--text);padding:13px 14px;border-radius:12px;font:inherit;outline:none}.input:focus{border-color:var(--purple);box-shadow:0 0 0 3px #a78bfa22}
.btn{border:0;border-radius:12px;padding:13px 17px;background:linear-gradient(110deg,#8b5cf6,#c026d3);color:white;font-weight:700;font:700 14px 'DM Sans',sans-serif;cursor:pointer;box-shadow:0 8px 24px #9333ea33}.btn:hover{filter:brightness(1.12)}.btn-danger{background:#3a1828;color:#fda4af;border:1px solid #713047;box-shadow:none;padding:8px 11px}
.table-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:16px}table{border-collapse:collapse;width:100%;min-width:680px;background:#100e1c}th,td{text-align:left;padding:14px 15px;border-bottom:1px solid #28223d}th{font-size:11px;text-transform:uppercase;letter-spacing:1px;color:var(--muted);background:#17142a}td{font-size:13px}tr:last-child td{border-bottom:0}code{color:#c4b5fd;background:#211b35;padding:5px 8px;border-radius:7px;overflow-wrap:anywhere}.status{font-size:11px;font-weight:700;padding:5px 9px;border-radius:99px}.active{background:#10271e;color:#86efac}.revoked{background:#321722;color:#fda4af}
.links{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.link-card{display:block;border:1px solid var(--line);border-radius:15px;padding:16px;background:#141126}.link-card b{display:block;margin-bottom:7px}.link-card span{font-size:12px;color:var(--muted);overflow-wrap:anywhere}
.footer{text-align:center;color:#716b87;font-size:12px;margin-top:28px}.notice{border:1px solid #4b3b70;background:#211a35;color:#d8ccff;padding:14px;border-radius:13px;margin:14px 0;overflow-wrap:anywhere}.keybox{font:600 14px monospace;line-height:1.7;overflow-wrap:anywhere;background:#090713;border:1px solid #4b3b70;border-radius:12px;padding:16px;margin:14px 0}
@media(max-width:720px){.wrap{padding:20px 14px 40px}.grid,.links{grid-template-columns:1fr}.hero{padding:22px}.top{align-items:flex-start}.pill{white-space:nowrap}.stat strong{font-size:25px}}
</style></head><body>""" + body + """</body></html>"""


@app.get("/", response_class=HTMLResponse)
def home():
    body = """<div class="wrap"><header class="top"><div class="brand"><div class="logo">♫</div><div><strong>SMART MUSIC API</strong><small>Music API · Owner managed</small></div></div><span class="pill">● SERVICE ONLINE</span></header>
<section class="hero"><div class="eyebrow">Developer platform</div><h1>Your music API, under your control.</h1><p>Secure API key management and YouTube metadata search for compatible Telegram music bots.</p></section>
<div class="grid"><div class="stat"><span>Service status</span><strong style="color:#4ade80">Online</strong></div><div class="stat"><span>API version</span><strong>1.1.0</strong></div><div class="stat"><span>API docs</span><strong><a href="/docs">Open docs ↗</a></strong></div></div>
<section class="section"><h2>Quick endpoints</h2><div class="card"><p><b>Health check</b><br><code>GET /api/v1/health</code></p><p><b>Music search</b><br><code>GET /api/v1/search?q=artist&amp;type=all</code></p><p>Send your key in the <code>X-API-Key</code> header. Open <a href="/docs">API documentation</a> for request details.</p><a class="btn" href="/owner">Open Owner Panel →</a></div></section>
<div class="footer">© SMART MUSIC API · Built for compatible Telegram music bots</div></div>"""
    return HTMLResponse(page_shell("Home", body))


@app.get("/owner", response_class=HTMLResponse)
def owner_panel(_: str = Depends(require_owner)):
    with db() as con:
        rows = con.execute("SELECT id,label,key_prefix,created_at,active,requests FROM api_keys ORDER BY id DESC").fetchall()
        total_keys = con.execute("SELECT COUNT(*) FROM api_keys").fetchone()[0]
        active_keys = con.execute("SELECT COUNT(*) FROM api_keys WHERE active=1").fetchone()[0]
        total_requests = con.execute("SELECT COALESCE(SUM(requests),0) FROM api_keys").fetchone()[0]

    table_rows = []
    for r in rows:
        status = '<span class="status active">ACTIVE</span>' if r["active"] else '<span class="status revoked">REVOKED</span>'
        action = ("<form method='post' action='/owner/keys/" + str(r["id"]) + "/revoke' onsubmit=\"return confirm('Revoke this API key?')\"><button class='btn btn-danger' type='submit'>Revoke</button></form>" if r["active"] else "—")
        table_rows.append("<tr><td>#" + str(r["id"]) + "</td><td><code>" + escape(r["key_prefix"]) + "••••</code></td><td>" + escape(r["label"]) + "</td><td>" + status + "</td><td>" + str(r["requests"]) + "</td><td>" + action + "</td></tr>")
    table = "".join(table_rows) or '<tr><td colspan="6" style="color:#a6a0bd;text-align:center;padding:28px">No API keys yet. Generate your first key above.</td></tr>'

    owner = escape(OWNER_NAME)
    owner_id = escape(OWNER_ID)
    support = escape(SUPPORT_GROUP, quote=True)
    group = escape(GROUP_LINK, quote=True)
    channel = escape(telegram_url(CHANNEL_LINK), quote=True)
    body = """<div class="wrap"><header class="top"><a class="brand" href="/"><div class="logo">♫</div><div><strong>SMART MUSIC API</strong><small>Control center / Owner dashboard</small></div></a><span class="pill">● OWNER ACCESS</span></header>
<section class="hero"><div class="eyebrow">Private control center</div><h1>Welcome back, """ + owner + """</h1><p>Manage your API keys, monitor usage and access your Telegram support links from one place.</p></section>
<div class="grid"><div class="stat"><span>Total API keys</span><strong>""" + str(total_keys) + """</strong></div><div class="stat"><span>Active keys</span><strong style="color:#4ade80">""" + str(active_keys) + """</strong></div><div class="stat"><span>Total requests</span><strong>""" + str(total_requests) + """</strong></div></div>
<section class="section"><div class="section-head"><h2>Generate API key</h2><span class="pill">SHA-256 protected</span></div><div class="card"><p>Create a key for a Telegram music bot. The full key is displayed only once—copy it and store it safely.</p><form class="form" method="post" action="/owner/keys"><input class="input" name="label" placeholder="Key label · e.g. Main Music Bot" maxlength="80" required><button class="btn" type="submit">＋ Generate key</button></form></div></section>
<section class="section"><div class="section-head"><h2>API key management</h2><span style="color:#a6a0bd;font-size:12px">""" + str(len(rows)) + """ records</span></div><div class="table-wrap"><table><thead><tr><th>ID</th><th>Key prefix</th><th>Label</th><th>Status</th><th>Requests</th><th>Action</th></tr></thead><tbody>""" + table + """</tbody></table></div></section>
<section class="section"><h2>Owner profile</h2><div class="card"><p><b>Owner</b> · """ + owner + """<br><b>Telegram numeric ID</b> · <code>""" + owner_id + """</code></p></div></section>
<section class="section"><h2>Telegram links</h2><div class="links">
<a class="link-card" href=""" + support + """ target="_blank" rel="noopener"><b>Support group ↗</b><span>""" + support + """</span></a>
<a class="link-card" href=""" + group + """ target="_blank" rel="noopener"><b>Community ↗</b><span>""" + group + """</span></a>
<a class="link-card" href=""" + channel + """ target="_blank" rel="noopener"><b>Updates channel ↗</b><span>""" + channel + """</span></a>
</div></section>
<section class="section"><h2>Developer resources</h2><div class="card"><p><a href="/docs">API documentation ↗</a> &nbsp;·&nbsp; <a href="/api/v1/health">Health check ↗</a> &nbsp;·&nbsp; <a href="/">Public homepage ↗</a></p></div></section>
<div class="footer">SMART MUSIC API · Owner dashboard · Keep your credentials private</div></div>"""
    return HTMLResponse(page_shell("Owner Dashboard", body))


@app.post("/owner/keys")
async def create_key(request: Request, _: str = Depends(require_owner)):
    form = await request.form()
    label = str(form.get("label", "Telegram Music Bot")).strip()[:80] or "Telegram Music Bot"
    raw = "SMART_" + secrets.token_urlsafe(36)
    prefix = raw[:14]
    with db() as con:
        con.execute("INSERT INTO api_keys(label,key_hash,key_prefix,created_at) VALUES(?,?,?,?)",
                    (label, key_digest(raw), prefix, datetime.now(timezone.utc).isoformat()))
    body = """<div class="wrap"><header class="top"><div class="brand"><div class="logo">♫</div><div><strong>SMART MUSIC API</strong><small>Secure key management</small></div></div><span class="pill">KEY CREATED</span></header>
<section class="hero"><div class="eyebrow">Generation successful</div><h1>Your API key is ready.</h1><p>Copy this key now. For security, the full key is never stored and cannot be displayed again.</p></section>
<div class="card"><div class="eyebrow">New API key</div><div class="keybox" id="apiKey">""" + escape(raw) + """</div><button class="btn" onclick="navigator.clipboard.writeText(document.getElementById('apiKey').innerText).then(()=>this.innerText='Copied ✓')">Copy API key</button><p>Use this header in your bot request:</p><code>X-API-Key: YOUR_GENERATED_KEY</code><p><a href="/owner">← Back to Owner Dashboard</a></p></div></div>"""
    return HTMLResponse(page_shell("API Key Created", body))


@app.post("/owner/keys/{key_id}/revoke")
def revoke_key(key_id: int, _: str = Depends(require_owner)):
    with db() as con:
        cur = con.execute("UPDATE api_keys SET active=0 WHERE id=?", (key_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Key not found")
    return RedirectResponse("/owner", status_code=303)


@app.get(API_PREFIX + "/health")
def health():
    return {"ok": True, "service": APP_NAME, "version": "1.1.0"}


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

@app.get("/download")
def download_media(
    url: str = Query(..., min_length=3, max_length=2048),
    type: str = Query("video", pattern="^(audio|video)$"),
    api_key: Optional[str] = Query(default=None),
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
):
    """Download media the caller owns or is authorized to download from YouTube."""
    require_api_key(x_api_key or api_key)

    # Bot integrations may send either a full YouTube URL or an 11-character video ID.
    media_url = url.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", media_url):
        media_url = "https://www.youtube.com/watch?v=" + media_url

    parsed = urlparse(media_url)
    host = (parsed.hostname or "").lower()
    allowed_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtube-nocookie.com"}
    if parsed.scheme != "https" or not (host in allowed_hosts or host.endswith(".youtube.com")):
        raise HTTPException(status_code=400, detail="Only HTTPS YouTube URLs are supported.")

    # If an owner-configured provider exists, continue using it. Otherwise use
    # the API service's own yt-dlp installation for permitted downloads.
    if AUTHORIZED_MEDIA_PROVIDER_URL:
        import httpx
        provider_headers = {}
        if AUTHORIZED_MEDIA_PROVIDER_KEY:
            provider_headers["X-API-Key"] = AUTHORIZED_MEDIA_PROVIDER_KEY
        try:
            with httpx.Client(timeout=httpx.Timeout(300.0, connect=15.0), follow_redirects=True) as client:
                response = client.get(
                    AUTHORIZED_MEDIA_PROVIDER_URL,
                    params={"url": media_url, "type": type},
                    headers=provider_headers,
                )
                response.raise_for_status()
                content_type = response.headers.get("content-type", "application/octet-stream")
                if "json" in content_type or "text/html" in content_type:
                    raise HTTPException(status_code=502, detail="Configured provider did not return media.")
                suffix = ".mp3" if type == "audio" else ".mp4"
                tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                try:
                    tmp.write(response.content)
                    tmp.close()
                    return FileResponse(tmp.name, media_type=content_type,
                                        filename=os.path.basename(tmp.name),
                                        background=BackgroundTask(os.unlink, tmp.name))
                except Exception:
                    tmp.close()
                    if os.path.exists(tmp.name):
                        os.unlink(tmp.name)
                    raise
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Configured media provider failed: {exc.__class__.__name__}")

    temp_dir = tempfile.mkdtemp(prefix="smart-music-")
    output_template = os.path.join(temp_dir, "%(title).120s-%(id)s.%(ext)s")
    ydl_opts = {
        "outtmpl": output_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
        "retries": 2,
        "fragment_retries": 2,
    }
    if type == "audio":
        ydl_opts.update({
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        })
    else:
        ydl_opts.update({
            "format": "best[height<=720][ext=mp4]/best[height<=720]/best",
            "merge_output_format": "mp4",
        })

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([media_url])
        files = [p for p in glob.glob(os.path.join(temp_dir, "*"))
                 if os.path.isfile(p) and not p.endswith((".part", ".ytdl"))]
        if not files:
            raise HTTPException(status_code=502, detail="Downloader finished but no media file was created.")
        file_path = max(files, key=os.path.getsize)
        media_type = "audio/mpeg" if type == "audio" else "video/mp4"
        return FileResponse(
            file_path,
            media_type=media_type,
            filename=os.path.basename(file_path),
            background=BackgroundTask(shutil.rmtree, temp_dir, ignore_errors=True),
        )
    except HTTPException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    except yt_dlp.utils.DownloadError:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(status_code=502, detail="YouTube could not provide this media. It may be unavailable or restricted.")
    except Exception as exc:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(status_code=502, detail=f"Media download failed: {exc.__class__.__name__}")
