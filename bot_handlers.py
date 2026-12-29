import asyncio
import random
from urllib.parse import quote
from aiogram import Bot, Dispatcher, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.exceptions import MessageNotModified
from config import (
    BOT_TOKEN, DOMAIN, ADMIN_ID, CATEGORIES, SHORT_MAP, MINI_APP_SHORT_NAME,
    user_category, admin_broadcast_state, admin_add_cat_state,
    parse_category_url_input, make_unique_cat_key, make_unique_short, pick_random_video_id
)
from database import (
    db_add_user, db_get_all_users, db_get_stats_data, format_duration,
    db_add_custom_category, db_delete_custom_category, db_save_category_bounds,
    db_get_top_videos, db_toggle_favorite, db_is_favorite, db_get_favorites
)
from prober import check_url_exists, get_valid_video_n, detect_range, schedule_latest_refresh

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(bot)

_bot_username_cache = None

async def _get_bot_username() -> str:
    global _bot_username_cache
    if not _bot_username_cache:
        me = await bot.get_me()
        _bot_username_cache = me.username or ""
    return _bot_username_cache

# =========================================================
# CATEGORY MENU
# =========================================================

def home_keyboard(is_admin=False):
    kb = InlineKeyboardMarkup(row_width=2)

    kb.row(
        InlineKeyboardButton(
            "🏆 Top Videos",
            callback_data="top_videos"
        )
    )
    kb.row(
        InlineKeyboardButton(
            "❤️ Favorite Videos",
            callback_data="saved_videos"
        )
    )
    kb.row(
        InlineKeyboardButton(
            "📂 All Categories",
            callback_data="show_categories"
        )
    )
    kb.row(
        InlineKeyboardButton(
            "📊 Stats",
            callback_data="my_usage"
        )
    )

    if is_admin:
        kb.row(
            InlineKeyboardButton(
                "📈 Analytics",
                web_app=types.WebAppInfo(url=f"{DOMAIN}/stats")
            )
        )
        kb.row(
            InlineKeyboardButton(
                "➕ Category",
                callback_data="admin_add_category"
            ),
            InlineKeyboardButton(
                "📢 Broadcast",
                callback_data="admin_broadcast"
            )
        )

    return kb

def category_keyboard(is_admin=False):

    kb = InlineKeyboardMarkup(row_width=2)

    cat_buttons = [
        InlineKeyboardButton(
            cat_cfg["title"],
            callback_data=f"category_{cat_key}"
        )
        for cat_key, cat_cfg in CATEGORIES.items()
    ]
    kb.add(*cat_buttons)

    kb.row(
        InlineKeyboardButton(
            "← Back",
            callback_data="back_home"
        )
    )

    return kb

# =========================================================
# PLAYER KEYBOARD
# =========================================================

def _build_progress_bar(current: int, min_val: int, max_val: int, width: int = 10) -> str:
    span = max(1, max_val - min_val)
    ratio = max(0.0, min(1.0, (current - min_val) / span))
    filled = int(round(ratio * width))
    return "▓" * filled + "░" * (width - filled)

def player_keyboard(category, n, user_id=0, is_fav=False, exact=False):

    kb = InlineKeyboardMarkup(row_width=3)
    short = CATEGORIES[category]["short"]
    exact_q = "&exact=1" if exact else ""

    # Row 1: Primary watch action + Direct inline share to any chat
    kb.row(
        InlineKeyboardButton(
            "▶ Watch",
            web_app=types.WebAppInfo(
                url=f"{DOMAIN}/?category={category}&n={n}&uid={user_id}{exact_q}"
            )
        ),
        InlineKeyboardButton(
            "🔗 Share",
            switch_inline_query=f"{short}_{n}"
        )
    )

    # Row 2: Core browsing controls
    kb.row(
        InlineKeyboardButton(
            "‹ Prev",
            callback_data=f"{category}|{n-1}"
        ),
        InlineKeyboardButton(
            "🎲 Random",
            callback_data=f"random|{category}"
        ),
        InlineKeyboardButton(
            "Next ›",
            callback_data=f"{category}|{n+1}"
        )
    )

    # Row 3: Latest, jump & exit
    kb.row(
        InlineKeyboardButton(
            "🔥 Latest",
            web_app=types.WebAppInfo(
                url=f"{DOMAIN}/?category={category}&n=max&rev=1&uid={user_id}"
            )
        ),
        InlineKeyboardButton(
            "🔢 Go",
            callback_data=f"goto|{category}"
        ),
        InlineKeyboardButton(
            "← Menu",
            callback_data="back_home"
        )
    )

    return kb

