# SMART MUSIC API

Owner-managed API key panel and search API for compatible Telegram music bots.

## Features
- HTTP Basic protected owner panel at `/owner`
- Generate unique API keys; only the key hash is stored and the raw key is shown once
- Revoke keys by disabling them in the database
- API-key protected search endpoint at `/api/v1/search`
- Health endpoint at `/api/v1/health`
- SQLite database suitable for a Railway persistent volume

## Railway deployment
1. Deploy this GitHub repository on Railway.
2. Add variables:
   - `OWNER_USERNAME`: owner login name
   - `OWNER_PASSWORD`: a long, private password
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
