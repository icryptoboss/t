import os
import json
from urllib.parse import quote
from aiohttp import web
from config import BOT_TOKEN, WORKER_URL, CATEGORIES, SHORT_MAP, MINI_APP_SHORT_NAME
from database import (
    db_add_user, db_mark_deleted, db_get_deleted_ids, db_log_watch, db_update_watch_time,
    db_get_stats_data, db_get_top_videos,
    db_toggle_favorite, db_is_favorite, db_get_favorites, db_get_favorite_keys
)
from prober import schedule_latest_refresh, get_fast_session

_cached_bot_username = os.getenv("BOT_USERNAME", "").lstrip("@")

async def _get_bot_username_web() -> str:
    global _cached_bot_username
    if _cached_bot_username:
        return _cached_bot_username
    if not BOT_TOKEN:
        return ""
    try:
        session = get_fast_session()
        async with session.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe") as resp:
            if resp.status == 200:
                data = await resp.json()
                _cached_bot_username = (data.get("result") or {}).get("username", "") or ""
    except Exception:
        pass
    return _cached_bot_username

# =========================================================
# HOMEPAGE
# =========================================================

async def serve_homepage():
    """Premium category-selection homepage, accessible directly from the hosted URL."""

    cats_json = json.dumps([
        {
            "key": k,
            "title": v["title"],
            "max": v["max"],
            "short": v["short"]
        }
        for k, v in CATEGORIES.items()
    ])

    html = (
        """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="referrer" content="no-referrer">
<title>FreeVid &#8212; Stream Free Videos</title>
<meta name="description" content="Stream free videos across multiple categories. Instant playback, swipe to navigate.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
html,body{min-height:100%;background:#07070f;color:#fff;font-family:'Inter',sans-serif;overflow-x:hidden}
.bg-orbs{position:fixed;inset:0;pointer-events:none;z-index:0;overflow:hidden}
.orb{position:absolute;border-radius:50%;filter:blur(80px);opacity:0.2;animation:drift 20s ease-in-out infinite alternate}
.orb1{width:500px;height:500px;background:#7c3aed;top:-150px;left:-100px;animation-delay:0s}
.orb2{width:420px;height:420px;background:#ec4899;top:35%;right:-100px;animation-delay:-7s}
.orb3{width:360px;height:360px;background:#3b82f6;bottom:-80px;left:25%;animation-delay:-14s}
@keyframes drift{0%{transform:translate(0,0) scale(1)}100%{transform:translate(25px,30px) scale(1.08)}}
.wrap{position:relative;z-index:1;max-width:960px;margin:0 auto;padding:48px 20px 72px}
.hero{text-align:center;margin-bottom:52px}
.logo-row{display:inline-flex;align-items:center;gap:14px;margin-bottom:16px}
.logo-icon{width:52px;height:52px;background:linear-gradient(135deg,#7c3aed,#ec4899);border-radius:16px;display:flex;align-items:center;justify-content:center;font-size:24px;color:#fff;box-shadow:0 8px 28px rgba(124,58,237,0.55)}
.logo-text{font-size:36px;font-weight:900;letter-spacing:-1.5px;background:linear-gradient(135deg,#a78bfa,#f9a8d4,#fb923c);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text}
.tagline{color:rgba(255,255,255,0.38);font-size:14px;letter-spacing:0.5px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(262px,1fr));gap:18px}
.card{position:relative;display:block;text-decoration:none;background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.07);border-radius:22px;padding:28px 24px 24px;overflow:hidden;cursor:pointer;transition:transform .28s cubic-bezier(.34,1.56,.64,1),box-shadow .28s ease,border-color .28s ease;-webkit-tap-highlight-color:transparent}
.card-glow{position:absolute;inset:0;background:var(--c);opacity:0;transition:opacity .3s ease;pointer-events:none}
.card:hover,.card:active{transform:translateY(-6px) scale(1.01);box-shadow:0 28px 56px rgba(0,0,0,0.45),0 0 0 1.5px var(--c);border-color:var(--c)}
.card:hover .card-glow,.card:active .card-glow{opacity:0.06}
.card-line{position:absolute;top:0;left:0;right:0;height:3px;background:linear-gradient(90deg,var(--c),var(--c2));border-radius:22px 22px 0 0;box-shadow:0 0 14px var(--c)}
.card-emoji{font-size:44px;line-height:1;margin-bottom:14px;display:block}
.card-title{font-size:16px;font-weight:800;letter-spacing:0.7px;color:#fff;margin-bottom:6px}
.card-sub{font-size:12px;color:rgba(255,255,255,0.38);margin-bottom:22px;display:flex;align-items:center;gap:7px}
.live-dot{width:7px;height:7px;border-radius:50%;background:var(--c);box-shadow:0 0 8px var(--c);animation:blink 2s ease-in-out infinite;flex-shrink:0}
@keyframes blink{0%,100%{opacity:1}50%{opacity:0.4}}
.card-btn{display:inline-flex;align-items:center;gap:7px;padding:10px 22px;background:linear-gradient(135deg,var(--c),var(--c2));border-radius:50px;font-size:13px;font-weight:700;color:#fff;letter-spacing:0.3px;box-shadow:0 4px 14px rgba(0,0,0,0.35);transition:transform .2s ease,box-shadow .2s ease}
.card:hover .card-btn,.card:active .card-btn{transform:scale(1.07);box-shadow:0 6px 22px rgba(0,0,0,0.4),0 0 16px var(--c)}
.footer{text-align:center;margin-top:60px;color:rgba(255,255,255,0.13);font-size:12px;letter-spacing:0.4px}
@media(max-width:480px){.wrap{padding:30px 12px 48px}.logo-text{font-size:28px}.grid{grid-template-columns:1fr 1fr;gap:12px}.card{padding:18px 14px 16px}.card-emoji{font-size:32px;margin-bottom:10px}.card-title{font-size:13px}.card-sub{margin-bottom:14px}.card-btn{font-size:12px;padding:8px 14px}}
</style>
</head>
<body>
<div class="bg-orbs">
  <div class="orb orb1"></div>
  <div class="orb orb2"></div>
  <div class="orb orb3"></div>
</div>
<div class="wrap">
  <div class="hero">
    <div class="logo-row">
      <div class="logo-icon">&#9654;</div>
      <span class="logo-text">FreeVid</span>
    </div>
    <p class="tagline">&#10022; &nbsp;Choose a category &amp; start watching instantly&nbsp; &#10022;</p>
  </div>
  <div class="grid" id="grid"></div>
  <div class="footer">Swipe &#8597; to navigate &nbsp;&bull;&nbsp; Swipe &#8596; to skip 10</div>
</div>
<script>
const cats = __CATS_JSON__;

// Preserve Telegram user ID across homepage navigation (never fall back to Web Guest)
const _tg = (window.Telegram && window.Telegram.WebApp) ? window.Telegram.WebApp : null;
if (_tg && _tg.ready) { try { _tg.ready(); } catch(e) {} }
const _tgUser = (_tg && _tg.initDataUnsafe && _tg.initDataUnsafe.user) ? _tg.initDataUnsafe.user : null;
const _urlUid = new URLSearchParams(window.location.search).get("uid") || "";
const viewerUid = (_tgUser && _tgUser.id) ? _tgUser.id : (_urlUid && /^[0-9]+$/.test(_urlUid) ? Number(_urlUid) : 0);
const uidQuery = viewerUid > 0 ? `&uid=${viewerUid}` : "";

const accents = {
  "indian":     ["#f97316","#ef4444"],
  "desi":       ["#ef4444","#f97316"],
  "spicy":      ["#f43f5e","#fb923c"],
  "stories":    ["#8b5cf6","#ec4899"],
  "hotshots":   ["#e11d48","#f97316"],
  "bunny":      ["#ec4899","#a855f7"],
  "reels":      ["#06b6d4","#3b82f6"],
  "desimoja":   ["#10b981","#06b6d4"],
  "anyhd":      ["#f59e0b","#ef4444"],
  "desinx":     ["#ec4899","#f43f5e"]
};

const grid = document.getElementById("grid");

// Featured Top Videos card (cross-category 70%+ watched)
const topCard = document.createElement("a");
topCard.href = viewerUid > 0 ? `/top?uid=${viewerUid}` : "/top";
topCard.className = "card";
topCard.style.cssText = "--c:#f59e0b;--c2:#ef4444";
topCard.innerHTML = `
  <div class="card-glow"></div>
  <div class="card-line"></div>
  <span class="card-emoji">&#127942;</span>
  <div class="card-title">TOP VIDEOS</div>
  <div class="card-sub">
    <span class="live-dot"></span>
    __TOP_COUNT__ crowd favorites
  </div>
  <span class="card-btn">&#9654;&nbsp; Watch Top</span>
`;
grid.appendChild(topCard);

cats.forEach(cat => {
  const [c, c2] = accents[cat.key] || ["#7c3aed","#ec4899"];
  const parts = cat.title.split(" ");
  const emoji = parts[0];
  const name  = parts.slice(1).join(" ");
  const count = Number(cat.max).toLocaleString();

  const a = document.createElement("a");
  a.href  = `/?category=${cat.key}&n=1${uidQuery}`;
  a.className = "card";
  a.style.cssText = `--c:${c};--c2:${c2}`;
  a.innerHTML = `
    <div class="card-glow"></div>
    <div class="card-line"></div>
    <span class="card-emoji">${emoji}</span>
    <div class="card-title">${name}</div>
    <div class="card-sub">
      <span class="live-dot"></span>
      ${count} videos available
    </div>
    <span class="card-btn">&#9654;&nbsp; Play Now</span>
  `;
  grid.appendChild(a);
});
</script>
</body>
</html>"""
        .replace("__CATS_JSON__", cats_json)
        .replace("__TOP_COUNT__", str(len(db_get_top_videos(limit=100))))
    )

    return web.Response(text=html, content_type="text/html")