# =========================================================
# SEND PLAYER
# =========================================================

async def send_player(
    chat_id,
    category,
    n,
    edit=None,
    step=1,
    exact=False
):

    config = CATEGORIES[category]

    if not exact:
        if n < config["min"]:
            n = config["min"]

        if n > config["max"]:
            schedule_latest_refresh(category)
            n = config["max"]

        # Auto-skip deleted videos
        n = await get_valid_video_n(category, n, step=step)

    bar = _build_progress_bar(n, config["min"], config["max"])
    text = (
        f"<b>{config['title']}</b>\n\n"
        f"🎬 Video <b>#{n:,}</b> / {config['max']:,}\n"
        f"<code>{bar}</code>"
    )

    kb = player_keyboard(
        category,
        n,
        user_id=chat_id,
        is_fav=db_is_favorite(chat_id, category, n),
        exact=exact
    )

    if edit:
        try:
            await edit.edit_text(
                text,
                reply_markup=kb,
                parse_mode="HTML"
            )
        except MessageNotModified:
            pass

    else:

        await bot.send_message(
            chat_id,
            text,
            reply_markup=kb,
            parse_mode="HTML"
        )

# =========================================================
# START
# =========================================================

@dp.message_handler(commands=["start"])
async def start(msg: types.Message):

    db_add_user(msg.from_user.id, msg.from_user.full_name)

    # Handle deep links: /start <short>_<video_id> (e.g. /start in_360)
    payload = msg.get_args().strip()
    if payload and "_" in payload:
        short_code, vid_str = payload.rsplit("_", 1)
        if short_code in SHORT_MAP and vid_str.isdigit():
            cat_key = SHORT_MAP[short_code]
            if cat_key in CATEGORIES:
                await send_player(msg.chat.id, cat_key, int(vid_str), step=1, exact=True)
                return

    is_admin = (ADMIN_ID > 0 and msg.from_user.id == ADMIN_ID)

    await msg.answer(
        "🎬 <b>What would you like to watch?</b>",
        reply_markup=home_keyboard(is_admin=is_admin),
        parse_mode="HTML"
    )

# =========================================================
# ADMIN BROADCAST
# =========================================================

def format_my_usage_message(user_id: int):
    stats = db_get_stats_data(uid=user_id, days=30)
    s = stats.get("summary", {}) if stats.get("ok") else {}
    peak = s.get("peak_hour")
    peak_str = f"{peak:02d}:00" if peak is not None else "N/A"
    cats_lines = "\n".join(
        f"• {c['title']}: *{c['count']}*"
        for c in stats.get("categories", [])[:5]
    ) or "• No watches recorded yet."

    text = (
        f"📊 *Your Watch Usage*\n\n"
        f"• Today: *{s.get('today', 0)}* videos ({format_duration(s.get('today_sec', 0))})\n"
        f"• Last 7 Days: *{s.get('week', 0)}* videos ({format_duration(s.get('week_sec', 0))})\n"
        f"• Last 30 Days: *{s.get('month', 0)}* videos ({format_duration(s.get('month_sec', 0))})\n"
        f"• All Time: *{s.get('total', 0)}* videos ({format_duration(s.get('screen_time_sec', 0))})\n"
        f"• Avg Watch Time: *{format_duration(s.get('avg_sec', 0))}*\n"
        f"• Favorite Category: *{s.get('top_category', '-')}*\n"
        f"• Peak Hour: *{peak_str}*\n\n"
        f"*Top Categories (30d):*\n{cats_lines}"
    )
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton(
            "📈 Open Dashboard",
            web_app=types.WebAppInfo(url=f"{DOMAIN}/stats?uid={user_id}")
        )
    )
    return text, kb

