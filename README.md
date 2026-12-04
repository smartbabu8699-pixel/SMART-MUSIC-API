# SMART MUSIC API

Dark premium owner dashboard and owner-managed API keys for compatible Telegram music bots.

## Features
- Dark premium, mobile-friendly homepage and owner dashboard
- HTTP Basic protected owner panel at `/owner`
- Owner profile, Telegram numeric ID, support group, community group and updates channel
- Generate unique API keys; only SHA-256 hashes are stored and raw keys are shown once
- Revoke keys and view request counts
- API-key protected YouTube metadata search at `/api/v1/search`
- Health endpoint at `/api/v1/health`
- SQLite database suitable for a Railway persistent volume

## Railway deployment
1. Deploy this GitHub repository on Railway.
2. Add variables:
   - `OWNER_USERNAME`: owner login name (example: `smartowner`)
   - `OWNER_PASSWORD`: a long, private password
   - `OWNER_NAME`: dashboard display name (default: `SMART OWNER`)
   - `OWNER_ID`: Telegram numeric owner ID
   - `SUPPORT_GROUP`: support group URL
   - `GROUP_LINK`: community group URL
   - `CHANNEL_LINK`: updates channel URL (a `@username` is also accepted)
   - `YOUTUBE_API_KEY`: YouTube Data API v3 key (needed for search)
   - `DATABASE_PATH`: `/app/data/keys.db`
3. Add a Railway Volume mounted at `/app/data` so API keys survive redeploys.
4. Deploy and open `/owner`; the browser will ask for the owner username/password.
5. Generate a key and copy it immediately.

## API usage
Health: `GET /api/v1/health`

Search: `GET /api/v1/search?q=Arijit%20Singh&type=all&limit=10`

Send header: `X-API-Key: SMART_your_generated_key`

Types: `all`, `audio`, `video`.

## Important
The search endpoint returns video metadata and official watch URLs. It does not extract or proxy copyrighted audio/video streams. To add playback, connect a separately authorized media provider and implement its adapter. Search requires a valid YouTube Data API v3 key and its quota.
