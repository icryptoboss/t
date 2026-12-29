import os
import re
import random
import hashlib
from urllib.parse import urlparse


BOT_TOKEN      = os.getenv("BOT_TOKEN")
DOMAIN         = os.getenv("DOMAIN", "https://supertg.koyeb.app").rstrip("/")
WORKER_URL     = os.getenv("WORKER_URL", "").rstrip("/")  # e.g. https://freevid.YOUR-NAME.workers.dev
ADMIN_ID       = int(os.getenv("ADMIN_ID", "0"))  # Set your Telegram user ID in env
DB_SECRET      = os.getenv("DB_SECRET", "")  # Optional secret matching Worker env.DB_SECRET
DB_FILE        = os.getenv("DB_FILE", "freevid.db")
USE_WEBHOOK    = os.getenv("USE_WEBHOOK", "auto").strip().lower()  # "auto", "1", or "0"
_KOYEB_DOM     = os.getenv("KOYEB_PUBLIC_DOMAIN", "").strip()
WEBHOOK_BASE   = (
    os.getenv("WEBHOOK_URL")
    or (f"https://{_KOYEB_DOM}" if _KOYEB_DOM else "")
    or DOMAIN
).rstrip("/")
WEBHOOK_SECRET      = hashlib.sha256((BOT_TOKEN or "freevid-default").encode("utf-8")).hexdigest()[:32]
MINI_APP_SHORT_NAME = os.getenv("MINI_APP_SHORT_NAME", "app").strip()  # @BotFather /newapp short name for direct chat Mini App links

# =========================================================
# CATEGORY CONFIG
# =========================================================

CATEGORIES = {
    "indian":   {"title": "🇮🇳 INDIAN",   "short": "in"},
    "desi":     {"title": "🔥 DESI",     "short": "d"},
    "spicy":    {"title": "🌶️ SPICY",    "short": "sp"},
    "stories":  {"title": "📖 STORIES",  "short": "st"},
    "hotshots": {"title": "🎬 HOTSHOTS", "short": "hs"},
    "bunny":    {"title": "🐰 BUNNY",    "short": "bn"},
    "reels":    {"title": "💃 REELS",    "short": "rb"},
    "desimoja": {"title": "🎭 DESIMOJA", "short": "dm"},
    "anyhd":    {"title": "🍿 ANYHD",    "short": "ah"},
    "desinx":   {
        "title": "💋 DESINX",
        "short": "dx",
        "segments": [[20001, 49000], [206001, 211000], [300001, 303700], [400001, 403300]],
    },
}

# Dynamic bounds initialized for all categories
for cat in CATEGORIES:
    CATEGORIES[cat]["min"] = 1
    CATEGORIES[cat]["max"] = 1
SHORT_MAP = {
    "in": "indian",
    "d": "desi",
    "sp": "spicy",
    "st": "stories",
    "hs": "hotshots",
    "bn": "bunny",
    "rb": "reels",
    "dm": "desimoja",
    "ah": "anyhd",
    "dx": "desinx"
}

user_category = {}
admin_broadcast_state = {}
admin_add_cat_state = {}