def top_player_keyboard(idx: int, total: int, user_id: int = 0, category: str = "", video_id: int = 0, is_fav: bool = False):
    kb = InlineKeyboardMarkup(row_width=3)
    prev_idx = (idx - 1) % total
    next_idx = (idx + 1) % total

    row1 = [
        InlineKeyboardButton(
            "▶ Watch",
            web_app=types.WebAppInfo(url=f"{DOMAIN}/top?idx={idx}&uid={user_id}")
        )
    ]
    if category and video_id:
        short = CATEGORIES[category]["short"]
        row1.append(
            InlineKeyboardButton(
                "🔗 Share",
                switch_inline_query=f"{short}_{video_id}"
            )
        )
    kb.row(*row1)
    kb.row(
        InlineKeyboardButton("‹ Prev", callback_data=f"top|{prev_idx}"),
        InlineKeyboardButton("🎲 Random", callback_data="toprand"),
        InlineKeyboardButton("Next ›", callback_data=f"top|{next_idx}")
    )
    kb.row(
        InlineKeyboardButton("← Menu", callback_data="back_home")
    )
    return kb

def saved_player_keyboard(idx: int, total: int, user_id: int = 0, category: str = "", video_id: int = 0):
    kb = InlineKeyboardMarkup(row_width=3)
    prev_idx = (idx - 1) % total
    next_idx = (idx + 1) % total
    short = CATEGORIES[category]["short"] if category in CATEGORIES else ""
    kb.row(
        InlineKeyboardButton(
            "▶ Watch",
            web_app=types.WebAppInfo(url=f"{DOMAIN}/saved?idx={idx}&uid={user_id}")
        ),
        InlineKeyboardButton("💔", callback_data=f"favsaved|{idx}|{category}|{video_id}"),
        InlineKeyboardButton("🔗", switch_inline_query=f"{short}_{video_id}")
    )
    kb.row(
        InlineKeyboardButton("‹ Prev", callback_data=f"saved|{prev_idx}"),
        InlineKeyboardButton("🎲 Random", callback_data="savedrand"),
        InlineKeyboardButton("Next ›", callback_data=f"saved|{next_idx}")
    )
    kb.row(
        InlineKeyboardButton("← Menu", callback_data="back_home")
    )
    return kb

async def send_saved_player(chat_id: int, idx: int = 0, edit=None):
    videos = db_get_favorites(chat_id, limit=100)
    if not videos:
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(InlineKeyboardButton("← Categories", callback_data="back_home"))
        text = (
            "❤️ <b>Saved Videos</b>\n\n"
            "Your saved list is empty.\n"
            "Tap <b>🤍</b> on any video in Telegram or the player to save it here!"
        )
        if edit:
            try:
                await edit.edit_text(text, reply_markup=kb, parse_mode="HTML")
            except MessageNotModified:
                pass
        else:
            await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
        return

    total = len(videos)
    idx = idx % total
    v = videos[idx]
    text = (
        f"❤️ <b>Saved Videos</b>  •  <b>#{idx + 1}</b> / {total}\n\n"
        f"{v['title']}  •  Video <b>#{v['video_id']:,}</b>"
    )
    kb = saved_player_keyboard(idx, total, user_id=chat_id, category=v["category"], video_id=v["video_id"])
    if edit:
        try:
            await edit.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except MessageNotModified:
            pass
    else:
        await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")

@dp.message_handler(commands=["saved", "favs", "favorites"])
async def cmd_saved(msg: types.Message):
    db_add_user(msg.from_user.id, msg.from_user.full_name)
    await send_saved_player(msg.chat.id, idx=0)

async def send_top_player(chat_id: int, idx: int = 0, edit=None):
    videos = db_get_top_videos(limit=100)
    if not videos:
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(InlineKeyboardButton("← Categories", callback_data="back_home"))
        text = (
            "🏆 <b>Top Videos</b>\n\n"
            "No videos qualify yet.\n"
            "Videos appear here automatically once viewers finish them or watch at least <b>70%</b> of the duration."
        )
        if edit:
            try:
                await edit.edit_text(text, reply_markup=kb, parse_mode="HTML")
            except MessageNotModified:
                pass
        else:
            await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
        return

    total = len(videos)
    idx = idx % total
    v = videos[idx]
    bar = _build_progress_bar(v["avg_pct"], 0, 100)
    len_str = f" / {format_duration(v['video_len_sec'])}" if v["video_len_sec"] > 0 else ""

    text = (
        f"🏆 <b>Top Videos</b>  •  <b>#{idx + 1}</b> / {total}\n\n"
        f"{v['title']}  •  Video <b>#{v['video_id']:,}</b>"
    )
    is_fav = db_is_favorite(chat_id, v["category"], v["video_id"])
    kb = top_player_keyboard(idx, total, user_id=chat_id, category=v["category"], video_id=v["video_id"], is_fav=is_fav)
    if edit:
        try:
            await edit.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except MessageNotModified:
            pass
    else:
        await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")

