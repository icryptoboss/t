import asyncio
from aiohttp import ClientSession, ClientTimeout, TCPConnector
from config import CATEGORIES, _build_url, snap_to_segment
from database import db_is_deleted, db_mark_deleted, db_save_category_bounds

# =========================================================
# AUTO MAX DETECTION & SKIP LOGIC
# =========================================================

_probe_session = None
_fast_session = None
_active_probes = set()

def get_probe_session() -> ClientSession:
    """Shared aiohttp ClientSession for background range detection."""
    global _probe_session
    if _probe_session is None or _probe_session.closed:
        connector = TCPConnector(limit=20, ttl_dns_cache=300)
        timeout = ClientTimeout(total=3.5, connect=2.0)
        _probe_session = ClientSession(connector=connector, timeout=timeout)
    return _probe_session


def get_fast_session() -> ClientSession:
    """Dedicated fast aiohttp ClientSession for interactive Telegram/Web requests."""
    global _fast_session
    if _fast_session is None or _fast_session.closed:
        connector = TCPConnector(limit=20, ttl_dns_cache=300)
        timeout = ClientTimeout(total=2.5, connect=1.5)
        _fast_session = ClientSession(connector=connector, timeout=timeout)
    return _fast_session


async def check_url_exists(url, fast=False):
    """HEAD-probe a URL; returns True if it exists (HTTP 200/206)."""

    try:
        session = get_fast_session() if fast else get_probe_session()

        async with session.head(url) as resp:

            if resp.status == 200:
                return True

            # Some CDNs reject HEAD — fall back to GET with Range
            if resp.status in (403, 405):

                async with session.get(
                    url,
                    headers={"Range": "bytes=0-0"}
                ) as resp2:
                    ok = resp2.status in (200, 206)
                    if resp2.status == 200:
                        # CDN ignored Range — close immediately so aiohttp
                        # does not drain the full video body to reuse the socket.
                        resp2.close()
                    return ok

            return False

    except Exception:
        return False


async def probe_ahead_first(category, n, lookahead=250):
    """Check if URL at `n` exists. If it fails, checks up to `lookahead` (default 250)
    subsequent URLs in parallel batches of 15 without polluting deleted_videos.
    Returns (exists: bool, working_n: int)."""
    if await check_url_exists(_build_url(category, n)):
        return True, n

    batch = 15
    for offset_start in range(1, lookahead + 1, batch):
        offset_end = min(offset_start + batch, lookahead + 1)
        candidates = [n + i for i in range(offset_start, offset_end)]
        tasks = [check_url_exists(_build_url(category, c)) for c in candidates]
        results = await asyncio.gather(*tasks)
        for cand, exists in zip(candidates, results):
            if exists:
                return True, cand
        await asyncio.sleep(0.02)

    return False, n



async def get_valid_video_n(category, n, step=1, max_tries=100):
    """Auto-skip deleted files in the given direction (step: +1, -1, +10, -10).
    Jumps across multi-server segment gaps and probes unknown IDs in batches of 5."""
    config = CATEGORIES[category]
    min_val = config["min"]
    max_val = config["max"]

    direction = 1 if step >= 0 else -1
    curr = snap_to_segment(category, n, direction)
    tries = 0

    while min_val <= curr <= max_val and tries < max_tries:
        batch = []
        while min_val <= curr <= max_val and tries < max_tries and len(batch) < 5:
            snapped = snap_to_segment(category, curr, direction)
            if snapped != curr:
                curr = snapped
            if not db_is_deleted(category, curr):
                batch.append(curr)
            curr += direction
            tries += 1

        if not batch:
            break

        results = await asyncio.gather(
            *(check_url_exists(_build_url(category, c), fast=True) for c in batch)
        )
        for cand, exists in zip(batch, results):
            if exists:
                return cand
            db_mark_deleted(category, cand)

    return snap_to_segment(category, n, direction)


async def detect_max(category):
    """Find the true highest valid video ID for a category using 250-ID lookahead
    expansion + binary search + 300-ID forward scan. Updates RAM and DB."""

    config = CATEGORIES[category]

    lo = config["min"]
    hi = max(config["max"], lo)

    print(f"[AutoMax] {category}: probing from hi={hi}...")

    highest_valid = lo

    # --- Phase 1: expand hi until 250 consecutive URLs fail ---
    exists, working_n = await probe_ahead_first(category, hi, lookahead=250)
    if exists:
        highest_valid = max(highest_valid, working_n)
        hi = max(hi, working_n)

    while exists:
        hi = int(hi * 1.5) + 300

        if hi > 2_000_000:
            print(f"[AutoMax] {category}: hit safety cap at 2M")
            break

        exists, working_n = await probe_ahead_first(category, hi, lookahead=250)
        if exists:
            highest_valid = max(highest_valid, working_n)
            hi = max(hi, working_n)

    # --- Phase 2: binary search for upper boundary ---
    lo = max(lo, highest_valid)
    while lo < hi - 1:
        mid = (lo + hi) // 2
        exists, working_n = await probe_ahead_first(category, mid, lookahead=250)

        if exists:
            lo = working_n
            highest_valid = max(highest_valid, working_n)
        else:
            hi = mid

    # --- Phase 3: forward polish up to 300 IDs past highest_valid ---
    CATEGORIES[category]["max"] = max(highest_valid, lo)
    new_max = await find_latest_max(category, lookahead=300)
    old_max = config["max"]

    CATEGORIES[category]["max"] = new_max
    db_save_category_bounds(category, config.get("min", 1), new_max)

    print(f"[AutoMax] {category}: max {old_max} → {new_max}")
    return new_max