def parse_category_url_input(raw_url: str):
    """Convert a sample URL or template string into (url_template, sample_id, referer)."""
    raw_url = raw_url.strip()
    if not raw_url.startswith(("http://", "https://")):
        return None, None, None

    parsed = urlparse(raw_url)
    host_parts = parsed.netloc.split(".")
    root_host = ".".join(host_parts[-2:]) if len(host_parts) >= 2 else parsed.netloc
    referer = f"{parsed.scheme}://{root_host}/"

    if "{n}" in raw_url:
        return raw_url, None, referer

    m = re.search(r"/(\d+)(?:_[a-zA-Z0-9]+)?\.mp4(?:\?.*)?$", parsed.path)
    if not m:
        return None, None, None

    sample_id = int(m.group(1))
    folder_val = (sample_id // 1000) * 1000
    path = parsed.path

    pattern_with_folder = rf"/{folder_val}/{sample_id}/{sample_id}(?=[_.])"
    if re.search(pattern_with_folder, path):
        new_path = re.sub(pattern_with_folder, "/{folder}/{n}/{n}", path, count=1)
    else:
        new_path = re.sub(rf"/{sample_id}(?=/|\.|_|$)", "/{n}", path)

    template = f"{parsed.scheme}://{parsed.netloc}{new_path}"
    if parsed.query:
        template += f"?{parsed.query}"
    return template, sample_id, referer

def make_unique_cat_key(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "", title.lower())
    if not slug:
        slug = f"cat{len(CATEGORIES) + 1}"
    base = slug
    i = 2
    while slug in CATEGORIES:
        slug = f"{base}{i}"
        i += 1
    return slug

def make_unique_short(cat_key: str) -> str:
    cand = (cat_key[:2] or "c").lower()
    if cand not in SHORT_MAP:
        return cand
    for i in range(1, 100):
        c2 = f"{cand[0]}{i}"
        if c2 not in SHORT_MAP:
            return c2
    return f"c{len(SHORT_MAP) + 1}"

# =========================================================
# URL GENERATOR
# =========================================================

def _build_url(category, n):
    """Build the raw CDN URL for a category+id with NO clamping.
    Used by both get_video_url() and detect_max()."""

    folder = (n // 1000) * 1000

    # Custom admin-added category
    cfg = CATEGORIES.get(category, {})
    if "url_template" in cfg:
        return cfg["url_template"].replace("{folder}", str(folder)).replace("{n}", str(n))

    # INDIAN

    if category == "indian":
        return f"https://cdn.desimmsxxx.com/{folder}/{n}/{n}.mp4"

    # DESI

    elif category == "desi":
        return f"https://cdn.desitales2.com/{folder}/{n}/{n}.mp4"

    # SPICY

    elif category == "spicy":
        return f"https://cdn.spicymms.com/{folder}/{n}/{n}.mp4"

    # STORIES

    elif category == "stories":
        return f"https://cdn.xxxindianstories.com/{folder}/{n}/{n}.mp4"

    # HOTSHOTS

    elif category == "hotshots":
        return f"https://cdn2.indiansexstories3.com/{folder}/{n}/{n}.mp4"

    # BUNNY

    elif category == "bunny":
        return f"https://st14.mmsbunny.com/{folder}/{n}/{n}_720p.mp4"

    # REELS

    elif category == "reels":
        return f"https://cdn.reelsbaba.com/{folder}/{n}/{n}_720p.mp4"

    # DESIMOJA

    elif category == "desimoja":
        return f"https://cdn.desimoja.com/{folder}/{n}/{n}_720p.mp4"

    # ANYHD

    elif category == "anyhd":
        return f"https://server.anyhdmovie.com/files/{n}.mp4"

    # DESINX

    else:
        if n < 200000:
            srv = 1
        elif n < 300000:
            srv = 2
        elif n < 400000:
            srv = 3
        else:
            srv = 4
        return f"https://server{srv}.desinx.com/{n}.mp4"


def get_video_url(category, n):

    n = int(n)

    config = CATEGORIES[category]

    if n < config["min"]:
        n = config["min"]

    if n > config["max"]:
        n = config["max"]

    return _build_url(category, n), n


def snap_to_segment(category: str, num: int, direction: int = 1) -> int:
    """Clamp num to [min, max] and jump over dead gaps between active segments."""
    cfg = CATEGORIES[category]
    min_val, max_val = cfg["min"], cfg["max"]
    if num < min_val:
        num = min_val
    if num > max_val:
        num = max_val

    segs = cfg.get("segments")
    if not segs:
        return num

    for s_min, s_max in segs:
        if s_min <= num <= s_max:
            return num

    if direction >= 0:
        for s_min, _ in segs:
            if s_min >= num:
                return s_min
        return segs[-1][1]
    else:
        for _, s_max in reversed(segs):
            if s_max <= num:
                return s_max
        return segs[0][0]


def pick_random_video_id(category: str) -> int:
    """Pick a random video ID within active segments (or [min, max])."""
    cfg = CATEGORIES[category]
    segs = cfg.get("segments")
    if segs:
        weights = [max(1, s_max - s_min + 1) for s_min, s_max in segs]
        s_min, s_max = random.choices(segs, weights=weights, k=1)[0]
        return random.randint(s_min, s_max)
    return random.randint(cfg["min"], cfg["max"])

