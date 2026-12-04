# SMART MUSIC API 3.0

A clean Railway-ready YouTube music API using FastAPI and yt-dlp. Search, resolve temporary audio stream URLs, and download content you own or are authorized to use. API keys are created and revoked from an owner-only panel.

## Deploy on Railway

1. Deploy this GitHub repository with the included Dockerfile.
2. Add a Railway Volume mounted at `/app/data` so API keys survive redeploys.
3. Set these Railway Variables:

```env
OWNER_USERNAME=smartowner
OWNER_PASSWORD=use-a-long-unique-password
DATABASE_PATH=/app/data/keys.db
DOWNLOAD_PATH=/app/data/downloads
```

4. Open `/health`; expect JSON with `"ok": true`.
5. Open `/owner` and sign in using the owner credentials. Create an API key and save it securely.

No YouTube Data API key is required for search. Search is powered by yt-dlp's YouTube search extractor. YouTube can change its delivery systems, so no public endpoint can promise uninterrupted extraction.

## Endpoints

| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| GET | `/` | No | Home |
| GET | `/health` | No | Health + database |
| GET | `/api/v1/health` | No | Versioned health |
| GET | `/docs` | No | Swagger docs |
| GET | `/owner` | Owner Basic Auth | Owner key panel |
| POST | `/owner/keys` | Owner Basic Auth | Create API key |
| POST | `/owner/keys/{key_id}/revoke` | Owner Basic Auth | Revoke key |
| GET | `/api/v1/search?q=song` | API key | Search 10 results |
| GET | `/api/v1/stream/{video_id}` | API key | Resolve temporary audio URL |
| GET | `/download?url=VIDEO_ID&type=audio` | API key | Download MP3 |
| GET | `/download?url=VIDEO_ID&type=video` | API key | Download MP4 |

Send API keys in the `X-API-Key` header. Query parameter `api_key` is also supported for older bot integrations.

## Example

```bash
curl -H "X-API-Key: YOUR_KEY" "https://YOUR_DOMAIN/api/v1/search?q=Arijit%20Singh"
curl -H "X-API-Key: YOUR_KEY" "https://YOUR_DOMAIN/api/v1/stream/VIDEO_ID"
curl -L -H "X-API-Key: YOUR_KEY" "https://YOUR_DOMAIN/download?url=VIDEO_ID&type=audio" -o song.mp3
```

Stream URLs expire and must be resolved again when needed. Download only media you own or have permission to download. This service does not bypass DRM, private-video restrictions, or access controls.

## Runtime

Python 3.11, FastAPI 0.110.3, Starlette 0.37.2, Uvicorn 0.29.0, yt-dlp, FFmpeg. Framework versions are pinned to avoid unreviewed framework upgrades.