# =========================================================
# API: MARK DELETED (from Web client on playback failure)
# =========================================================

async def api_mark_deleted(request):
    try:
        data = await request.json()
        category = data.get("category")
        n = int(data.get("n", 0))
        if category in CATEGORIES and n > 0:
            db_mark_deleted(category, n)
            return web.json_response({"ok": True, "marked": n})
    except Exception as e:
        pass
    return web.json_response({"ok": False}, status=400)


# =========================================================
# API: WATCH TRACKING & ANALYTICS DASHBOARD
# =========================================================

async def api_track_watch(request):
    try:
        data = await request.json()
        category = data.get("category")
        n = int(data.get("n", 0))
        uid = int(data.get("user_id", 0) or 0)
        uname = str(data.get("user_name", "") or "").strip()
        dur = int(round(float(data.get("duration_sec", 7) or 7)))
        vlen = int(round(float(data.get("video_len_sec", 0) or 0)))
        comp = 1 if data.get("completed") else 0
        # Short videos (<10s) only count when client explicitly signals comp=1 (2+ manual repeats).
        if 0 < vlen < 10:
            if not comp:
                return web.json_response({"ok": True, "skipped": "short_needs_repeat"})
        elif dur < 7:
            return web.json_response({"ok": False}, status=400)
        if category in CATEGORIES and n > 0:
            if uid > 0:
                db_add_user(uid, uname)
            ts = db_log_watch(uid, category, n, duration_sec=dur, video_len_sec=vlen, completed=comp)
            return web.json_response({"ok": True, "watched_at": ts})
    except Exception:
        pass
    return web.json_response({"ok": False}, status=400)


async def api_track_time(request):
    try:
        data = await request.json()
        category = data.get("category")
        n = int(data.get("n", 0))
        uid = int(data.get("user_id", 0) or 0)
        dur = int(round(float(data.get("duration_sec", 0) or 0)))
        vlen = int(round(float(data.get("video_len_sec", 0) or 0)))
        comp = 1 if data.get("completed") else 0
        watched_at = data.get("watched_at", "")
        if 0 < vlen < 10 and not comp:
            return web.json_response({"ok": True, "skipped": "short_needs_repeat"})
        if category in CATEGORIES and n > 0 and (dur >= 7 or (comp and 0 < vlen < 10)) and watched_at:
            db_update_watch_time(uid, category, n, watched_at, dur, video_len_sec=vlen, completed=comp)
            return web.json_response({"ok": True})
    except Exception:
        pass
    return web.json_response({"ok": False}, status=400)


async def api_favorite(request):
    try:
        data = await request.json()
        category = data.get("category")
        n = int(data.get("n", 0))
        uid = int(data.get("user_id", 0) or 0)
        uname = str(data.get("user_name", "") or "").strip()
        if category in CATEGORIES and n > 0 and uid > 0:
            db_add_user(uid, uname)
            saved = db_toggle_favorite(uid, category, n)
            return web.json_response({"ok": True, "saved": saved})
    except Exception:
        pass
    return web.json_response({"ok": False}, status=400)


async def api_favorites(request):
    q = request.rel_url.query
    uid_raw = q.get("uid", "0").strip()
    uid = int(uid_raw) if uid_raw.lstrip("-").isdigit() else 0
    videos = db_get_favorites(uid, limit=100) if uid > 0 else []
    return web.json_response({"ok": True, "count": len(videos), "videos": videos})


async def api_prepare_share(request):
    """Create a Telegram PreparedInlineMessage with an inline Play button so
    Mini App users can pick a chat directly via Telegram.WebApp.shareMessage()."""
    try:
        data = await request.json()
        category = data.get("category", "")
        n = int(data.get("n", 0))
        uid = int(data.get("user_id", 0) or 0)
        if category not in CATEGORIES or n <= 0:
            return web.json_response({"ok": False}, status=400)
        cfg = CATEGORIES[category]
        short = cfg["short"]
        username = await _get_bot_username_web()
        if not username or not uid or not BOT_TOKEN:
            return web.json_response({"ok": False, "username": username, "short": short})
        if MINI_APP_SHORT_NAME:
            deep_link = f"https://t.me/{username}/{MINI_APP_SHORT_NAME}?startapp={short}_{n}"
        else:
            deep_link = f"https://t.me/{username}?start={short}_{n}"
        payload = {
            "user_id": uid,
            "result": {
                "type": "article",
                "id": f"share_{short}_{n}",
                "title": f"{cfg['title']} • Video #{n:,}",
                "input_message_content": {
                    "message_text": f"🎬 <b>{cfg['title']}</b> • Video <b>#{n:,}</b>",
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
                "reply_markup": {
                    "inline_keyboard": [
                        [{"text": "▶ Watch", "url": deep_link}]
                    ]
                },
            },
            "allow_user_chats": True,
            "allow_group_chats": True,
            "allow_channel_chats": True,
            "allow_bot_chats": False,
        }
        session = get_fast_session()
        async with session.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/savePreparedInlineMessage",
            json=payload,
        ) as resp:
            res = await resp.json()
            if res.get("ok") and (res.get("result") or {}).get("id"):
                return web.json_response({
                    "ok": True,
                    "id": res["result"]["id"],
                    "username": username,
                    "short": short,
                })
        return web.json_response({"ok": False, "username": username, "short": short})
    except Exception:
        return web.json_response({"ok": False}, status=400)


async def api_top_videos(request):
    q = request.rel_url.query
    limit_raw = q.get("limit", "100").strip()
    limit = int(limit_raw) if limit_raw.isdigit() else 100
    videos = db_get_top_videos(limit=min(200, max(1, limit)))
    return web.json_response({"ok": True, "count": len(videos), "videos": videos})


async def api_stats(request):
    q = request.rel_url.query
    uid_raw = q.get("uid", "").strip()
    uid = int(uid_raw) if uid_raw.lstrip("-").isdigit() else None
    days_raw = q.get("days", "30").strip()
    days = int(days_raw) if days_raw.isdigit() else 30
    cat_filter = q.get("category", "").strip() or None
    tz_raw = q.get("tz", "-330").strip()
    try:
        tz_offset = int(tz_raw)
    except ValueError:
        tz_offset = -330

    data = db_get_stats_data(uid=uid, days=days, category_filter=cat_filter, tz_offset_min=tz_offset)
    return web.json_response(data)