@dp.message_handler(commands=["top"])
async def cmd_top(msg: types.Message):
    db_add_user(msg.from_user.id, msg.from_user.full_name)
    await send_top_player(msg.chat.id, idx=0)

@dp.message_handler(commands=["usage", "stats"])
async def cmd_usage(msg: types.Message):
    db_add_user(msg.from_user.id, msg.from_user.full_name)
    text, kb = format_my_usage_message(msg.from_user.id)
    await msg.answer(text, reply_markup=kb, parse_mode="Markdown")

@dp.message_handler(commands=["broadcast"])
async def cmd_broadcast(msg: types.Message):
    if ADMIN_ID > 0 and msg.from_user.id != ADMIN_ID:
        return

    admin_broadcast_state[msg.from_user.id] = True
    await msg.answer("📢 Send the message you want to broadcast to all users (or type /cancel):")

ADD_CATEGORY_PROMPT = (
    "➕ *Add New Category*\n\n"
    "Send in this format:\n"
    "`Title | Sample_or_Template_URL`\n\n"
    "Examples:\n"
    "• `🎥 MOVIES | https://server.anyhdmovie.com/files/1425.mp4`\n"
    "• `🔥 NEWCAT | https://cdn.example.com/{folder}/{n}/{n}_720p.mp4`\n\n"
    "Send /cancel to abort."
)

@dp.message_handler(commands=["addcategory"])
async def cmd_add_category(msg: types.Message):
    if ADMIN_ID > 0 and msg.from_user.id != ADMIN_ID:
        return

    admin_add_cat_state[msg.from_user.id] = True
    await msg.answer(ADD_CATEGORY_PROMPT, parse_mode="Markdown")

@dp.message_handler(commands=["delcategory"])
async def cmd_del_category(msg: types.Message):
    if ADMIN_ID > 0 and msg.from_user.id != ADMIN_ID:
        return

    parts = msg.text.split(maxsplit=1)
    if len(parts) < 2:
        custom_list = [f"`{k}` ({v['title']})" for k, v in CATEGORIES.items() if v.get("custom")]
        if not custom_list:
            await msg.answer("No custom categories found.")
        else:
            await msg.answer("Usage: `/delcategory key`\n\nCustom categories:\n" + "\n".join(custom_list), parse_mode="Markdown")
        return

    cat_key = parts[1].strip().lower()
    if cat_key not in CATEGORIES or not CATEGORIES[cat_key].get("custom"):
        await msg.answer("❌ Only admin-added custom categories can be deleted.")
        return

    short = CATEGORIES[cat_key]["short"]
    del CATEGORIES[cat_key]
    SHORT_MAP.pop(short, None)
    db_delete_custom_category(cat_key)
    await msg.answer(f"🗑 Deleted custom category `{cat_key}`.", parse_mode="Markdown")

@dp.message_handler(commands=["cancel"])
async def cmd_cancel(msg: types.Message):
    cancelled = False
    if msg.from_user.id in admin_broadcast_state:
        del admin_broadcast_state[msg.from_user.id]
        cancelled = True
    if msg.from_user.id in admin_add_cat_state:
        del admin_add_cat_state[msg.from_user.id]
        cancelled = True
    if cancelled:
        await msg.answer("❌ Action cancelled.")

