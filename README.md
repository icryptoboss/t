# FreeVid Telegram Bot & Mini App (Koyeb Clone)

Temporary Koyeb deployment clone configured for **`https://supertg.koyeb.app`**.
The original Render files in the parent folder remain completely untouched.

## Koyeb Setup
1. Push **this folder's contents** to a separate GitHub repo (or set Koyeb's **Root directory** to `koyeb_clone` if using the same repo).
2. On [app.koyeb.com](https://app.koyeb.com/), create a **Web Service** from your GitHub repo:
   - **Builder:** Buildpack (Python `3.11.9` via `runtime.txt`)
   - **Run command:** `python final.py` (also set in `Procfile`)
   - **Port:** `8000` (set `PORT=8000` env var, or match whatever port you expose in Koyeb)
   - **Health check path:** `/health` (returns `200 OK`)
3. Set environment variables:
   - `BOT_TOKEN` — Telegram Bot token from `@BotFather`
   - `WORKER_URL` — Same Cloudflare Worker URL you already use (all users, watch logs, favorites & Top Videos sync automatically from D1!)
   - `ADMIN_ID` — Your numeric Telegram user ID
   - `DB_SECRET` — Same `DB_SECRET` as your Cloudflare Worker
   - `DOMAIN` — `https://supertg.koyeb.app` *(defaulted in `config.py`)*
   - `MINI_APP_SHORT_NAME` — `app` *(defaulted in `config.py`)*
   - `USE_WEBHOOK` — `auto` *(uses `https://supertg.koyeb.app/webhook/...` automatically, falls back to polling if needed)*
   - `PORT` — `8000`
4. **Update `@BotFather` Mini App URL temporarily:**
   - Send `/mybots` → select your bot → **Bot Settings** → **Menu Button** / **Configure Mini App** → update URL to **`https://supertg.koyeb.app`**.
   - Also run `/editapp` (or `/myapps`) for short name `app` and update its Web App URL to **`https://supertg.koyeb.app`**.
   - *(When you switch back to Render later, just point `@BotFather` back to `https://freevid.onrender.com` — your D1 database stays identical on both!)*

## Verify in Koyeb Logs
Look for:
- `[CF-DB] Restored ... watch logs, ... favorites, ... top videos from Cloudflare D1.`
- `[Bot] Webhook mode active: https://supertg.koyeb.app/webhook/***`