async def serve_stats_dashboard(request):
    q = request.rel_url.query
    uid_raw = q.get("uid", "").strip()
    initial_uid = int(uid_raw) if uid_raw.lstrip("-").isdigit() else None
    cats_json = json.dumps([{"key": k, "title": v["title"]} for k, v in CATEGORIES.items()])

    html = (
        """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>FreeVid Analytics Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
body{background:#07070f;color:#f8fafc;font-family:'Inter',sans-serif;min-height:100vh;padding:24px 16px 64px}
.wrap{max-width:1160px;margin:0 auto}
.topbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:14px;margin-bottom:24px}
.brand{display:flex;align-items:center;gap:12px}
.brand-icon{width:42px;height:42px;border-radius:12px;background:linear-gradient(135deg,#7c3aed,#ec4899);display:flex;align-items:center;justify-content:center;font-size:20px}
.brand h1{font-size:22px;font-weight:800;letter-spacing:-0.5px}
.brand p{font-size:12px;color:#94a3b8}
.nav-links{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.btn{background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.1);color:#fff;padding:8px 14px;border-radius:10px;font-size:13px;font-weight:600;text-decoration:none;cursor:pointer;transition:all .15s}
.btn:hover{background:rgba(255,255,255,0.14)}
.btn.active{background:linear-gradient(135deg,#7c3aed,#ec4899);border-color:transparent}
.filters{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:22px;align-items:center}
select,input{background:#111122;border:1px solid rgba(255,255,255,0.12);color:#fff;padding:9px 12px;border-radius:10px;font-size:13px;font-family:inherit;outline:none}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:14px;margin-bottom:22px}
.kpi{background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);border-radius:16px;padding:18px}
.kpi-label{font-size:12px;color:#94a3b8;margin-bottom:6px;font-weight:600}
.kpi-val{font-size:26px;font-weight:800;background:linear-gradient(135deg,#fff,#cbd5e1);-webkit-background-clip:text;-webkit-text-fill-color:transparent}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:18px;margin-bottom:22px}
.card{background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);border-radius:18px;padding:20px}
.card h2{font-size:15px;font-weight:700;margin-bottom:14px;color:#e2e8f0;display:flex;justify-content:space-between;align-items:center}
.chart-box{position:relative;height:250px}
.table-wrap{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:10px 12px;text-align:left;border-bottom:1px solid rgba(255,255,255,0.06)}
th{color:#94a3b8;font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:0.4px}
tr.clickable{cursor:pointer;transition:background .15s}
tr.clickable:hover{background:rgba(124,58,237,0.14)}
.pill{display:inline-block;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:600;background:rgba(124,58,237,0.2);color:#c4b5fd}
.muted{color:#94a3b8;font-size:12px}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="brand">
      <div class="brand-icon">&#128202;</div>
      <div>
        <h1 id="page-title">FreeVid Analytics</h1>
        <p id="page-sub">Real-time watch statistics &amp; usage insights</p>
      </div>
    </div>
    <div class="nav-links">
      <a class="btn" href="/">&#8962; Home</a>
      <button class="btn" id="reset-user-btn" style="display:none">All Users</button>
    </div>
  </div>

  <div class="filters">
    <button class="btn period-btn" data-days="1">Today</button>
    <button class="btn period-btn" data-days="7">7 Days</button>
    <button class="btn period-btn active" data-days="30">30 Days</button>
    <button class="btn period-btn" data-days="0">All Time</button>
    <select id="cat-filter"><option value="">All Categories</option></select>
    <select id="user-filter" style="display:none"><option value="">All Users</option></select>
  </div>

  <div class="kpis">
    <div class="kpi"><div class="kpi-label">Total Watched</div><div class="kpi-val" id="k-total">0</div></div>
    <div class="kpi"><div class="kpi-label">Screen Time</div><div class="kpi-val" id="k-screentime">0s</div></div>
    <div class="kpi"><div class="kpi-label">Avg Watch Time</div><div class="kpi-val" id="k-avgtime">0s</div></div>
    <div class="kpi"><div class="kpi-label">Today</div><div class="kpi-val" id="k-today">0</div></div>
    <div class="kpi"><div class="kpi-label">This Week</div><div class="kpi-val" id="k-week">0</div></div>
    <div class="kpi"><div class="kpi-label">This Month</div><div class="kpi-val" id="k-month">0</div></div>
    <div class="kpi"><div class="kpi-label">Favorite Category</div><div class="kpi-val" id="k-cat" style="font-size:18px">-</div></div>
    <div class="kpi"><div class="kpi-label">Peak Hour</div><div class="kpi-val" id="k-hour">-</div></div>
  </div>

  <div class="charts">
    <div class="card"><h2>Daily Watch Trend</h2><div class="chart-box"><canvas id="c-daily"></canvas></div></div>
    <div class="card"><h2>Watches by Category</h2><div class="chart-box"><canvas id="c-cats"></canvas></div></div>
    <div class="card"><h2>Hourly Activity (Time of Day)</h2><div class="chart-box"><canvas id="c-hourly"></canvas></div></div>
    <div class="card"><h2>Weekly &amp; Monthly Usage</h2><div class="chart-box"><canvas id="c-monthly"></canvas></div></div>
  </div>

  <div class="card" id="users-card" style="margin-bottom:22px;display:none">
    <h2>
      <span>Users Usage Breakdown</span>
      <input type="text" id="user-search" placeholder="Search user ID or name...">
    </h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>User</th><th>Total</th><th>Screen Time</th><th>Today</th><th>7D</th><th>30D</th><th>Top Category</th><th>Last Active</th></tr></thead>
        <tbody id="users-tbody"></tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <h2>Recent Watch Activity</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>User</th><th>Category</th><th>Video</th><th>Duration</th><th>Watched At</th></tr></thead>
        <tbody id="recent-tbody"></tbody>
      </table>
    </div>
  </div>
</div>

<script>
const ALL_CATS = __CATS_JSON__;
const INITIAL_UID = __INIT_UID__;
let selectedUid = INITIAL_UID;
let selectedDays = 30;
let selectedCat = "";
let charts = {};

const catSelect = document.getElementById("cat-filter");
ALL_CATS.forEach(c => {
  const o = document.createElement("option");
  o.value = c.key; o.textContent = c.title;
  catSelect.appendChild(o);
});

const userSelect = document.getElementById("user-filter");
const resetUserBtn = document.getElementById("reset-user-btn");

document.querySelectorAll(".period-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".period-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    selectedDays = Number(btn.dataset.days);
    loadStats();
  });
});

catSelect.addEventListener("change", () => { selectedCat = catSelect.value; loadStats(); });
userSelect.addEventListener("change", () => {
  selectedUid = userSelect.value === "" ? null : Number(userSelect.value);
  loadStats();
});
resetUserBtn.addEventListener("click", () => {
  selectedUid = null;
  userSelect.value = "";
  loadStats();
});

function renderChart(id, type, labels, datasets, extraOpts = {}) {
  if (charts[id]) charts[id].destroy();
  const ctx = document.getElementById(id).getContext("2d");
  charts[id] = new Chart(ctx, {
    type,
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#cbd5e1" } } },
      scales: type === "doughnut" ? {} : {
        x: { ticks: { color: "#94a3b8" }, grid: { color: "rgba(255,255,255,0.05)" } },
        y: { beginAtZero: true, ticks: { color: "#94a3b8", precision: 0 }, grid: { color: "rgba(255,255,255,0.05)" } }
      },
      ...extraOpts
    }
  });
}

let allUsersCache = [];
document.getElementById("user-search").addEventListener("input", e => renderUsersTable(e.target.value.toLowerCase()));

function fmtDur(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60), s = sec % 60;
  const h = Math.floor(m / 60), rm = m % 60;
  return h > 0 ? `${h}h ${rm}m` : `${m}m ${s}s`;
}

function renderUsersTable(q = "") {
  const tbody = document.getElementById("users-tbody");
  tbody.innerHTML = "";
  allUsersCache
    .filter(u => !q || String(u.user_id).includes(q) || (u.name || "").toLowerCase().includes(q))
    .forEach(u => {
      const tr = document.createElement("tr");
      tr.className = "clickable";
      tr.innerHTML = `<td><strong>${u.name}</strong> <span class="muted">#${u.user_id}</span></td>
        <td><b>${u.total}</b></td><td>${fmtDur(u.screen_time_sec)}</td><td>${u.today}</td><td>${u.week}</td><td>${u.month}</td>
        <td><span class="pill">${u.top_category}</span></td><td class="muted">${u.last_watched}</td>`;
      tr.onclick = () => { selectedUid = u.user_id; userSelect.value = String(u.user_id); loadStats(); };
      tbody.appendChild(tr);
    });
}

async function loadStats() {
  const tz = new Date().getTimezoneOffset();
  let url = `/api/stats?days=${selectedDays}&tz=${tz}`;
  if (selectedUid !== null) url += `&uid=${selectedUid}`;
  if (selectedCat) url += `&category=${encodeURIComponent(selectedCat)}`;

  const res = await fetch(url);
  const data = await res.json();
  if (!data.ok) return;

  const s = data.summary;
  document.getElementById("k-total").textContent = s.total.toLocaleString();
  document.getElementById("k-screentime").textContent = fmtDur(s.screen_time_sec);
  document.getElementById("k-avgtime").textContent = fmtDur(s.avg_sec);
  document.getElementById("k-today").textContent = s.today.toLocaleString();
  document.getElementById("k-week").textContent = s.week.toLocaleString();
  document.getElementById("k-month").textContent = s.month.toLocaleString();
  document.getElementById("k-cat").textContent = s.top_category;
  document.getElementById("k-hour").textContent = s.peak_hour === null ? "-" : `${String(s.peak_hour).padStart(2,"0")}:00`;

  if (INITIAL_UID !== null) {
    document.getElementById("page-title").textContent = "My Watch Usage";
    document.getElementById("page-sub").textContent = `User #${INITIAL_UID} personal activity`;
  } else if (selectedUid !== null) {
    document.getElementById("page-title").textContent = `User #${selectedUid} Usage`;
    resetUserBtn.style.display = "inline-block";
  } else {
    document.getElementById("page-title").textContent = "FreeVid Analytics";
    resetUserBtn.style.display = "none";
  }

  renderChart("c-daily", "line", data.daily.map(d => d.date.slice(5)), [{
    label: "Videos Watched", data: data.daily.map(d => d.count),
    borderColor: "#ec4899", backgroundColor: "rgba(236,72,153,0.18)", fill: true, tension: 0.35
  }]);

  const palette = ["#7c3aed","#ec4899","#f97316","#06b6d4","#10b981","#eab308","#ef4444","#3b82f6","#a855f7"];
  renderChart("c-cats", "doughnut", data.categories.map(c => c.title), [{
    data: data.categories.map(c => c.count),
    backgroundColor: data.categories.map((_, i) => palette[i % palette.length]),
    borderWidth: 0
  }]);

  renderChart("c-hourly", "bar", Array.from({length:24}, (_,i) => `${String(i).padStart(2,"0")}h`), [{
    label: "Watches", data: data.hourly, backgroundColor: "#7c3aed", borderRadius: 6
  }]);

  renderChart("c-monthly", "bar", data.monthly.map(m => m.label), [{
    label: "Monthly Watches", data: data.monthly.map(m => m.count), backgroundColor: "#06b6d4", borderRadius: 6
  }]);

  if (INITIAL_UID === null && data.users && data.users.length) {
    document.getElementById("users-card").style.display = "block";
    userSelect.style.display = "inline-block";
    const prevVal = userSelect.value;
    userSelect.innerHTML = '<option value="">All Users</option>';
    data.users.forEach(u => {
      const o = document.createElement("option");
      o.value = u.user_id; o.textContent = `${u.name} (#${u.user_id}) — ${u.total}`;
      userSelect.appendChild(o);
    });
    if (selectedUid !== null) userSelect.value = String(selectedUid);
    else userSelect.value = prevVal;
    allUsersCache = data.users;
    renderUsersTable(document.getElementById("user-search").value.toLowerCase());
  } else if (INITIAL_UID !== null) {
    document.getElementById("users-card").style.display = "none";
  }

  const rTbody = document.getElementById("recent-tbody");
  rTbody.innerHTML = "";
  data.recent.forEach(r => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${r.name} <span class="muted">#${r.user_id}</span></td>
      <td><span class="pill">${r.title}</span></td>
      <td>#${r.video_id}</td>
      <td>${fmtDur(r.duration_sec)}</td>
      <td class="muted">${r.watched_at}</td>`;
    rTbody.appendChild(tr);
  });
}

loadStats();
</script>
</body>
</html>"""
        .replace("__CATS_JSON__", cats_json)
        .replace("__INIT_UID__", "null" if initial_uid is None else str(initial_uid))
    )
    return web.Response(text=html, content_type="text/html")