@dp.inline_handler()
async def inline_share_handler(query: types.InlineQuery):
    raw = (query.query or "").strip()
    if not raw or "_" not in raw:
        await query.answer([], cache_time=5, is_personal=True)
        return

    short_code, vid_str = raw.rsplit("_", 1)
    if short_code not in SHORT_MAP or not vid_str.isdigit():
        await query.answer([], cache_time=5, is_personal=True)
        return

    cat_key = SHORT_MAP[short_code]
    cfg = CATEGORIES.get(cat_key)
    if not cfg:
        await query.answer([], cache_time=5, is_personal=True)
        return

    vid_n = int(vid_str)
    username = await _get_bot_username()
    if not username:
        await query.answer([], cache_time=5, is_personal=True)
        return

    if MINI_APP_SHORT_NAME:
        deep_link = f"https://t.me/{username}/{MINI_APP_SHORT_NAME}?startapp={short_code}_{vid_n}"
    else:
        deep_link = f"https://t.me/{username}?start={short_code}_{vid_n}"
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton(
            "▶ Watch",
            url=deep_link
        )
    )
    result = types.InlineQueryResultArticle(
        id=f"share_{short_code}_{vid_n}",
        title=f"{cfg['title']} • Video #{vid_n:,}",
        description="Tap to send with a Watch button",
        input_message_content=types.InputTextMessageContent(
            message_text=f"🎬 <b>{cfg['title']}</b> • Video <b>#{vid_n:,}</b>",
            parse_mode="HTML",
            disable_web_page_preview=True,
        ),
        reply_markup=kb,
    )
    await query.answer([result], cache_time=60, is_personal=False)


# =========================================================
# CALLBACKS
# =========================================================