async def detect_min(category: str) -> int:
    """Auto-detect the lowest valid video ID (min) for a category dynamically without hardcoding."""
    # 1. Quick check starting from 1 with 250-ID lookahead
    exists, first_n = await probe_ahead_first(category, 1, lookahead=250)
    if exists:
        if first_n <= 1:
            return 1
        lo, hi = 1, first_n
    else:
        # 2. Check checkpoints with 250-ID lookahead to find lower bracket
        checkpoints = [250, 500, 1000, 2000, 5000, 10000, 20000, 45000, 60000]
        lo = 1
        hi = None
        for cp in checkpoints:
            ok, cand = await probe_ahead_first(category, cp, lookahead=250)
            if ok:
                hi = cand
                break
            lo = cp + 250

        if hi is None:
            return CATEGORIES.get(category, {}).get("min", 1)

    # 3. Binary search between lo and hi for exact lowest valid ID
    while lo < hi - 1:
        mid = (lo + hi) // 2
        ok, cand = await probe_ahead_first(category, mid, lookahead=min(50, hi - mid))
        if ok:
            hi = cand
        else:
            lo = mid

    return hi


async def detect_range(category: str):
    """Auto-detect both min and max for a category dynamically without any hardcoded numbers."""
    min_id = await detect_min(category)
    CATEGORIES[category]["min"] = min_id

    if CATEGORIES[category].get("max", 0) <= min_id:
        CATEGORIES[category]["max"] = min_id + 50

    max_id = await detect_max(category)
    CATEGORIES[category]["max"] = max_id

    db_save_category_bounds(category, min_id, max_id)
    print(f"[AutoDetect] {category}: dynamic range detected → min={min_id}, max={max_id}")


async def find_latest_max(category: str, lookahead: int = 300) -> int:
    """Background forward probe from current max.
    Scans in parallel batches of 15 and tolerates gaps up to `lookahead` (default 300)
    consecutive 404s before stopping."""
    if category not in CATEGORIES or category in _active_probes:
        return CATEGORIES.get(category, {}).get("max", 1)

    _active_probes.add(category)
    try:
        config = CATEGORIES[category]
        orig_max = config["max"]
        cur_max = orig_max
        cursor = orig_max + 1
        batch_size = 15

        while (cursor - cur_max) <= lookahead:
            candidates = [cursor + i for i in range(batch_size)]
            results = await asyncio.gather(
                *(check_url_exists(_build_url(category, c)) for c in candidates)
            )

            highest_found = None
            for cand, exists in zip(candidates, results):
                if exists:
                    highest_found = cand

            if highest_found is not None:
                cur_max = highest_found

            cursor += batch_size
            await asyncio.sleep(0.02)

        if cur_max > orig_max:
            print(f"[LiveMax] {category}: dynamically updated max {orig_max} → {cur_max}")
            CATEGORIES[category]["max"] = cur_max
            db_save_category_bounds(category, config.get("min", 1), cur_max)

        return cur_max
    finally:
        _active_probes.discard(category)


def schedule_latest_refresh(category: str):
    """Trigger a non-blocking background forward scan if one isn't already running."""
    if category in CATEGORIES and category not in _active_probes:
        asyncio.create_task(find_latest_max(category, lookahead=300))


async def _refresh_category_bounds(cat: str, sem: asyncio.Semaphore):
    """Detect or refresh bounds for a single category under concurrency limit."""
    async with sem:
        try:
            if CATEGORIES[cat]["max"] > CATEGORIES[cat]["min"] and CATEGORIES[cat]["max"] > 1:
                await find_latest_max(cat, lookahead=300)
            else:
                await detect_range(cat)
        except Exception as e:
            print(f"[AutoDetect] Error detecting {cat}: {e}")


async def auto_refresh_bounds():
    """Background task: auto-detect and maintain dynamic min and max without starving the event loop."""
    await asyncio.sleep(4)

    all_cats = list(CATEGORIES.keys())
    sem = asyncio.Semaphore(2)
    print(f"[AutoDetect] Starting throttled parallel range detection for {len(all_cats)} categories...")

    await asyncio.gather(*(_refresh_category_bounds(cat, sem) for cat in all_cats))

    while True:
        await asyncio.sleep(6 * 60 * 60)
        await asyncio.gather(
            *(_refresh_category_bounds(cat, sem) for cat in all_cats),
            return_exceptions=True
        )