# =========================================================
# MINI APP
# =========================================================

async def mini_app(request):

    q = request.rel_url.query
    exact = q.get("exact", "0") == "1"

    # Support Direct Mini App deep links: ?tgWebAppStartParam=vi_1105 or ?startapp=vi_1105
    start_param = (q.get("tgWebAppStartParam") or q.get("startapp") or "").strip()
    if start_param and "_" in start_param and "category" not in q:
        sp_short, sp_vid = start_param.rsplit("_", 1)
        if sp_short in SHORT_MAP and sp_vid.isdigit():
            category = SHORT_MAP[sp_short]
            raw_n = sp_vid
            exact = True
        else:
            return await serve_homepage()
    elif "category" not in q:
        return await serve_homepage()
    else:
        category = q.get("category", "indian")
        raw_n = q.get("n", "1")

    if category not in CATEGORIES:
        return await serve_homepage()

    config = CATEGORIES[category]
    short = config["short"]
    rev = q.get("rev", "0") == "1"
    uid_raw = q.get("uid", "0").strip()
    user_id = int(uid_raw) if uid_raw.lstrip("-").isdigit() else 0

    # If Latest mode or n="max", open immediately at current max and refresh in background
    if raw_n in ("max", "latest", "-1") or (rev and (raw_n == "max" or "n" not in q)):
        n = config["max"]
        schedule_latest_refresh(category)
    else:
        try:
            n = int(raw_n)
            if not exact and n > config["max"]:
                schedule_latest_refresh(category)
        except (ValueError, TypeError):
            n = config["min"]

    if not exact:
        if n < config["min"]:
            n = config["min"]

        if n > config["max"]:
            n = config["max"]

    # Build limits & active segments JSON dynamically so JS always sees current bounds
    limits_json = json.dumps(
        {k: [v["min"], v["max"]] for k, v in CATEGORIES.items()}
    )
    segments_json = json.dumps(
        {
            k: [
                [s[0], max(s[1], v["max"]) if idx == len(v["segments"]) - 1 else s[1]]
                for idx, s in enumerate(v["segments"])
            ]
            for k, v in CATEGORIES.items() if "segments" in v and v["segments"]
        }
    )

    # Fetch known deleted IDs for this category to skip immediately on client side
    deleted_ids_json = json.dumps(db_get_deleted_ids(category))

    custom_templates_json = json.dumps(
        {k: v["url_template"] for k, v in CATEGORIES.items() if "url_template" in v}
    )
    custom_referers_json = json.dumps(
        {k: v.get("referer", "") for k, v in CATEGORIES.items() if "url_template" in v}
    )
    saved_keys_json = json.dumps(db_get_favorite_keys(user_id) if user_id > 0 else [])
    bot_username = await _get_bot_username_web()

    html = f"""
<!DOCTYPE html>
<html>

<head>

<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{config["title"]} • FreeVid</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>

<style>

html, body {{
    margin:0;
    padding:0;
    width:100%;
    height:100%;
    background:black;
    overflow:hidden;
    overscroll-behavior:none;
    touch-action:none;
}}

video {{
    width:100%;
    height:100%;
    object-fit:contain;
    background:black;
}}

#top {{
    position:fixed;
    top:10px;
    left:10px;
    z-index:999;
    color:white;
    background:rgba(0,0,0,0.55);
    padding:8px 12px;
    border-radius:10px;
    font-family:sans-serif;
    font-size:13px;
    backdrop-filter:blur(6px);
    -webkit-backdrop-filter:blur(6px);
}}

#top-right {{
    position:fixed;
    top:10px;
    right:10px;
    z-index:999;
    display:flex;
    align-items:center;
    gap:8px;
}}

.action-btn {{
    color:white;
    background:rgba(0,0,0,0.55);
    padding:8px 14px;
    border-radius:10px;
    font-family:sans-serif;
    font-size:13px;
    text-decoration:none;
    backdrop-filter:blur(6px);
    -webkit-backdrop-filter:blur(6px);
    transition:background 0.2s ease, transform 0.15s ease;
    display:inline-flex;
    align-items:center;
    gap:5px;
    cursor:pointer;
    border:1px solid rgba(255,255,255,0.12);
    outline:none;
}}

.action-btn:hover, .action-btn:active {{
    background:rgba(255,255,255,0.2);
    transform:scale(1.05);
}}

#reverse-badge {{
    display:{"inline-flex" if rev else "none"};
    background:rgba(239,68,68,0.7);
    color:white;
    padding:2px 6px;
    border-radius:6px;
    font-size:10px;
    font-weight:bold;
    margin-left:4px;
}}

#spinner {{
    position:fixed;
    top:50%;
    left:50%;
    width:42px;
    height:42px;
    margin:-21px 0 0 -21px;
    border:3px solid rgba(255,255,255,0.2);
    border-top-color:#fff;
    border-radius:50%;
    animation:fvspin 0.8s linear infinite;
    z-index:998;
    pointer-events:none;
    display:none;
}}
@keyframes fvspin{{to{{transform:rotate(360deg)}}}}

</style>

</head>

<body>

<div id="spinner"></div>
<div id="top"><span id="top-text"></span><span id="reverse-badge">LATEST</span></div>

<div id="top-right">
    <button id="fav-btn" class="action-btn" title="Save / Favorite (F)">&#129293;</button>
    <button id="share-btn" class="action-btn" title="Share (S)">&#128279;</button>
    <button id="rand-btn" class="action-btn" title="Play Random Video (R)">&#127922;</button>
    <a id="home-btn" class="action-btn" href="/">&#8962;</a>
</div>

<video
id="player"
controls
autoplay
preload="auto"
playsinline
webkit-playsinline
referrerpolicy="no-referrer"
></video>

<script>

let category = "{category}";
let short = "{short}";
let botUsername = "{bot_username}";
let n = {n};
const _tgApp = (window.Telegram && window.Telegram.WebApp) ? window.Telegram.WebApp : null;
if(_tgApp) {{
    try {{ _tgApp.ready(); }} catch(e) {{}}
    try {{ if(_tgApp.expand) _tgApp.expand(); }} catch(e) {{}}
    try {{ if(_tgApp.disableVerticalSwipes) _tgApp.disableVerticalSwipes(); }} catch(e) {{}}
}}
const _tgUser = (_tgApp && _tgApp.initDataUnsafe && _tgApp.initDataUnsafe.user) ? _tgApp.initDataUnsafe.user : null;
let viewerUid = {user_id} || (_tgUser && _tgUser.id ? _tgUser.id : 0);
let viewerName = _tgUser ? [_tgUser.first_name || "", _tgUser.last_name || ""].join(" ").trim() : "";
const _homeLink = document.getElementById("home-btn");
if(_homeLink && viewerUid > 0) _homeLink.href = "/?uid=" + viewerUid;
let watchSec = 0;
let watchCounted = false;
let activeWatchedAt = "";
let watchCat = category;
let watchVid = n;
let videoReady = false;
let isReverse = {"true" if rev else "false"};
let shortPlayCounts = {{}};
let manualReplays = 0;
let seenNearEnd = false;
let savedSet = new Set({saved_keys_json});

let player = document.getElementById("player");
let topText = document.getElementById("top-text");
let randBtn = document.getElementById("rand-btn");
let favBtn = document.getElementById("fav-btn");
let shareBtn = document.getElementById("share-btn");

function shareCurrentVideo() {{
    haptic("light");
    const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
    const inlineCode = short + "_" + n;
    const deepLink = botUsername ? ("https://t.me/" + botUsername + "?start=" + inlineCode) : window.location.href;
    const fallbackBrowserShare = () => {{
        const shareUrl = "https://t.me/share/url?url=" + encodeURIComponent(deepLink) + "&text=" + encodeURIComponent(category.toUpperCase() + " • Video #" + n);
        if(tg && tg.openTelegramLink) tg.openTelegramLink(shareUrl);
        else window.open(shareUrl, "_blank");
    }};
    const tryInline = () => {{
        if(tg && typeof tg.switchInlineQuery === "function") {{
            try {{ tg.switchInlineQuery(inlineCode, ["users", "groups", "channels"]); return; }} catch(e) {{}}
        }}
        fallbackBrowserShare();
    }};
    if(tg && typeof tg.shareMessage === "function" && viewerUid) {{
        fetch("/api/prepare_share", {{
            method: "POST",
            headers: {{"Content-Type": "application/json"}},
            body: JSON.stringify({{user_id: viewerUid, category: category, n: n}})
        }})
        .then(r => r.json())
        .then(d => {{
            if(d && d.ok && d.id) {{
                tg.shareMessage(d.id, sent => {{ /* user completed or cancelled */ }});
            }} else {{
                tryInline();
            }}
        }})
        .catch(tryInline);
        return;
    }}
    tryInline();
}}

shareBtn.addEventListener("click", shareCurrentVideo);

function haptic(style) {{
    try {{
        if(window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.HapticFeedback) {{
            window.Telegram.WebApp.HapticFeedback.impactOccurred(style || "light");
        }}
    }} catch(e) {{}}
}}

function updateFavBtn() {{
    let isFav = savedSet.has(category + ":" + n);
    favBtn.innerHTML = isFav ? "&#10084;&#65039;" : "&#129293;";
    favBtn.style.borderColor = isFav ? "rgba(239,68,68,0.8)" : "rgba(255,255,255,0.12)";
    favBtn.style.background = isFav ? "rgba(239,68,68,0.28)" : "rgba(0,0,0,0.55)";
}}

function toggleFav() {{
    if(!viewerUid) {{
        haptic("light");
        return;
    }}
    fetch("/api/favorite", {{
        method: "POST",
        headers: {{"Content-Type": "application/json"}},
        body: JSON.stringify({{user_id: viewerUid, user_name: viewerName, category: category, n: n}})
    }})
    .then(r => r.json())
    .then(d => {{
        if(d && d.ok) {{
            let k = category + ":" + n;
            if(d.saved) {{ savedSet.add(k); haptic("medium"); }}
            else {{ savedSet.delete(k); haptic("light"); }}
            updateFavBtn();
        }}
    }})
    .catch(() => {{}});
}}

favBtn.addEventListener("click", toggleFav);

let limits = {limits_json};
let segmentsMap = {segments_json};
let deletedSet = new Set({deleted_ids_json});
let customTemplates = {custom_templates_json};
let customReferers = {custom_referers_json};

let skipRetries = 0;
const MAX_SKIP_RETRIES = 250;
let isRandomMode = false;

function clamp(num, direction) {{
    let min = limits[category][0];
    let max = limits[category][1];

    if(num < min) num = min;
    if(num > max) num = max;

    let segs = segmentsMap[category];
    if(!segs || !segs.length) return num;

    for(let i = 0; i < segs.length; i++) {{
        if(num >= segs[i][0] && num <= segs[i][1]) return num;
    }}

    if((direction || 1) >= 0) {{
        for(let i = 0; i < segs.length; i++) {{
            if(segs[i][0] >= num) return segs[i][0];
        }}
        return segs[segs.length - 1][1];
    }} else {{
        for(let i = segs.length - 1; i >= 0; i--) {{
            if(segs[i][1] <= num) return segs[i][1];
        }}
        return segs[0][0];
    }}
}}

function pickRandomId() {{
    let segs = segmentsMap[category];
    if(segs && segs.length) {{
        let totalW = 0;
        for(let i = 0; i < segs.length; i++) totalW += Math.max(1, segs[i][1] - segs[i][0] + 1);
        let r = Math.random() * totalW;
        for(let i = 0; i < segs.length; i++) {{
            let w = Math.max(1, segs[i][1] - segs[i][0] + 1);
            if(r < w) return Math.floor(Math.random() * w) + segs[i][0];
            r -= w;
        }}
    }}
    let min = limits[category][0];
    let max = limits[category][1];
    return Math.floor(Math.random() * (max - min + 1)) + min;
}}

function getNextAvailable(startNum, direction) {{
    let min = limits[category][0];
    let max = limits[category][1];
    let step = direction >= 0 ? 1 : -1;
    let cur = clamp(startNum, step);
    let attempts = 0;

    while(cur >= min && cur <= max && attempts < 300) {{
        if(!deletedSet.has(cur)) {{
            return cur;
        }}
        cur = clamp(cur + step, step);
        attempts++;
    }}
    return clamp(startNum, step);
}}

function getVideoLen() {{
    return (isFinite(player.duration) && player.duration > 0) ? Math.round(player.duration) : 0;
}}

function isVideoQualified(ended) {{
    let vlen = getVideoLen();
    // Videos <10s only qualify for Top Videos after 2+ manual/loop repeats
    if(vlen > 0 && vlen < 10) {{
        return manualReplays >= 2;
    }}
    return Boolean(ended || (vlen >= 10 && watchSec >= vlen * 0.7));
}}

function flushWatchTime(useBeacon, ended) {{
    let vlen = getVideoLen();
    let isDone = isVideoQualified(ended);
    let isShort = (vlen > 0 && vlen < 10);
    if(!watchCounted && isShort && isDone) {{
        watchCounted = true;
        let payload = JSON.stringify({{
            user_id: viewerUid,
            user_name: viewerName,
            category: watchCat,
            n: watchVid,
            duration_sec: Math.max(Math.round(watchSec), vlen * manualReplays),
            video_len_sec: vlen,
            completed: 1
        }});
        if(useBeacon && navigator.sendBeacon) {{
            navigator.sendBeacon("/api/track_watch", new Blob([payload], {{type: "application/json"}}));
        }} else {{
            fetch("/api/track_watch", {{
                method: "POST",
                headers: {{"Content-Type": "application/json"}},
                body: payload,
                keepalive: true
            }})
            .then(r => r.json())
            .then(d => {{ if(d && d.watched_at) activeWatchedAt = d.watched_at; }})
            .catch(() => {{}});
        }}
        return;
    }}
    if(!watchCounted || !activeWatchedAt || (watchSec < 7 && !(isShort && isDone))) return;
    let payload = JSON.stringify({{
        user_id: viewerUid,
        category: watchCat,
        n: watchVid,
        watched_at: activeWatchedAt,
        duration_sec: Math.round(watchSec),
        video_len_sec: vlen,
        completed: isDone ? 1 : 0
    }});
    if(useBeacon && navigator.sendBeacon) {{
        navigator.sendBeacon("/api/track_time", new Blob([payload], {{type: "application/json"}}));
    }} else {{
        fetch("/api/track_time", {{
            method: "POST",
            headers: {{"Content-Type": "application/json"}},
            body: payload,
            keepalive: true
        }}).catch(() => {{}});
    }}
}}

function loadVideo(num, direction, exactInitial) {{
    flushWatchTime(false);

    direction = direction || (isReverse ? -1 : 1);
    if(!exactInitial) {{
        num = getNextAvailable(clamp(num, direction), direction);
    }}

    n = num;
    watchSec = 0;
    watchCounted = false;
    activeWatchedAt = "";
    watchCat = category;
    watchVid = n;
    videoReady = false;
    manualReplays = shortPlayCounts[category + ":" + n] || 0;
    seenNearEnd = false;
    updateFavBtn();

    // Cloudflare Worker handles Referer spoofing — zero Render bandwidth
    function getStreamUrl(vidId) {{
        if(customTemplates[category]) {{
            let f = Math.floor(vidId / 1000) * 1000;
            let raw = customTemplates[category]
                .split("{{" + "folder" + "}}").join(f)
                .split("{{" + "n" + "}}").join(vidId);
            let wb = "{WORKER_URL}";
            if(wb) {{
                let ref = customReferers[category] || "";
                return wb + "/proxy?url=" + encodeURIComponent(raw) + (ref ? "&ref=" + encodeURIComponent(ref) : "");
            }}
            return raw;
        }}
        return "{WORKER_URL}/" + short + "/" + vidId;
    }}

    player.src = getStreamUrl(n);
    player.dataset.doneSent = "";

    topText.innerText =
        category.toUpperCase() + " • #" + n;

    player.load();

    let playPromise = player.play();
    if(playPromise !== undefined) {{
        playPromise.catch(err => {{
            // Auto-play was prevented or waiting for interaction
        }});
    }}

    // Cancel any previous deferred warm-up request
    if(window._preloadAbort) {{ try {{ window._preloadAbort.abort(); }} catch(e) {{}} window._preloadAbort = null; }}
    window._nextWarmUrl = getStreamUrl(getNextAvailable(isReverse ? n - 1 : n + 1, isReverse ? -1 : 1));
    window._warmedUrl = "";
}}

const _spinner = document.getElementById("spinner");
function _showSpin(on) {{ if(_spinner) _spinner.style.display = on ? "block" : "none"; }}
function _warmNextVideo() {{
    const u = window._nextWarmUrl;
    if(!u || window._warmedUrl === u) return;
    window._warmedUrl = u;
    try {{
        window._preloadAbort = new AbortController();
        fetch(u, {{ headers: {{ "Range": "bytes=0-262143" }}, signal: window._preloadAbort.signal }}).catch(() => {{}});
    }} catch(e) {{}}
}}
player.addEventListener("loadstart", () => _showSpin(true));
player.addEventListener("waiting", () => _showSpin(true));
player.addEventListener("playing", () => _showSpin(false));
player.addEventListener("pause", () => _showSpin(false));
player.addEventListener("canplay", () => _showSpin(false));
player.addEventListener("canplaythrough", _warmNextVideo);
player.addEventListener("stalled", () => {{
    if(!player.paused && player.readyState < 3) _showSpin(true);
}});

// Auto-skip deleted/broken files: mark in database and advance to next
player.onerror = () => {{
    if(skipRetries < MAX_SKIP_RETRIES) {{
        skipRetries++;
        deletedSet.add(n);
        // Report to backend to persist in database
        try {{
            fetch("/api/mark_deleted", {{
                method: "POST",
                headers: {{"Content-Type": "application/json"}},
                body: JSON.stringify({{category: category, n: n}})
            }}).catch(() => {{}});
        }} catch(e) {{}}

        // Skip to next video (or re-roll if random)
        let nextN = isRandomMode ? pickRandomId() : (isReverse ? n - 1 : n + 1);
        loadVideo(nextN, isReverse ? -1 : 1);
    }}
}};

player.onloadeddata = () => {{
    skipRetries = 0;
    videoReady = true;
}};

player.ontimeupdate = () => {{
    let vlen = getVideoLen();
    if(vlen > 0 && player.currentTime >= vlen * 0.7) {{
        if(!seenNearEnd && vlen < 10 && watchSec >= Math.max(2, vlen * 0.5)) {{
            const k = watchCat + ":" + watchVid;
            manualReplays = (shortPlayCounts[k] || 0) + 1;
            shortPlayCounts[k] = manualReplays;
            if(manualReplays >= 2) {{
                flushWatchTime(false, false);
            }}
        }}
        seenNearEnd = true;
    }}
}};

player.onseeked = () => {{
    let vlen = getVideoLen();
    // Manual replay: user dragged back near start after watching >=70%
    if(seenNearEnd && player.currentTime <= 1.2 && vlen > 0 && vlen < 10) {{
        seenNearEnd = false;
    }}
}};

// Count active screen time (7s rule for normal videos; <10s requires 2+ manual repeats)
setInterval(() => {{
    if(!videoReady || document.visibilityState !== "visible") return;
    if(player.paused || player.ended) return;

    watchSec += 1;
    let vlen = getVideoLen();
    let isShort = (vlen > 0 && vlen < 10);
    let isDone = isVideoQualified(false);
    if(!watchCounted && ((isShort && isDone) || (!isShort && watchSec >= 7))) {{
        watchCounted = true;
        fetch("/api/track_watch", {{
            method: "POST",
            headers: {{"Content-Type": "application/json"}},
            body: JSON.stringify({{
                user_id: viewerUid,
                user_name: viewerName,
                category: watchCat,
                n: watchVid,
                duration_sec: Math.round(watchSec),
                video_len_sec: vlen,
                completed: isDone ? 1 : 0
            }})
        }})
        .then(r => r.json())
        .then(d => {{ if(d && d.watched_at) activeWatchedAt = d.watched_at; }})
        .catch(() => {{}});
    }} else if(watchCounted && (watchSec % 15 === 0 || (isDone && !player.dataset.doneSent))) {{
        if(isDone) player.dataset.doneSent = "1";
        flushWatchTime(false, false);
    }}
}}, 1000);

window.addEventListener("pagehide", () => flushWatchTime(true, false));
document.addEventListener("visibilitychange", () => {{
    if(document.visibilityState === "hidden") flushWatchTime(true, false);
}});

loadVideo(n, isReverse ? -1 : 1, {"true" if exact else "false"});

// auto next (follows reverse mode if active)
player.onended = () => {{
    flushWatchTime(false, true);
    if(isReverse) {{
        loadVideo(n - 1, -1);
    }} else {{
        loadVideo(n + 1, 1);
    }}
}};

// Random video button
randBtn.addEventListener("click", () => {{
    haptic("light");
    isRandomMode = true;
    loadVideo(pickRandomId(), 1);
}});

// Desktop keyboard controls
document.addEventListener("keydown", e => {{
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : "";
    if(tag === "input" || tag === "textarea" || tag === "select") return;
    if(e.key === "ArrowUp" || e.key === "k" || e.key === "K") {{
        e.preventDefault(); haptic("light");
        loadVideo(isReverse ? n - 1 : n + 1, isReverse ? -1 : 1);
    }} else if(e.key === "ArrowDown" || e.key === "j" || e.key === "J") {{
        e.preventDefault(); haptic("light");
        loadVideo(isReverse ? n + 1 : n - 1, isReverse ? 1 : -1);
    }} else if(e.key === "ArrowRight") {{
        e.preventDefault(); haptic("light");
        loadVideo(isReverse ? n - 10 : n + 10, isReverse ? -1 : 1);
    }} else if(e.key === "ArrowLeft") {{
        e.preventDefault(); haptic("light");
        loadVideo(isReverse ? n + 10 : n - 10, isReverse ? 1 : -1);
    }} else if(e.key === " ") {{
        e.preventDefault();
        if(player.paused) player.play().catch(() => {{}}); else player.pause();
    }} else if(e.key === "r" || e.key === "R") {{
        haptic("light"); isRandomMode = true; loadVideo(pickRandomId(), 1);
    }} else if(e.key === "f" || e.key === "F") {{
        toggleFav();
    }} else if(e.key === "s" || e.key === "S") {{
        shareCurrentVideo();
    }} else if(e.key === "m" || e.key === "M") {{
        player.muted = !player.muted;
    }}
}});

// fullscreen
player.addEventListener("play", async () => {{

    if(!document.fullscreenElement) {{

        try {{

            await player.requestFullscreen();

        }} catch(err) {{}}
    }}
}});

// gestures
let startX = 0;
let startY = 0;
let ignoreSwipe = false;

document.addEventListener("touchstart", e => {{
    startX = e.touches[0].clientX;
    startY = e.touches[0].clientY;
    // Ignore drags starting on bottom video scrubber/controls bar
    ignoreSwipe = startY > window.innerHeight - 65;
}});

document.addEventListener("touchend", e => {{
    if(ignoreSwipe) return;

    let endX = e.changedTouches[0].clientX;
    let endY = e.changedTouches[0].clientY;

    let dx = endX - startX;
    let dy = endY - startY;

    // vertical ±1 (reversed when isReverse is active)
    if(Math.abs(dy) > Math.abs(dx)) {{

        if(dy < -50) {{
            haptic("heavy");
            loadVideo(isReverse ? n - 1 : n + 1, isReverse ? -1 : 1);
        }}

        if(dy > 50) {{
            haptic("heavy");
            loadVideo(isReverse ? n + 1 : n - 1, isReverse ? 1 : -1);
        }}
    }}

    // horizontal ±10
    else {{

        if(dx < -50) {{
            haptic("heavy");
            loadVideo(isReverse ? n - 10 : n + 10, isReverse ? -1 : 1);
        }}

        if(dx > 50) {{
            haptic("heavy");
            loadVideo(isReverse ? n + 10 : n - 10, isReverse ? 1 : -1);
        }}
    }}
}});

</script>

</body>
</html>
"""

    return web.Response(
        text=html,
        content_type="text/html"
    )

