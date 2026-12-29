import asyncio
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from config import USE_WEBHOOK, WEBHOOK_BASE, WEBHOOK_SECRET
from database import db_pull_from_cloudflare
from prober import auto_refresh_bounds
from web_pages import start_web
from bot_handlers import bot, dp


async def _handle_webhook(request: web.Request):
    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if secret != WEBHOOK_SECRET:
        return web.Response(status=403, text="Forbidden")
    try:
        data = await request.json()
        update = types.Update(**data)
        Bot.set_current(bot)
        Dispatcher.set_current(dp)
        asyncio.create_task(dp.process_update(update))
    except Exception as e:
        print(f"[Webhook] process error: {e}")
    return web.Response(text="OK")


async def main():
    # Restore persisted users, custom categories, bounds, deleted videos, watch logs & favorites from Cloudflare D1
    await db_pull_from_cloudflare()

    should_webhook = (
        bool(WEBHOOK_BASE)
        and (USE_WEBHOOK == "1" or USE_WEBHOOK == "auto")
    )

    if should_webhook:
        webhook_path = f"/webhook/{WEBHOOK_SECRET}"
        webhook_url = f"{WEBHOOK_BASE}{webhook_path}"
        await start_web(webhook_handler=_handle_webhook, webhook_path=webhook_path)
        try:
            await bot.set_webhook(
                webhook_url,
                secret_token=WEBHOOK_SECRET,
                drop_pending_updates=True,
            )
            print(f"[Bot] Webhook mode active: {WEBHOOK_BASE}/webhook/***")
            asyncio.create_task(auto_refresh_bounds())
            try:
                await asyncio.Event().wait()
            finally:
                session = await bot.get_session()
                await session.close()
            return
        except Exception as e:
            print(f"[Bot] Webhook setup failed ({e}); falling back to polling...")
    else:
        await start_web()

    # Delete any lingering webhook & drop stale updates so a fresh
    # Render deployment does not clash with the previous instance.
    await bot.delete_webhook(drop_pending_updates=True)

    # Launch background auto-bounds detection task (min & max)
    asyncio.create_task(auto_refresh_bounds())

    await dp.start_polling(reset_webhook=True)

if __name__ == "__main__":
    asyncio.run(main())
