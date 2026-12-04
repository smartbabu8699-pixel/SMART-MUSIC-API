# SMART MUSIC API

A Railway-ready FastAPI service with owner-managed API keys, YouTube metadata search, and a media-download endpoint for content you own or are explicitly authorized to download.

## Features

- Owner-only panel protected with HTTP Basic authentication.
- Create and revoke API keys. Keys are stored as SHA-256 hashes and shown only once.
- API-key authentication through the `X-API-Key` header or the `api_key` query parameter.
- YouTube Data API search at `GET /api/v1/search`.
- Audio/video download routes at `GET /download` and `GET /api/v1/download`.
- SQLite database with WAL mode and persistent storage support.
- Railway Docker deployment with FFmpeg included.

## Deploy on Railway

1. Create a Railway project from this GitHub repository.
2. Deploy using the included `Dockerfile` and `railway.json`.
3. Add a Railway Volume and mount it at **`/app/data`**. This keeps API keys and downloaded temporary files across redeployments.
4. Add the environment variables below in the API service.
5. Redeploy and open `https://YOUR-DOMAIN/health`. A healthy response includes `"ok": true` and `"database": "ok"`.

### Required environment variables

```env
OWNER_USERNAME=smartowner
OWNER_PASSWORD=REPLACE_WITH_A_LONG_UNIQUE_PASSWORD
DATABASE_PATH=/app/data/keys.db
DOWNLOAD_PATH=/app/data/downloads
```

### Optional environment variable

```env
YOUTUBE_API_KEY=YOUR_OWN_YOUTUBE_DATA_API_KEY
```

The search endpoint requires your own YouTube Data API v3 key. Without it, the service still starts and downloads remain separate from search, but `/api/v1/search` returns HTTP 503.

Do not commit real passwords, API keys, or generated SMART API keys to GitHub. Set secrets in Railway Variables.

## Owner panel and API key creation

Open `https://YOUR-DOMAIN/owner` and sign in using `OWNER_USERNAME` and `OWNER_PASSWORD`.

Create a key from the panel, or call the endpoint directly:

```bash
curl -u 'smartowner:YOUR_OWNER_PASSWORD' \
  -H 'Content-Type: application/json' \
  -d '{"label":"SMART MUSIC BOT"}' \
  https://YOUR-DOMAIN/owner/keys
```

Copy the returned `api_key` immediately. The database stores only its hash, so the raw key cannot be displayed again. Revoke a key with:

```bash
curl -u 'smartowner:YOUR_OWNER_PASSWORD' -X POST \
  https://YOUR-DOMAIN/owner/keys/KEY_ID/revoke
```

## API endpoints

| Method | Endpoint | Authentication | Purpose |
|---|---|---|---|
| GET | `/` | None | Service home |
| GET | `/health` | None | Health and database check |
| GET | `/api/v1/health` | None | Versioned health check |
| GET | `/docs` | None | Interactive API documentation |
| GET | `/owner` | Owner Basic Auth | Owner panel |
| POST | `/owner/keys` | Owner Basic Auth | Create API key |
| POST | `/owner/keys/{key_id}/revoke` | Owner Basic Auth | Revoke API key |
| GET | `/api/v1/search?q=...` | API key | Search YouTube metadata |
| GET | `/download?url=...&type=audio` | API key | Download authorized audio |
| GET | `/download?url=...&type=video` | API key | Download authorized video |

The download route also supports `/api/v1/download`. The `type` value is `audio` or `video`; it defaults to `video`. The `url` value can be an HTTPS YouTube URL or an 11-character video ID.

### Example bot requests

Prefer the API-key header so the key does not appear in URLs or access logs:

```bash
curl -H 'X-API-Key: YOUR_SMART_API_KEY' \
  'https://YOUR-DOMAIN/api/v1/search?q=artist%20song'

curl -L -H 'X-API-Key: YOUR_SMART_API_KEY' \
  'https://YOUR-DOMAIN/download?url=VIDEO_ID&type=audio' \
  -o song.mp3
```

If your existing bot only supports query-string authentication, it can continue using `?api_key=YOUR_SMART_API_KEY`.

## Important notes

- Use the download feature only for videos/audio you own or have permission to download. The service does not bypass private-video restrictions, DRM, or access controls.
- YouTube may change its delivery systems. A public video is not guaranteed to be downloadable at every moment; provider-side failures return HTTP 502.
- The Railway volume at `/app/data` is strongly recommended. Without persistent storage, SQLite keys may be lost when the service is recreated.
- FFmpeg is installed by the included Dockerfile and is required for audio conversion and reliable MP4 output.
- Keep owner credentials and API keys private. Rotate them immediately if exposed.