# =========================================================
# PLAYLIST PLAYER (Top Videos & Saved / Favorites)
# =========================================================

async def _render_playlist_player(request, mode: str = "top"):
    idx_raw = request.rel_url.query.get("idx", "0").strip()
    start_idx = int(idx_raw) if idx_raw.isdigit() else 0
    uid_raw = request.rel_url.query.get("uid", "0").strip()
    user_id = int(uid_raw) if uid_raw.lstrip("-").isdigit() else 0

    if mode == "saved":
        videos = db_get_favorites(user_id, limit=100) if user_id > 0 else []
        page_title = "&#10084;&#65039; Saved &bull; FreeVid"
        empty_title = "&#10084;&#65039; No Saved Videos Yet"
        empty_desc = "Tap the heart button while watching any video or in Telegram chat to save it here."
        badge_bg = "linear-gradient(135deg,#ec4899,#ef4444)"
    else:
        videos = db_get_top_videos(limit=100)
        page_title = "&#127942; Top Videos &bull; FreeVid"
        empty_title = "&#127942; No Top Videos Yet"
        empty_desc = "Videos appear here when viewers watch 70%+ (or repeat &lt;10s clips 2+ times) or save them as favorites."
        badge_bg = "linear-gradient(135deg,#f59e0b,#ef4444)"

    videos_json = json.dumps(videos)
    saved_keys_json = json.dumps(db_get_favorite_keys(user_id) if user_id > 0 else [])
    custom_templates_json = json.dumps(
        {k: v["url_template"] for k, v in CATEGORIES.items() if "url_template" in v}
    )
    custom_referers_json = json.dumps(
        {k: v.get("referer", "") for k, v in CATEGORIES.items() if "url_template" in v}
    )
    bot_username = await _get_bot_username_web()

    html = f"""<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{page_title}</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
html,body{{margin:0;padding:0;width:100%;height:100%;background:#07070f;color:#fff;overflow:hidden;overscroll-behavior:none;touch-action:none;font-family:'Inter',sans-serif}}
video{{width:100%;height:100%;object-fit:contain;background:#000}}
#top{{position:fixed;top:10px;left:10px;z-index:999;display:flex;align-items:center;gap:6px;flex-wrap:wrap;background:rgba(0,0,0,0.6);padding:7px 12px;border-radius:10px;font-size:13px;backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}}
.rank-badge{{background:{badge_bg};color:#fff;padding:2px 7px;border-radius:6px;font-size:11px;font-weight:800}}
.meta-badge{{background:rgba(255,255,255,0.14);color:#fff;padding:2px 7px;border-radius:6px;font-size:11px;font-weight:600}}
#top-right{{position:fixed;top:10px;right:10px;z-index:999;display:flex;gap:8px}}
.action-btn{{color:#fff;background:rgba(0,0,0,0.6);padding:8px 12px;border-radius:10px;font-size:13px;text-decoration:none;border:1px solid rgba(255,255,255,0.12);cursor:pointer;backdrop-filter:blur(6px)}}
.action-btn:active{{transform:scale(0.95)}}
#empty{{position:fixed;inset:0;display:none;align-items:center;justify-content:center;flex-direction:column;gap:14px;padding:28px;text-align:center}}
#empty h2{{font-size:22px;margin:0}}
#empty p{{color:rgba(255,255,255,0.55);font-size:14px;max-width:340px;line-height:1.5;margin:0}}
#spinner{{position:fixed;top:50%;left:50%;width:42px;height:42px;margin:-21px 0 0 -21px;border:3px solid rgba(255,255,255,0.2);border-top-color:#fff;border-radius:50%;animation:fvspin 0.8s linear infinite;z-index:998;pointer-events:none;display:none}}
@keyframes fvspin{{to{{transform:rotate(360deg)}}}}
</style>
</head>
<body>
<div id="spinner"></div>
<div id="top">
  <span class="rank-badge" id="rank-badge">#1</span>
  <span id="top-text">Loading...</span>
  <span class="meta-badge" id="meta-badge"></span>
</div>
<div id="top-right">
  <button id="fav-btn" class="action-btn" title="Save / Favorite (F)">&#129293;</button>
  <button id="share-btn" class="action-btn" title="Share (S)">&#128279;</button>
  <button id="rand-btn" class="action-btn" title="Random (R)">&#127922;</button>
  <a id="home-btn" class="action-btn" href="/">&#8962;</a>
</div>
<div id="empty">
  <h2>{empty_title}</h2>
  <p>{empty_desc}</p>
  <a id="empty-home-btn" class="action-btn" href="/">Explore Categories</a>
</div>
<video id="player" controls autoplay preload="auto" playsinline webkit-playsinline referrerpolicy="no-referrer"></video>
<script>
const mode = "{mode}";
const videos = {videos_json};
const workerUrl = "{WORKER_URL}";
const botUsername = "{bot_username}";
const customTemplates = {custom_templates_json};
const customReferers = {custom_referers_json};
let savedSet = new Set({saved_keys_json});
let idx = {start_idx};
const _tgApp = (window.Telegram && window.Telegram.WebApp) ? window.Telegram.WebApp : null;
if(_tgApp) {{
    try {{ _tgApp.ready(); }} catch(e) {{}}
    try {{ if(_tgApp.expand) _tgApp.expand(); }} catch(e) {{}}
    try {{ if(_tgApp.disableVerticalSwipes) _tgApp.disableVerticalSwipes(); }} catch(e) {{}}
}}
const _tgUser = (_tgApp && _tgApp.initDataUnsafe && _tgApp.initDataUnsafe.user) ? _tgApp.initDataUnsafe.user : null;
let viewerUid = {user_id} || (_tgUser && _tgUser.id ? _tgUser.id : 0);
let viewerName = _tgUser ? [_tgUser.first_name || "", _tgUser.last_name || ""].join(" ").trim() : "";
if(viewerUid > 0) {{
  const hb = document.getElementById("home-btn"); if(hb) hb.href = "/?uid=" + viewerUid;
  const ehb = document.getElementById("empty-home-btn"); if(ehb) ehb.href = "/?uid=" + viewerUid;
}}

const player = document.getElementById("player");
const emptyEl = document.getElementById("empty");
const rankBadge = document.getElementById("rank-badge");
const topText = document.getElementById("top-text");
const metaBadge = document.getElementById("meta-badge");
const favBtn = document.getElementById("fav-btn");
const shareBtn = document.getElementById("share-btn");

function shareCurrentVideo() {{
  if(!videos.length || !curCat || !curVid) return;
  haptic("light");
  const v = videos[idx];
  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  const inlineCode = v.short + "_" + v.video_id;
  const deepLink = botUsername ? ("https://t.me/" + botUsername + "?start=" + inlineCode) : window.location.href;
  const fallbackBrowserShare = () => {{
    const shareUrl = "https://t.me/share/url?url=" + encodeURIComponent(deepLink) + "&text=" + encodeURIComponent(v.title + " • Video #" + v.video_id);
    if(tg && tg.openTelegramLink) tg.openTelegramLink(shareUrl);
    else window.open(shareUrl, "_blank");
  }};
  const tryInline = () => {{
    if(tg && typeof tg.switchInlineQuery === "function") {{
      try {{ tg.switchInlineQuery(inlineCode, ["users", "groups", "channels"]); return; }} catch(e) {{}}
    }}
    fallbackBrowserShare();
  }};
  if(tg && typeof tg.shareMessage === "function" && viewerUid) {{
    fetch("/api/prepare_share", {{
      method:"POST", headers:{{"Content-Type":"application/json"}},
      body:JSON.stringify({{user_id:viewerUid, category:curCat, n:curVid}})
    }}).then(r=>r.json()).then(d=>{{
      if(d && d.ok && d.id) tg.shareMessage(d.id);
      else tryInline();
    }}).catch(tryInline);
    return;
  }}
  tryInline();
}}

shareBtn.addEventListener("click", shareCurrentVideo);

let watchSec = 0, watchCounted = false, activeWatchedAt = "", videoReady = false;
let curCat = "", curVid = 0, shortPlayCounts = {{}}, manualReplays = 0, seenNearEnd = false;

function haptic(style) {{
  try {{
    if(window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.HapticFeedback) {{
      window.Telegram.WebApp.HapticFeedback.impactOccurred(style || "light");
    }}
  }} catch(e) {{}}
}}

function updateFavBtn() {{
  const isFav = savedSet.has(curCat + ":" + curVid);
  favBtn.innerHTML = isFav ? "&#10084;&#65039;" : "&#129293;";
  favBtn.style.borderColor = isFav ? "rgba(239,68,68,0.8)" : "rgba(255,255,255,0.12)";
  favBtn.style.background = isFav ? "rgba(239,68,68,0.28)" : "rgba(0,0,0,0.6)";
}}

function toggleFav() {{
  if(!viewerUid || !curCat) return;
  fetch("/api/favorite", {{
    method:"POST", headers:{{"Content-Type":"application/json"}},
    body:JSON.stringify({{user_id:viewerUid, user_name:viewerName, category:curCat, n:curVid}})
  }}).then(r=>r.json()).then(d=>{{
    if(d && d.ok) {{
      const k = curCat + ":" + curVid;
      if(d.saved) {{ savedSet.add(k); haptic("medium"); }}
      else {{ savedSet.delete(k); haptic("light"); }}
      updateFavBtn();
    }}
  }}).catch(()=>{{}});
}}

favBtn.addEventListener("click", toggleFav);

function getStreamUrl(v) {{
  if(customTemplates[v.category]) {{
    const f = Math.floor(v.video_id / 1000) * 1000;
    const raw = customTemplates[v.category]
      .split("{{" + "folder" + "}}").join(f)
      .split("{{" + "n" + "}}").join(v.video_id);
    if(workerUrl) {{
      const ref = customReferers[v.category] || "";
      return workerUrl + "/proxy?url=" + encodeURIComponent(raw) + (ref ? "&ref=" + encodeURIComponent(ref) : "");
    }}
    return raw;
  }}
  return workerUrl + "/" + v.short + "/" + v.video_id;
}}

function getVideoLen() {{
  return (isFinite(player.duration) && player.duration > 0) ? Math.round(player.duration) : 0;
}}

function isQualified(ended) {{
  const vlen = getVideoLen();
  if(vlen > 0 && vlen < 10) return manualReplays >= 2;
  return Boolean(ended || (vlen >= 10 && watchSec >= vlen * 0.7));
}}

function flushWatchTime(useBeacon, ended) {{
  if(!curCat || !curVid) return;
  const vlen = getVideoLen();
  const isShort = (vlen > 0 && vlen < 10);
  const isDone = isQualified(ended);
  if(!watchCounted && isShort && isDone) {{
    watchCounted = true;
    const body = JSON.stringify({{user_id: viewerUid, user_name: viewerName, category: curCat, n: curVid, duration_sec: Math.max(Math.round(watchSec), vlen * manualReplays), video_len_sec: vlen, completed: 1}});
    if(useBeacon && navigator.sendBeacon) navigator.sendBeacon("/api/track_watch", new Blob([body], {{type:"application/json"}}));
    else fetch("/api/track_watch", {{method:"POST", headers:{{"Content-Type":"application/json"}}, body, keepalive:true}}).catch(()=>{{}});
    return;
  }}
  if(!watchCounted || !activeWatchedAt || (watchSec < 7 && !(isShort && isDone))) return;
  const body = JSON.stringify({{user_id: viewerUid, category: curCat, n: curVid, watched_at: activeWatchedAt, duration_sec: Math.round(watchSec), video_len_sec: vlen, completed: isDone ? 1 : 0}});
  if(useBeacon && navigator.sendBeacon) navigator.sendBeacon("/api/track_time", new Blob([body], {{type:"application/json"}}));
  else fetch("/api/track_time", {{method:"POST", headers:{{"Content-Type":"application/json"}}, body, keepalive:true}}).catch(()=>{{}});
}}

function loadAt(i) {{
  if(!videos.length) {{
    player.style.display = "none";
    document.getElementById("top").style.display = "none";
    emptyEl.style.display = "flex";
    return;
  }}
  flushWatchTime(false, false);
  idx = ((i % videos.length) + videos.length) % videos.length;
  const v = videos[idx];
  curCat = v.category; curVid = v.video_id;
  watchSec = 0; watchCounted = false; activeWatchedAt = ""; videoReady = false;
  manualReplays = shortPlayCounts[curCat + ":" + curVid] || 0;
  seenNearEnd = false;
  updateFavBtn();
  rankBadge.textContent = "#" + (idx + 1) + "/" + videos.length;
  topText.textContent = v.title + " • #" + v.video_id;
  if(mode === "top") {{
    const parts = [];
    if(v.completions > 0) parts.push(v.completions + "× 70%+");
    if(v.fav_count > 0) parts.push("❤️ " + v.fav_count);
    metaBadge.textContent = parts.join(" · ");
    metaBadge.style.display = parts.length ? "inline-flex" : "none";
  }} else {{
    metaBadge.textContent = "Saved";
  }}
  player.src = getStreamUrl(v);
  player.dataset.doneSent = "";
  player.load();
  const p = player.play();
  if(p && p.catch) p.catch(()=>{{}});
  if(window._plAbort) {{ try {{ window._plAbort.abort(); }} catch(e) {{}} window._plAbort = null; }}
  if(videos.length > 1) {{
    const nextV = videos[(idx + 1) % videos.length];
    window._plNextUrl = getStreamUrl(nextV);
    window._plWarmed = "";
  }}
}}

const _spinner = document.getElementById("spinner");
function _showSpin(on) {{ if(_spinner) _spinner.style.display = on ? "block" : "none"; }}
function _warmNext() {{
  const u = window._plNextUrl;
  if(!u || window._plWarmed === u) return;
  window._plWarmed = u;
  try {{
    window._plAbort = new AbortController();
    fetch(u, {{ headers: {{ "Range": "bytes=0-262143" }}, signal: window._plAbort.signal }}).catch(()=>{{}});
  }} catch(e) {{}}
}}
player.addEventListener("loadstart", () => _showSpin(true));
player.addEventListener("waiting", () => _showSpin(true));
player.addEventListener("playing", () => _showSpin(false));
player.addEventListener("pause", () => _showSpin(false));
player.addEventListener("canplay", () => _showSpin(false));
player.addEventListener("canplaythrough", _warmNext);
player.addEventListener("stalled", () => {{ if(!player.paused && player.readyState < 3) _showSpin(true); }});

player.onloadeddata = () => {{ videoReady = true; }};
player.ontimeupdate = () => {{
  const vlen = getVideoLen();
  if(vlen > 0 && player.currentTime >= vlen * 0.7) {{
    if(!seenNearEnd && vlen < 10 && watchSec >= Math.max(2, vlen * 0.5)) {{
      const k = curCat + ":" + curVid;
      manualReplays = (shortPlayCounts[k] || 0) + 1;
      shortPlayCounts[k] = manualReplays;
      if(manualReplays >= 2) flushWatchTime(false, false);
    }}
    seenNearEnd = true;
  }}
}};
player.onseeked = () => {{
  const vlen = getVideoLen();
  if(seenNearEnd && player.currentTime <= 1.2 && vlen > 0 && vlen < 10) {{
    seenNearEnd = false;
  }}
}};
player.onended = () => {{
  flushWatchTime(false, true); loadAt(idx + 1);
}};
player.onerror = () => {{
  if(videos.length > 1) {{
    fetch("/api/mark_deleted", {{method:"POST", headers:{{"Content-Type":"application/json"}}, body:JSON.stringify({{category:curCat, n:curVid}})}}).catch(()=>{{}});
    loadAt(idx + 1);
  }}
}};

setInterval(() => {{
  if(!videoReady || document.visibilityState !== "visible" || player.paused || player.ended) return;
  watchSec += 1;
  const vlen = getVideoLen();
  const isShort = (vlen > 0 && vlen < 10);
  const isDone = isQualified(false);
  if(!watchCounted && ((isShort && isDone) || (!isShort && watchSec >= 7))) {{
    watchCounted = true;
    fetch("/api/track_watch", {{
      method:"POST", headers:{{"Content-Type":"application/json"}},
      body:JSON.stringify({{user_id: viewerUid, user_name: viewerName, category: curCat, n: curVid, duration_sec: Math.round(watchSec), video_len_sec: vlen, completed: isDone ? 1 : 0}})
    }}).then(r=>r.json()).then(d=>{{ if(d && d.watched_at) activeWatchedAt = d.watched_at; }}).catch(()=>{{}});
  }} else if(watchCounted && (watchSec % 15 === 0 || (isDone && !player.dataset.doneSent))) {{
    if(isDone) player.dataset.doneSent = "1";
    flushWatchTime(false, false);
  }}
}}, 1000);

window.addEventListener("pagehide", () => flushWatchTime(true, false));
document.addEventListener("visibilitychange", () => {{ if(document.visibilityState === "hidden") flushWatchTime(true, false); }});
document.getElementById("rand-btn").addEventListener("click", () => {{
  haptic("light");
  if(videos.length) loadAt(Math.floor(Math.random() * videos.length));
}});

document.addEventListener("keydown", e => {{
  const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : "";
  if(tag === "input" || tag === "textarea" || tag === "select") return;
  if(e.key === "ArrowUp" || e.key === "ArrowRight" || e.key === "k" || e.key === "K") {{ e.preventDefault(); haptic("light"); loadAt(idx + 1); }}
  else if(e.key === "ArrowDown" || e.key === "ArrowLeft" || e.key === "j" || e.key === "J") {{ e.preventDefault(); haptic("light"); loadAt(idx - 1); }}
  else if(e.key === " ") {{ e.preventDefault(); if(player.paused) player.play().catch(()=>{{}}); else player.pause(); }}
  else if(e.key === "r" || e.key === "R") {{ haptic("light"); if(videos.length) loadAt(Math.floor(Math.random() * videos.length)); }}
  else if(e.key === "f" || e.key === "F") toggleFav();
  else if(e.key === "s" || e.key === "S") shareCurrentVideo();
  else if(e.key === "m" || e.key === "M") player.muted = !player.muted;
}});

let startY = 0, ignoreSwipe = false;
document.addEventListener("touchstart", e => {{
  startY = e.touches[0].clientY;
  ignoreSwipe = startY > window.innerHeight - 65;
}});
document.addEventListener("touchend", e => {{
  if(ignoreSwipe) return;
  const dy = e.changedTouches[0].clientY - startY;
  if(dy < -50) {{ haptic("heavy"); loadAt(idx + 1); }}
  else if(dy > 50) {{ haptic("heavy"); loadAt(idx - 1); }}
}});

loadAt(idx);
</script>
</body>
</html>"""
    return web.Response(text=html, content_type="text/html")


