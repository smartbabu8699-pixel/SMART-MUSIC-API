# SMART MUSIC API

Private owner dashboard and API-key service for compatible Telegram music bots.

## Included
- Python 3.11 Docker deployment for Railway.
- Owner-only dashboard at `/owner` using HTTP Basic authentication.
- Generate/revoke API keys; only SHA-256 hashes are stored.
- YouTube Data API v3 metadata search at `/api/v1/search`.
- Health endpoints at `/health` and `/api/v1/health`.
- Bot-compatible `GET /download?url=...&type=audio|video&api_key=...`.
- Supports the bot's legacy `api_key` query parameter and the `X-API-Key` header.
- SQLite key database suitable for a Railway Volume.

## Railway setup
1. Deploy this repository to Railway.
2. Set the environment variables below.
3. Add a Railway Volume mounted at `/app/data` so API keys survive redeploys.
4. Deploy, open `/owner`, sign in, and generate a key.
5. Copy the key once and set it as `ARTISTBOTS_KEY` in your music bot service.
6. Set `ARTISTBOTS_API_URL` in the bot to this API service's public URL.

### Variables
- `OWNER_USERNAME`: owner login (example: `smartowner`).
- `OWNER_PASSWORD`: long private password.
- `OWNER_NAME`: dashboard display name.
- `OWNER_ID`: Telegram numeric owner ID.
- `SUPPORT_GROUP`, `GROUP_LINK`, `CHANNEL_LINK`: Telegram links.
- `DATABASE_PATH`: `/app/data/keys.db`.
- `YOUTUBE_API_KEY`: YouTube Data API v3 key for metadata search.

### Authorized media provider
The API does not independently extract or bypass YouTube streams. To enable the bot's binary `/download` route, configure:
- `AUTHORIZED_MEDIA_PROVIDER_URL`: exact endpoint URL of a provider you are authorized to use. It must accept GET parameters `url` and `type` (`audio` or `video`) and return media bytes.
- `AUTHORIZED_MEDIA_PROVIDER_KEY`: optional credential forwarded as `X-API-Key`.

If the provider URL is blank, `/download` returns HTTP 503 with a clear configuration message rather than 404. The API never fetches arbitrary client-supplied host URLs.

## Endpoints
- `GET /`: public homepage.
- `GET /health`: Railway health check.
- `GET /api/v1/health`: API health.
- `GET /api/v1/key/check`: validate a key using `X-API-Key`.
- `GET /api/v1/search?q=artist&type=all&limit=10`: YouTube metadata search; requires `X-API-Key`.
- `GET /download?url=VIDEO_ID&type=video&api_key=SMART_...`: media bytes from configured authorized provider; requires a generated key.
- `GET /docs`: interactive API docs.

## Bot Railway variables
```env
ARTISTBOTS_API_URL=https://YOUR-API-SERVICE.up.railway.app
ARTISTBOTS_KEY=YOUR_GENERATED_SMART_KEY
ENABLE_API=True
ENABLE_COOKIES_FALLBACK=True
```
Replace the examples with your actual values. Never commit secrets to GitHub.

## Local run
```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```
