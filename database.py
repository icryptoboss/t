import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from aiohttp import ClientTimeout
from config import DB_FILE, WORKER_URL, DB_SECRET, CATEGORIES, SHORT_MAP


def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS deleted_videos (
            category TEXT,
            video_id INTEGER,
            reported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (category, video_id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS category_bounds (
            category TEXT PRIMARY KEY,
            min_id INTEGER,
            max_id INTEGER,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS custom_categories (
            cat_key TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            short TEXT NOT NULL UNIQUE,
            url_template TEXT NOT NULL,
            referer TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS watch_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER DEFAULT 0,
            category TEXT NOT NULL,
            video_id INTEGER NOT NULL,
            duration_sec INTEGER DEFAULT 0,
            video_len_sec INTEGER DEFAULT 0,
            completed INTEGER DEFAULT 0,
            watched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        c.execute("ALTER TABLE users ADD COLUMN name TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        c.execute("ALTER TABLE watch_logs ADD COLUMN duration_sec INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        c.execute("ALTER TABLE watch_logs ADD COLUMN video_len_sec INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        c.execute("ALTER TABLE watch_logs ADD COLUMN completed INTEGER DEFAULT 0")
    except Exception:
        pass
    c.execute("""
        CREATE TABLE IF NOT EXISTS favorites (
            user_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            video_id INTEGER NOT NULL,
            saved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, category, video_id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS top_videos (
            category TEXT NOT NULL,
            video_id INTEGER NOT NULL,
            completions INTEGER DEFAULT 0,
            unique_finishers INTEGER DEFAULT 0,
            video_len_sec INTEGER DEFAULT 0,
            avg_watch_sec INTEGER DEFAULT 0,
            last_watched TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (category, video_id)
        )
    """)
    conn.commit()
    conn.close()

init_db()

def db_seed_initial_bounds():
    """Seed initial starting bounds for any missing categories without overwriting existing ones."""
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        defaults = [
            ("indian", 1, 1200),
            ("desi", 1000, 3600),
            ("spicy", 1, 500),
            ("stories", 1, 500),
            ("hotshots", 1000, 5534),
            ("bunny", 1000, 2854),
            ("reels", 52, 561),
            ("desimoja", 26, 540),
            ("anyhd", 1, 2000),
            ("desinx", 20001, 403300),
        ]
        c.executemany("INSERT OR IGNORE INTO category_bounds (category, min_id, max_id) VALUES (?, ?, ?)", defaults)
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[DB] seed_initial_bounds error: {e}")

db_seed_initial_bounds()

def db_add_user(user_id: int, name: str = ""):
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("""
            INSERT INTO users (user_id, name) VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                name = CASE WHEN excluded.name != '' THEN excluded.name ELSE users.name END
        """, (user_id, name or ""))
        changed = c.rowcount > 0
        conn.commit()
        conn.close()
        if changed:
            cf_sync_push("user", {"user_id": user_id, "name": name or ""})
    except Exception as e:
        print(f"[DB] add_user error: {e}")

def _is_completed_watch(duration_sec: int, video_len_sec: int, completed_flag: int = 0) -> int:
    # Short videos (<10s) only qualify for Top Videos when client explicitly
    # signals completed_flag=1 (user manually repeated it 2+ times).
    if 0 < video_len_sec < 10:
        return 1 if completed_flag else 0
    if completed_flag:
        return 1
    if video_len_sec >= 10 and duration_sec >= (video_len_sec * 0.7):
        return 1
    return 0

def _upsert_top_video(c, category: str, video_id: int, duration_sec: int, video_len_sec: int, ts: str):
    """Persist qualified Top Video permanently in top_videos (never pruned by watch_logs LIMIT)."""
    c.execute("""
        SELECT
            SUM(CASE
                WHEN COALESCE(video_len_sec, 0) > 0 AND COALESCE(video_len_sec, 0) < 10
                    THEN CASE WHEN COALESCE(completed, 0) = 1 THEN 1 ELSE 0 END
                WHEN COALESCE(completed, 0) = 1
                    OR (COALESCE(video_len_sec, 0) >= 10 AND duration_sec >= video_len_sec * 0.7)
                    THEN 1
                ELSE 0
            END),
            COUNT(DISTINCT CASE
                WHEN COALESCE(video_len_sec, 0) > 0 AND COALESCE(video_len_sec, 0) < 10
                    THEN CASE WHEN COALESCE(completed, 0) = 1 THEN user_id END
                WHEN COALESCE(completed, 0) = 1
                    OR (COALESCE(video_len_sec, 0) >= 10 AND duration_sec >= video_len_sec * 0.7)
                    THEN user_id
            END),
            MAX(COALESCE(video_len_sec, 0)),
            CAST(ROUND(AVG(duration_sec)) AS INTEGER)
        FROM watch_logs
        WHERE category = ? AND video_id = ?
    """, (category, video_id))
    row = c.fetchone()
    completions = max(1, int((row[0] if row else 0) or 0))
    unique_fin = max(1, int((row[1] if row else 0) or 0))
    vlen = max(int(video_len_sec or 0), int((row[2] if row else 0) or 0))
    avg_sec = max(int(duration_sec or 0), int((row[3] if row else 0) or 0))
    c.execute("""
        INSERT INTO top_videos (category, video_id, completions, unique_finishers, video_len_sec, avg_watch_sec, last_watched)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(category, video_id) DO UPDATE SET
            completions = MAX(top_videos.completions, excluded.completions),
            unique_finishers = MAX(top_videos.unique_finishers, excluded.unique_finishers),
            video_len_sec = MAX(top_videos.video_len_sec, excluded.video_len_sec),
            avg_watch_sec = MAX(top_videos.avg_watch_sec, excluded.avg_watch_sec),
            last_watched = excluded.last_watched
    """, (category, video_id, completions, unique_fin, vlen, avg_sec, ts))
    return {
        "category": category,
        "video_id": video_id,
        "completions": completions,
        "unique_finishers": unique_fin,
        "video_len_sec": vlen,
        "avg_watch_sec": avg_sec,
        "last_watched": ts,
    }

def db_log_watch(user_id: int, category: str, video_id: int, duration_sec: int = 7, video_len_sec: int = 0, completed: int = 0) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    dur = max(0, int(duration_sec or 0))
    vlen = max(0, int(video_len_sec or 0))
    comp = _is_completed_watch(dur, vlen, int(completed or 0))
    top_payload = None
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute(
            "INSERT INTO watch_logs (user_id, category, video_id, duration_sec, video_len_sec, completed, watched_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id or 0, category, video_id, dur, vlen, comp, ts)
        )
        if comp:
            top_payload = _upsert_top_video(c, category, video_id, dur, vlen, ts)
        conn.commit()
        conn.close()
        cf_sync_push("watch", {
            "user_id": user_id or 0,
            "category": category,
            "video_id": video_id,
            "duration_sec": dur,
            "video_len_sec": vlen,
            "completed": comp,
            "watched_at": ts,
        })
        if top_payload:
            cf_sync_push("top_video", top_payload)
    except Exception as e:
        print(f"[DB] log_watch error: {e}")
    return ts

def db_update_watch_time(user_id: int, category: str, video_id: int, watched_at: str, duration_sec: int, video_len_sec: int = 0, completed: int = 0):
    if not watched_at or duration_sec <= 0:
        return
    try:
        dur = max(0, int(duration_sec or 0))
        vlen = max(0, int(video_len_sec or 0))
        comp = _is_completed_watch(dur, vlen, int(completed or 0))
        top_payload = None
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("""
            UPDATE watch_logs
            SET duration_sec = MAX(COALESCE(duration_sec, 0), ?),
                video_len_sec = MAX(COALESCE(video_len_sec, 0), ?),
                completed = MAX(COALESCE(completed, 0), ?)
            WHERE user_id = ? AND category = ? AND video_id = ? AND watched_at = ?
        """, (dur, vlen, comp, user_id or 0, category, video_id, watched_at))
        if comp:
            top_payload = _upsert_top_video(c, category, video_id, dur, vlen, watched_at)
        conn.commit()
        conn.close()
        cf_sync_push("watch_time", {
            "user_id": user_id or 0,
            "category": category,
            "video_id": video_id,
            "watched_at": watched_at,
            "duration_sec": dur,
            "video_len_sec": vlen,
            "completed": comp,
        })
        if top_payload:
            cf_sync_push("top_video", top_payload)
    except Exception as e:
        print(f"[DB] update_watch_time error: {e}")

def db_toggle_favorite(user_id: int, category: str, video_id: int) -> bool:
    """Toggle a video in user's favorites. Returns True if now saved, False if removed."""
    uid = int(user_id or 0)
    vid = int(video_id)
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute(
            "SELECT 1 FROM favorites WHERE user_id = ? AND category = ? AND video_id = ?",
            (uid, category, vid)
        )
        exists = c.fetchone() is not None
        ts = ""
        if exists:
            c.execute(
                "DELETE FROM favorites WHERE user_id = ? AND category = ? AND video_id = ?",
                (uid, category, vid)
            )
            saved = False
            op = "remove"
        else:
            ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            c.execute(
                "INSERT OR REPLACE INTO favorites (user_id, category, video_id, saved_at) VALUES (?, ?, ?, ?)",
                (uid, category, vid, ts)
            )
            saved = True
            op = "add"
        conn.commit()
        conn.close()
        cf_sync_push("favorite", {
            "op": op,
            "user_id": uid,
            "category": category,
            "video_id": vid,
            "saved_at": ts,
        })
        return saved
    except Exception as e:
        print(f"[DB] toggle_favorite error: {e}")
        return False

def db_is_favorite(user_id: int, category: str, video_id: int) -> bool:
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute(
            "SELECT 1 FROM favorites WHERE user_id = ? AND category = ? AND video_id = ?",
            (int(user_id or 0), category, int(video_id))
        )
        ok = c.fetchone() is not None
        conn.close()
        return ok
    except Exception:
        return False

def db_get_favorite_keys(user_id: int):
    """Return list of 'category:video_id' keys saved by this user."""
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT category, video_id FROM favorites WHERE user_id = ?", (int(user_id or 0),))
        rows = [f"{cat}:{vid}" for cat, vid in c.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []

def db_get_favorites(user_id: int, limit: int = 100):
    """Return a user's saved favorite videos, newest first."""
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("""
            SELECT f.category, f.video_id, f.saved_at
            FROM favorites f
            WHERE f.user_id = ?
              AND NOT EXISTS (
                  SELECT 1 FROM deleted_videos d
                  WHERE d.category = f.category AND d.video_id = f.video_id
              )
            ORDER BY f.saved_at DESC
            LIMIT ?
        """, (int(user_id or 0), max(1, int(limit or 100))))
        rows = c.fetchall()
        conn.close()
    except Exception as e:
        print(f"[DB] get_favorites error: {e}")
        return []

    results = []
    for cat, vid, saved_at in rows:
        cfg = CATEGORIES.get(cat)
        if not cfg:
            continue
        results.append({
            "category": cat,
            "short": cfg.get("short", ""),
            "title": cfg.get("title", cat.upper()),
            "video_id": int(vid),
            "saved_at": str(saved_at or ""),
            "completions": 0,
            "fav_count": 1,
        })
    return results

def db_get_top_videos(limit: int = 100):
    """Return top videos across all categories.
    Qualifies if:
      - Watched full or >=70% (for videos >=10s), OR
      - Short video (<10s) explicitly marked completed via 2+ manual repeats, OR
      - Saved/favorited by at least 1 user.
    Ranked by combined score: unique_finishers*3 + fav_count*4 + completions."""
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("""
            SELECT
                w.category,
                w.video_id,
                SUM(CASE
                    WHEN COALESCE(w.video_len_sec, 0) > 0 AND COALESCE(w.video_len_sec, 0) < 10
                        THEN CASE WHEN COALESCE(w.completed, 0) = 1 THEN 1 ELSE 0 END
                    WHEN COALESCE(w.completed, 0) = 1
                        OR (COALESCE(w.video_len_sec, 0) >= 10 AND w.duration_sec >= w.video_len_sec * 0.7)
                        THEN 1
                    ELSE 0
                END) AS completions,
                COUNT(DISTINCT CASE
                    WHEN COALESCE(w.video_len_sec, 0) > 0 AND COALESCE(w.video_len_sec, 0) < 10
                        THEN CASE WHEN COALESCE(w.completed, 0) = 1 THEN w.user_id END
                    WHEN COALESCE(w.completed, 0) = 1
                        OR (COALESCE(w.video_len_sec, 0) >= 10 AND w.duration_sec >= w.video_len_sec * 0.7)
                        THEN w.user_id
                END) AS unique_finishers,
                COUNT(*) AS total_views,
                MAX(COALESCE(w.video_len_sec, 0)) AS video_len_sec,
                CAST(ROUND(AVG(w.duration_sec)) AS INTEGER) AS avg_watch_sec,
                MAX(w.watched_at) AS last_watched
            FROM watch_logs w
            WHERE NOT EXISTS (
                SELECT 1 FROM deleted_videos d
                WHERE d.category = w.category AND d.video_id = w.video_id
            )
            GROUP BY w.category, w.video_id
        """)
        watch_rows = c.fetchall()

        c.execute("""
            SELECT t.category, t.video_id, t.completions, t.unique_finishers, t.video_len_sec, t.avg_watch_sec, t.last_watched
            FROM top_videos t
            WHERE NOT EXISTS (
                SELECT 1 FROM deleted_videos d
                WHERE d.category = t.category AND d.video_id = t.video_id
            )
        """)
        perm_top_rows = c.fetchall()

        c.execute("""
            SELECT f.category, f.video_id, COUNT(DISTINCT f.user_id) AS fav_count, MAX(f.saved_at) AS last_saved
            FROM favorites f
            WHERE NOT EXISTS (
                SELECT 1 FROM deleted_videos d
                WHERE d.category = f.category AND d.video_id = f.video_id
            )
            GROUP BY f.category, f.video_id
        """)
        fav_rows = c.fetchall()
        conn.close()
    except Exception as e:
        print(f"[DB] get_top_videos error: {e}")
        return []

    merged = {}
    for cat, vid, completions, unique_finishers, total_views, vlen, avg_watch, last_watched in watch_rows:
        if cat not in CATEGORIES:
            continue
        merged[(cat, int(vid))] = {
            "completions": int(completions or 0),
            "unique_finishers": int(unique_finishers or 0),
            "total_views": int(total_views or 0),
            "video_len_sec": int(vlen or 0),
            "avg_watch_sec": int(avg_watch or 0),
            "fav_count": 0,
            "last_watched": str(last_watched or ""),
        }

    # Merge permanent top_videos table so older qualified videos are never lost
    for cat, vid, completions, unique_finishers, vlen, avg_watch, last_watched in perm_top_rows:
        if cat not in CATEGORIES:
            continue
        key = (cat, int(vid))
        if key not in merged:
            merged[key] = {
                "completions": int(completions or 0),
                "unique_finishers": int(unique_finishers or 0),
                "total_views": int(completions or 0),
                "video_len_sec": int(vlen or 0),
                "avg_watch_sec": int(avg_watch or 0),
                "fav_count": 0,
                "last_watched": str(last_watched or ""),
            }
        else:
            m = merged[key]
            m["completions"] = max(m["completions"], int(completions or 0))
            m["unique_finishers"] = max(m["unique_finishers"], int(unique_finishers or 0))
            m["video_len_sec"] = max(m["video_len_sec"], int(vlen or 0))
            m["avg_watch_sec"] = max(m["avg_watch_sec"], int(avg_watch or 0))
            if str(last_watched or "") > m["last_watched"]:
                m["last_watched"] = str(last_watched or "")

    for cat, vid, fav_count, last_saved in fav_rows:
        if cat not in CATEGORIES:
            continue
        key = (cat, int(vid))
        if key not in merged:
            merged[key] = {
                "completions": 0,
                "unique_finishers": 0,
                "total_views": 0,
                "video_len_sec": 0,
                "avg_watch_sec": 0,
                "fav_count": 0,
                "last_watched": str(last_saved or ""),
            }
        merged[key]["fav_count"] = int(fav_count or 0)
        if str(last_saved or "") > merged[key]["last_watched"]:
            merged[key]["last_watched"] = str(last_saved or "")

    results = []
    for (cat, vid), m in merged.items():
        if m["completions"] <= 0 and m["fav_count"] <= 0:
            continue
        cfg = CATEGORIES[cat]
        vlen = m["video_len_sec"]
        avg_watch = m["avg_watch_sec"]
        pct = min(100, int(round((avg_watch / vlen) * 100))) if vlen > 0 else (100 if m["completions"] > 0 else 0)
        score = m["unique_finishers"] * 3 + m["fav_count"] * 4 + m["completions"]
        results.append({
            "category": cat,
            "short": cfg.get("short", ""),
            "title": cfg.get("title", cat.upper()),
            "video_id": vid,
            "completions": m["completions"],
            "unique_finishers": m["unique_finishers"],
            "fav_count": m["fav_count"],
            "total_views": m["total_views"],
            "video_len_sec": vlen,
            "avg_watch_sec": avg_watch,
            "avg_pct": pct,
            "score": score,
            "last_watched": m["last_watched"],
        })

    results.sort(
        key=lambda x: (x["score"], x["fav_count"], x["unique_finishers"], x["completions"], x["avg_watch_sec"]),
        reverse=True,
    )
    return results[:max(1, int(limit or 100))]

def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds or 0))
    if seconds < 60:
        return f"{seconds}s"
    mins, secs = divmod(seconds, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins}m"
    return f"{mins}m {secs}s"

def db_get_stats_data(uid=None, days: int = 30, category_filter: str = None, tz_offset_min: int = -330):
    """Aggregate watch_logs into daily/weekly/monthly/hourly/category/user stats + screen time.
    tz_offset_min follows JS getTimezoneOffset() (e.g. -330 for IST +05:30)."""
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT user_id, COALESCE(name, '') FROM users")
        user_names = {row[0]: row[1] for row in c.fetchall()}

        c.execute("SELECT user_id, category, video_id, COALESCE(duration_sec, 0), watched_at FROM watch_logs ORDER BY id ASC")
        raw_rows = c.fetchall()
        conn.close()
    except Exception as e:
        print(f"[DB] get_stats_data error: {e}")
        return {"ok": False}

    # Shift UTC timestamps to viewer local time (default IST +05:30)
    shift = timedelta(minutes=-tz_offset_min)
    now_local = datetime.now(timezone.utc) + shift
    today_str = now_local.strftime("%Y-%m-%d")
    week_start = (now_local - timedelta(days=6)).strftime("%Y-%m-%d")
    month_start = (now_local - timedelta(days=29)).strftime("%Y-%m-%d")
    cutoff_date = (now_local - timedelta(days=days - 1)).strftime("%Y-%m-%d") if days > 0 else "1970-01-01"

    parsed_rows = []
    for r_uid, cat, vid, dur_sec, ts_str in raw_rows:
        try:
            dt_utc = datetime.strptime(str(ts_str)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except Exception:
            continue
        dt_loc = dt_utc + shift
        parsed_rows.append((r_uid or 0, cat, vid, int(dur_sec or 0), dt_loc))

    # Build global per-user summary before uid/category filters
    user_map = {}
    for r_uid, cat, vid, dur_sec, dt_loc in parsed_rows:
        d_str = dt_loc.strftime("%Y-%m-%d")
        if r_uid not in user_map:
            user_map[r_uid] = {
                "user_id": r_uid,
                "name": user_names.get(r_uid, "") or ("Web Guest" if r_uid == 0 else f"User {r_uid}"),
                "total": 0, "today": 0, "week": 0, "month": 0,
                "screen_time_sec": 0, "cats": {}, "last_watched": ""
            }
        u = user_map[r_uid]
        u["total"] += 1
        u["screen_time_sec"] += dur_sec
        if d_str == today_str:
            u["today"] += 1
        if d_str >= week_start:
            u["week"] += 1
        if d_str >= month_start:
            u["month"] += 1
        u["cats"][cat] = u["cats"].get(cat, 0) + 1
        u["last_watched"] = dt_loc.strftime("%Y-%m-%d %H:%M")

    users_list = []
    for u in user_map.values():
        top_c = max(u["cats"].items(), key=lambda x: x[1])[0] if u["cats"] else "-"
        users_list.append({
            "user_id": u["user_id"],
            "name": u["name"],
            "total": u["total"],
            "screen_time_sec": u["screen_time_sec"],
            "today": u["today"],
            "week": u["week"],
            "month": u["month"],
            "top_category": CATEGORIES.get(top_c, {}).get("title", top_c),
            "last_watched": u["last_watched"],
        })
    users_list.sort(key=lambda x: x["total"], reverse=True)

    # Apply uid & category filters
    filtered = [
        r for r in parsed_rows
        if (uid is None or r[0] == uid)
        and (not category_filter or r[1] == category_filter)
    ]

    total = len(filtered)
    today_cnt = 0
    week_cnt = 0
    month_cnt = 0
    total_sec = 0
    today_sec = 0
    week_sec = 0
    month_sec = 0
    active_users = set()
    cat_counts = {}
    hourly = [0] * 24
    daily_counts = {}
    weekly_counts = {}
    monthly_counts = {}

    for r_uid, cat, vid, dur_sec, dt_loc in filtered:
        d_str = dt_loc.strftime("%Y-%m-%d")
        total_sec += dur_sec
        if d_str == today_str:
            today_cnt += 1
            today_sec += dur_sec
        if d_str >= week_start:
            week_cnt += 1
            week_sec += dur_sec
        if d_str >= month_start:
            month_cnt += 1
            month_sec += dur_sec

        if d_str < cutoff_date:
            continue

        active_users.add(r_uid)
        cat_counts[cat] = cat_counts.get(cat, 0) + 1
        hourly[dt_loc.hour] += 1
        daily_counts[d_str] = daily_counts.get(d_str, 0) + 1
        iso_year, iso_week, _ = dt_loc.isocalendar()
        w_key = f"{iso_year}-W{iso_week:02d}"
        weekly_counts[w_key] = weekly_counts.get(w_key, 0) + 1
        m_key = dt_loc.strftime("%Y-%m")
        monthly_counts[m_key] = monthly_counts.get(m_key, 0) + 1

    # Fill continuous daily range for smooth chart
    if days > 0 and days <= 90:
        daily_series = []
        for i in range(days - 1, -1, -1):
            d_str = (now_local - timedelta(days=i)).strftime("%Y-%m-%d")
            daily_series.append({"date": d_str, "count": daily_counts.get(d_str, 0)})
    else:
        daily_series = [{"date": k, "count": v} for k, v in sorted(daily_counts.items())]

    cat_series = [
        {
            "category": k,
            "title": CATEGORIES.get(k, {}).get("title", k.upper()),
            "count": v,
        }
        for k, v in sorted(cat_counts.items(), key=lambda x: x[1], reverse=True)
    ]

    top_cat_title = cat_series[0]["title"] if cat_series else "-"
    peak_hour = max(range(24), key=lambda h: hourly[h]) if any(hourly) else None

    recent = [
        {
            "user_id": r_uid,
            "name": user_names.get(r_uid, "") or ("Web Guest" if r_uid == 0 else f"User {r_uid}"),
            "category": cat,
            "title": CATEGORIES.get(cat, {}).get("title", cat.upper()),
            "video_id": vid,
            "duration_sec": dur_sec,
            "watched_at": dt_loc.strftime("%Y-%m-%d %H:%M:%S"),
        }
        for r_uid, cat, vid, dur_sec, dt_loc in reversed(filtered[-50:])
    ]

    return {
        "ok": True,
        "summary": {
            "total": total,
            "today": today_cnt,
            "week": week_cnt,
            "month": month_cnt,
            "screen_time_sec": total_sec,
            "today_sec": today_sec,
            "week_sec": week_sec,
            "month_sec": month_sec,
            "avg_sec": round(total_sec / total) if total > 0 else 0,
            "unique_users": len(active_users),
            "top_category": top_cat_title,
            "peak_hour": peak_hour,
        },
        "daily": daily_series,
        "weekly": [{"label": k, "count": v} for k, v in sorted(weekly_counts.items())[-12:]],
        "monthly": [{"label": k, "count": v} for k, v in sorted(monthly_counts.items())[-12:]],
        "hourly": hourly,
        "categories": cat_series,
        "users": users_list if uid is None else [],
        "recent": recent,
    }

def db_get_all_users():
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT user_id FROM users")
        rows = [r[0] for r in c.fetchall()]
        conn.close()
        return rows
    except Exception as e:
        print(f"[DB] get_all_users error: {e}")
        return []

def db_is_deleted(category: str, n: int) -> bool:
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT 1 FROM deleted_videos WHERE category=? AND video_id=?", (category, n))
        row = c.fetchone()
        conn.close()
        return row is not None
    except Exception as e:
        print(f"[DB] is_deleted error: {e}")
        return False

def db_mark_deleted(category: str, n: int):
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("INSERT OR IGNORE INTO deleted_videos (category, video_id) VALUES (?, ?)", (category, n))
        is_new = c.rowcount > 0
        conn.commit()
        conn.close()
        if is_new:
            cf_sync_push("deleted", {"category": category, "video_id": n})
    except Exception as e:
        print(f"[DB] mark_deleted error: {e}")

def db_get_deleted_ids(category: str) -> list:
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT video_id FROM deleted_videos WHERE category=?", (category,))
        rows = [r[0] for r in c.fetchall()]
        conn.close()
        return rows
    except Exception as e:
        print(f"[DB] get_deleted_ids error: {e}")
        return []

def db_save_category_bounds(category: str, min_id: int, max_id: int):
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("""
            INSERT INTO category_bounds (category, min_id, max_id, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(category) DO UPDATE SET
                min_id = excluded.min_id,
                max_id = MAX(category_bounds.max_id, excluded.max_id),
                updated_at = CURRENT_TIMESTAMP
        """, (category, min_id, max_id))
        conn.commit()
        conn.close()
        cf_sync_push("bounds", {"category": category, "min_id": min_id, "max_id": max_id})
    except Exception as e:
        print(f"[DB] save_category_bounds error: {e}")

def db_save_category_max(category: str, max_id: int):
    try:
        cur_min = CATEGORIES.get(category, {}).get("min", 1)
        db_save_category_bounds(category, cur_min, max_id)
    except Exception as e:
        print(f"[DB] save_category_max error: {e}")

def db_load_category_bounds():
    """Load dynamically detected bounds from database into CATEGORIES."""
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT category, min_id, max_id FROM category_bounds")
        rows = c.fetchall()
        for cat, min_id, max_id in rows:
            if cat in CATEGORIES:
                if min_id is not None:
                    CATEGORIES[cat]["min"] = min_id
                    if "segments" in CATEGORIES[cat] and CATEGORIES[cat]["segments"]:
                        CATEGORIES[cat]["min"] = min(min_id, CATEGORIES[cat]["segments"][0][0])
                if max_id is not None:
                    CATEGORIES[cat]["max"] = max_id
                    if "segments" in CATEGORIES[cat] and CATEGORIES[cat]["segments"]:
                        CATEGORIES[cat]["segments"][-1][1] = max(CATEGORIES[cat]["segments"][-1][1], max_id)
        conn.close()
        return len(rows) > 0
    except Exception as e:
        print(f"[DB] load_category_bounds error: {e}")
        return False

def db_add_custom_category(cat_key: str, title: str, short: str, url_template: str, referer: str = ""):
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("""
            INSERT OR REPLACE INTO custom_categories (cat_key, title, short, url_template, referer)
            VALUES (?, ?, ?, ?, ?)
        """, (cat_key, title, short, url_template, referer))
        conn.commit()
        conn.close()
        cf_sync_push("custom_category", {
            "cat_key": cat_key,
            "title": title,
            "short": short,
            "url_template": url_template,
            "referer": referer,
        })
    except Exception as e:
        print(f"[DB] add_custom_category error: {e}")

def db_delete_custom_category(cat_key: str) -> bool:
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("DELETE FROM custom_categories WHERE cat_key=?", (cat_key,))
        deleted = c.rowcount > 0
        if deleted:
            c.execute("DELETE FROM category_bounds WHERE category=?", (cat_key,))
        conn.commit()
        conn.close()
        if deleted:
            cf_sync_push("delete_custom_category", {"cat_key": cat_key})
        return deleted
    except Exception as e:
        print(f"[DB] delete_custom_category error: {e}")
        return False

def _cf_headers():
    return {"X-DB-Secret": DB_SECRET} if DB_SECRET else {}

async def _cf_db_post(action: str, payload: dict):
    if not WORKER_URL:
        return
    try:
        from prober import get_fast_session
        session = get_fast_session()
        async with session.post(
            f"{WORKER_URL}/db/{action}",
            json=payload,
            headers=_cf_headers(),
        ) as resp:
            if resp.status >= 400:
                print(f"[CF-DB] POST /db/{action} status {resp.status}")
    except Exception as e:
        print(f"[CF-DB] POST /db/{action} error: {e}")

_cf_sync_queue = None
_cf_sync_worker_started = False

async def _cf_sync_worker():
    """Serialize D1 pushes in strict FIFO order so watch always lands before watch_time/top_video."""
    global _cf_sync_queue
    while True:
        action, payload = await _cf_sync_queue.get()
        try:
            await _cf_db_post(action, payload)
        finally:
            _cf_sync_queue.task_done()

def cf_sync_push(action: str, payload: dict):
    """Queue an ordered async push to Cloudflare D1 when event loop is running."""
    global _cf_sync_queue, _cf_sync_worker_started
    if not WORKER_URL:
        return
    try:
        loop = asyncio.get_running_loop()
        if _cf_sync_queue is None:
            _cf_sync_queue = asyncio.Queue()
        if not _cf_sync_worker_started:
            _cf_sync_worker_started = True
            loop.create_task(_cf_sync_worker())
        _cf_sync_queue.put_nowait((action, payload))
    except RuntimeError:
        pass

async def db_pull_from_cloudflare():
    """Restore all persisted data from Cloudflare D1 into local SQLite on startup."""
    if not WORKER_URL:
        print("[CF-DB] WORKER_URL not set; using local SQLite only.")
        return
    try:
        from prober import get_fast_session
        session = get_fast_session()
        async with session.get(
            f"{WORKER_URL}/db/sync",
            headers=_cf_headers(),
            timeout=ClientTimeout(total=10),
        ) as resp:
            if resp.status != 200:
                print(f"[CF-DB] Sync skipped (status {resp.status})")
                return
            data = await resp.json()
            if not data.get("ok"):
                return

        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()

        users = []
        for u in data.get("users", []):
            if isinstance(u, dict):
                users.append((u["user_id"], u.get("name", "") or ""))
            else:
                users.append((u, ""))
        if users:
            c.executemany("""
                INSERT INTO users (user_id, name) VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    name = CASE WHEN excluded.name != '' THEN excluded.name ELSE users.name END
            """, users)

        deleted = [(d["category"], d["video_id"]) for d in data.get("deleted_videos", [])]
        if deleted:
            c.executemany("INSERT OR IGNORE INTO deleted_videos (category, video_id) VALUES (?, ?)", deleted)

        for cc in data.get("custom_categories", []):
            c.execute("""
                INSERT OR REPLACE INTO custom_categories (cat_key, title, short, url_template, referer)
                VALUES (?, ?, ?, ?, ?)
            """, (cc["cat_key"], cc["title"], cc["short"], cc["url_template"], cc.get("referer", "")))

        for b in data.get("category_bounds", []):
            c.execute("""
                INSERT INTO category_bounds (category, min_id, max_id, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(category) DO UPDATE SET
                    min_id = excluded.min_id,
                    max_id = MAX(category_bounds.max_id, excluded.max_id),
                    updated_at = CURRENT_TIMESTAMP
            """, (b["category"], b["min_id"], b["max_id"]))

        watch_rows = [
            (
                w.get("user_id", 0),
                w["category"],
                w["video_id"],
                w.get("duration_sec", 0),
                w.get("video_len_sec", 0),
                w.get("completed", 0),
                w["watched_at"],
            )
            for w in data.get("watch_logs", [])
        ]
        if watch_rows:
            c.execute("SELECT COUNT(*) FROM watch_logs")
            if c.fetchone()[0] == 0:
                c.executemany(
                    "INSERT INTO watch_logs (user_id, category, video_id, duration_sec, video_len_sec, completed, watched_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    watch_rows
                )

        if "favorites" not in data or "top_videos" not in data:
            print("[CF-DB] WARNING: Cloudflare Worker /db/sync is missing 'favorites' or 'top_videos' — redeploy worker.js.txt to persist them permanently!")

        fav_rows = [
            (f.get("user_id", 0), f["category"], f["video_id"], f.get("saved_at", ""))
            for f in data.get("favorites", [])
        ]
        if fav_rows:
            c.executemany(
                "INSERT OR IGNORE INTO favorites (user_id, category, video_id, saved_at) VALUES (?, ?, ?, COALESCE(NULLIF(?, ''), CURRENT_TIMESTAMP))",
                fav_rows
            )

        top_rows = [
            (
                t["category"],
                t["video_id"],
                t.get("completions", 0),
                t.get("unique_finishers", 0),
                t.get("video_len_sec", 0),
                t.get("avg_watch_sec", 0),
                t.get("last_watched", ""),
            )
            for t in data.get("top_videos", [])
        ]
        if top_rows:
            c.executemany("""
                INSERT INTO top_videos (category, video_id, completions, unique_finishers, video_len_sec, avg_watch_sec, last_watched)
                VALUES (?, ?, ?, ?, ?, ?, COALESCE(NULLIF(?, ''), CURRENT_TIMESTAMP))
                ON CONFLICT(category, video_id) DO UPDATE SET
                    completions = MAX(top_videos.completions, excluded.completions),
                    unique_finishers = MAX(top_videos.unique_finishers, excluded.unique_finishers),
                    video_len_sec = MAX(top_videos.video_len_sec, excluded.video_len_sec),
                    avg_watch_sec = MAX(top_videos.avg_watch_sec, excluded.avg_watch_sec),
                    last_watched = excluded.last_watched
            """, top_rows)

        conn.commit()
        conn.close()

        db_load_custom_categories()
        db_load_category_bounds()
        print(
            f"[CF-DB] Restored {len(users)} users, {len(deleted)} deleted, "
            f"{len(data.get('custom_categories', []))} custom categories, "
            f"{len(data.get('category_bounds', []))} bounds, "
            f"{len(watch_rows)} watch logs, {len(fav_rows)} favorites, {len(top_rows)} top videos from Cloudflare D1."
        )
    except Exception as e:
        print(f"[CF-DB] Sync error: {e}")

def db_load_custom_categories():
    """Load admin-added custom categories from SQLite into CATEGORIES and SHORT_MAP."""
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT cat_key, title, short, url_template, referer FROM custom_categories")
        for cat_key, title, short, url_template, referer in c.fetchall():
            CATEGORIES[cat_key] = {
                "title": title,
                "short": short,
                "url_template": url_template,
                "referer": referer or "",
                "min": 1,
                "max": 1,
                "custom": True,
            }
            SHORT_MAP[short] = cat_key
        conn.close()
    except Exception as e:
        print(f"[DB] load_custom_categories error: {e}")

# Initialize local SQLite cache and load persisted custom categories & bounds
db_load_custom_categories()
db_load_category_bounds()