@dp.callback_query_handler()
async def callbacks(call: types.CallbackQuery):

    db_add_user(call.from_user.id, call.from_user.full_name)

    data = call.data

    # MY USAGE
    if data == "my_usage":
        await call.answer()
        text, kb = format_my_usage_message(call.from_user.id)
        await call.message.answer(text, reply_markup=kb, parse_mode="Markdown")
        return

    # ADMIN ADD CATEGORY
    if data == "admin_add_category":
        if ADMIN_ID > 0 and call.from_user.id != ADMIN_ID:
            await call.answer("Unauthorized", show_alert=True)
            return
        admin_add_cat_state[call.from_user.id] = True
        await call.message.answer(ADD_CATEGORY_PROMPT, parse_mode="Markdown")
        await call.answer()
        return

    # ADMIN BROADCAST
    if data == "admin_broadcast":
        if ADMIN_ID > 0 and call.from_user.id != ADMIN_ID:
            await call.answer("Unauthorized", show_alert=True)
            return
        admin_broadcast_state[call.from_user.id] = True
        await call.message.answer("📢 Send the message you want to broadcast to all users (or /cancel):")
        await call.answer()
        return

    # TOP VIDEOS (Cross-category 70%+ watched)
    if data == "top_videos":
        await call.answer("🏆 Loading Top Videos...")
        await send_top_player(call.message.chat.id, idx=0, edit=call.message)
        return

    if data == "toprand":
        videos = db_get_top_videos(limit=100)
        if not videos:
            await call.answer("No top videos yet", show_alert=False)
            await send_top_player(call.message.chat.id, idx=0, edit=call.message)
            return
        idx = random.randint(0, len(videos) - 1)
        await call.answer(f"🎲 Rank #{idx + 1}")
        await send_top_player(call.message.chat.id, idx=idx, edit=call.message)
        return

    if data.startswith("top|"):
        idx = int(data.split("|")[1])
        await call.answer(f"Loading Top #{idx + 1}...")
        await send_top_player(call.message.chat.id, idx=idx, edit=call.message)
        return

    # FAVORITES / SAVED LIST
    if data == "saved_videos":
        await call.answer("❤️ Opening Saved Videos...")
        await send_saved_player(call.message.chat.id, idx=0, edit=call.message)
        return

    if data == "savedrand":
        videos = db_get_favorites(call.message.chat.id, limit=100)
        if not videos:
            await call.answer("No saved videos yet")
            await send_saved_player(call.message.chat.id, idx=0, edit=call.message)
            return
        idx = random.randint(0, len(videos) - 1)
        await call.answer(f"🎲 Saved #{idx + 1}")
        await send_saved_player(call.message.chat.id, idx=idx, edit=call.message)
        return

    if data.startswith("saved|"):
        idx = int(data.split("|")[1])
        await call.answer(f"Loading Saved #{idx + 1}...")
        await send_saved_player(call.message.chat.id, idx=idx, edit=call.message)
        return

    if data.startswith("fav|"):
        parts = data.split("|")
        if len(parts) == 3 and parts[1] in CATEGORIES and parts[2].isdigit():
            category, vid_n = parts[1], int(parts[2])
            saved = db_toggle_favorite(call.from_user.id, category, vid_n)
            await call.answer("❤️ Added to Saved!" if saved else "Removed from Saved")
            try:
                await call.message.edit_reply_markup(
                    reply_markup=player_keyboard(category, vid_n, user_id=call.message.chat.id, is_fav=saved)
                )
            except MessageNotModified:
                pass
            return

    if data.startswith("favtop|"):
        parts = data.split("|")
        if len(parts) == 4 and parts[1].isdigit() and parts[2] in CATEGORIES and parts[3].isdigit():
            idx, category, vid_n = int(parts[1]), parts[2], int(parts[3])
            saved = db_toggle_favorite(call.from_user.id, category, vid_n)
            await call.answer("❤️ Added to Saved!" if saved else "Removed from Saved")
            await send_top_player(call.message.chat.id, idx=idx, edit=call.message)
            return

    if data.startswith("favsaved|"):
        parts = data.split("|")
        if len(parts) == 4 and parts[1].isdigit() and parts[2] in CATEGORIES and parts[3].isdigit():
            idx, category, vid_n = int(parts[1]), parts[2], int(parts[3])
            db_toggle_favorite(call.from_user.id, category, vid_n)
            await call.answer("Removed from Saved")
            await send_saved_player(call.message.chat.id, idx=idx, edit=call.message)
            return

    # SHARE DEEP LINK
    if data.startswith("share|"):
        parts = data.split("|")
        if len(parts) == 3 and parts[1] in CATEGORIES and parts[2].isdigit():
            category = parts[1]
            vid_n = int(parts[2])
            cfg = CATEGORIES[category]
            username = await _get_bot_username()
            if not username:
                await call.answer("Could not get bot username", show_alert=True)
                return
            deep_link = f"https://t.me/{username}?start={cfg['short']}_{vid_n}"
            share_text = f"Check out {cfg['title']} • Video #{vid_n:,}"
            share_url = f"https://t.me/share/url?url={quote(deep_link, safe='')}&text={quote(share_text, safe='')}"
            kb = InlineKeyboardMarkup(row_width=1)
            kb.add(InlineKeyboardButton("📤 Send to Friend / Chat", url=share_url))
            await call.answer("Share link ready!")
            await call.message.answer(
                f"🔗 <b>Share Link</b>\n\n"
                f"{cfg['title']} • Video <b>#{vid_n:,}</b>\n"
                f"<code>{deep_link}</code>",
                reply_markup=kb,
                parse_mode="HTML",
                disable_web_page_preview=True
            )
            return

    # ALL CATEGORIES MENU
    if data == "show_categories":
        await call.answer("All Categories")
        try:
            await call.message.edit_text(
                "📂 <b>All Categories</b>",
                reply_markup=category_keyboard(),
                parse_mode="HTML"
            )
        except MessageNotModified:
            pass
        return

    # BACK TO HOME MENU
    if data == "back_home":
        is_admin = (ADMIN_ID > 0 and call.from_user.id == ADMIN_ID)
        await call.answer("Home")
        try:
            await call.message.edit_text(
                "🎬 <b>What would you like to watch?</b>",
                reply_markup=home_keyboard(is_admin=is_admin),
                parse_mode="HTML"
            )
        except MessageNotModified:
            pass
        return

    # CATEGORY

    if data.startswith("category_"):

        category = data.replace(
            "category_",
            ""
        )

        start_video = CATEGORIES[category]["min"]
        await call.answer(f"Opening {CATEGORIES[category]['title']}...")

        await send_player(
            call.message.chat.id,
            category,
            start_video,
            edit=call.message,
            step=1
        )

    # RANDOM

    elif data.startswith("random|"):

        category = data.split("|")[1]

        n = pick_random_video_id(category)
        await call.answer("🎲 Picking random video...")

        await send_player(
            call.message.chat.id,
            category,
            n,
            edit=call.message,
            step=1
        )

    # GOTO

    elif data.startswith("goto|"):

        category = data.split("|")[1]

        user_category[call.from_user.id] = category
        cfg = CATEGORIES[category]
        await call.answer("Send a video number")

        await call.message.answer(
            f"🔢 Send video number for <b>{cfg['title']}</b>\nRange: <code>{cfg['min']:,} – {cfg['max']:,}</code>",
            parse_mode="HTML"
        )

    # NAVIGATION

    elif "|" in data:

        category, num = data.split("|")

        curr_n = int(num)
        cfg = CATEGORIES[category]

        if curr_n < cfg["min"]:
            await call.answer("Already at first video")
        elif curr_n > cfg["max"]:
            await call.answer("Checking for latest video...")
        else:
            await call.answer(f"Loading #{curr_n:,}...")

        # Detect step direction for smart skipping
        step = 1 if curr_n >= cfg["min"] else -1

        await send_player(
            call.message.chat.id,
            category,
            curr_n,
            edit=call.message,
            step=step
        )