async def serve_top_player(request):
    return await _render_playlist_player(request, mode="top")


async def serve_saved_player(request):
    return await _render_playlist_player(request, mode="saved")


async def api_health(request):
    return web.Response(text="OK")


# =========================================================
# WEB SERVER
# =========================================================

async def start_web(webhook_handler=None, webhook_path=None):

    app = web.Application()

    app.router.add_get("/health", api_health)
    app.router.add_get("/", mini_app)
    app.router.add_get("/top", serve_top_player)
    app.router.add_get("/saved", serve_saved_player)
    app.router.add_get("/stats", serve_stats_dashboard)
    app.router.add_get("/dashboard", serve_stats_dashboard)
    app.router.add_post("/api/mark_deleted", api_mark_deleted)
    app.router.add_post("/api/track_watch", api_track_watch)
    app.router.add_post("/api/track_time", api_track_time)
    app.router.add_post("/api/favorite", api_favorite)
    app.router.add_get("/api/favorites", api_favorites)
    app.router.add_post("/api/prepare_share", api_prepare_share)
    app.router.add_get("/api/stats", api_stats)
    app.router.add_get("/api/top", api_top_videos)

    if webhook_handler and webhook_path:
        app.router.add_post(webhook_path, webhook_handler)

    # no proxy route — Cloudflare Worker handles video streaming

    port = int(
        os.getenv("PORT", 8080)
    )

    runner = web.AppRunner(app)

    await runner.setup()

    site = web.TCPSite(
        runner,
        "0.0.0.0",
        port
    )

    await site.start()
