# SMART MUSIC API

Railway-ready FastAPI service with owner-managed API keys, YouTube metadata search, and a bot-compatible `GET /download` endpoint.

## Deploy on Railway

1. Connect this repository to a Railway service and deploy with the included Dockerfile.
2. Add a Railway Volume mounted at `/app/data` so API keys persist across deployments.
3. Set these variables:
   - `OWNER_USERNAME`: owner panel username
   - `OWNER_PASSWORD`: strong, private password
   - `DATABASE_PATH=/app/data/keys.db`
   - `DOWNLOAD_PATH=/app/data/downloads`
   - `YOUTUBE_API_KEY`: optional; use your own YouTube Data API key for search
4. Open `/owner`, sign in, and create an API key.
5. Set the bot service variables:
   - `ARTISTBOTS_API_URL` = the Railway public domain, with no path
   - `ARTISTBOTS_KEY` = the generated key

## Endpoints

- `GET /` service homepage
- `GET /health` and `GET /api/v1/health`
- `GET /docs` Swagger UI
- `GET /owner` owner panel (HTTP Basic)
- `POST /owner/keys` create key (owner auth)
- `POST /owner/keys/{key_id}/revoke` revoke key (owner auth)
- `GET /api/v1/search?q=...` search metadata (API key required; requires your own `YOUTUBE_API_KEY`)
- `GET /download?url=VIDEO_ID&type=video&api_key=...` binary media response (API key required)

The download route is compatible with the Navya Music bot's existing request shape and returns a binary response, not JSON.

## Important

Use this service only for media you own or are authorized to download, and comply with provider terms and applicable copyright law. This service does not use browser cookies or bypass access controls. Search requires your own YouTube Data API key. Do not publish owner credentials or API keys.