# =========================================================
# MESSAGE HANDLER (Admin Broadcast & GoTo Input)
# =========================================================

@dp.message_handler(content_types=types.ContentTypes.ANY)
async def handle_messages(msg: types.Message):

    db_add_user(msg.from_user.id, msg.from_user.full_name)

    user_id = msg.from_user.id

    # Admin add category input
    if user_id in admin_add_cat_state:
        if not msg.text or "|" not in msg.text:
            await msg.answer("❌ Invalid format. Use:\n`Title | URL`\n\nOr send /cancel.", parse_mode="Markdown")
            return

        del admin_add_cat_state[user_id]
        title_raw, url_raw = msg.text.split("|", 1)
        title = title_raw.strip()
        template, sample_id, referer = parse_category_url_input(url_raw)

        if not title or not template:
            await msg.answer("❌ Could not parse URL. Make sure it starts with `http://` or `https://` and ends with `.mp4` or contains `{n}`.")
            return

        cat_key = make_unique_cat_key(title)
        short = make_unique_short(cat_key)

        status_msg = await msg.answer(f"⏳ Testing & adding `{title}`...", parse_mode="Markdown")

        # Quick verify if sample_id was provided
        if sample_id is not None:
            test_url = template.replace("{folder}", str((sample_id // 1000) * 1000)).replace("{n}", str(sample_id))
            ok = await check_url_exists(test_url, fast=True)
            if not ok:
                await status_msg.edit_text(f"⚠️ Sample URL returned non-200 (`{test_url}`), adding anyway and scanning range in background...")

        init_min = sample_id if sample_id else 1
        init_max = sample_id if sample_id else 1

        CATEGORIES[cat_key] = {
            "title": title,
            "short": short,
            "url_template": template,
            "referer": referer,
            "min": init_min,
            "max": init_max,
            "custom": True,
        }
        SHORT_MAP[short] = cat_key

        db_add_custom_category(cat_key, title, short, template, referer)
        db_save_category_bounds(cat_key, init_min, init_max)

        # Auto-detect full min/max range in background
        asyncio.create_task(detect_range(cat_key))

        await status_msg.edit_text(
            f"✅ Category Added!\n\n"
            f"• Title: {title}\n"
            f"• Key: `{cat_key}` (`{short}`)\n"
            f"• Template: `{template}`\n\n"
            f"Auto-detecting min & max range in background. Send /start to see it in the menu!",
            parse_mode="Markdown"
        )
        return

    # Admin broadcast input
    if user_id in admin_broadcast_state:
        del admin_broadcast_state[user_id]

        users = db_get_all_users()
        sent = 0
        failed = 0

        status_msg = await msg.answer(f"⏳ Broadcasting to {len(users)} users...")

        for uid in users:
            try:
                await msg.copy_to(uid)
                sent += 1
                await asyncio.sleep(0.04)  # ~25 messages/sec rate-limit protection
            except Exception:
                failed += 1

        await status_msg.edit_text(f"✅ Broadcast finished!\n\nSent: {sent}\nFailed/Blocked: {failed}")
        return

    # GOTO Number input
    if msg.text and msg.text.isdigit():
        if user_id not in user_category:
            return

        category = user_category[user_id]

        n = int(msg.text)

        config = CATEGORIES[category]

        if n < config["min"] or n > config["max"]:

            await msg.answer(
                f"Allowed range:\n"
                f"{config['min']} - {config['max']}"
            )

            return

        await send_player(
            msg.chat.id,
            category,
            n,
            step=1
        )
