import asyncio
import logging

import uvicorn

from app.api import app
from app.bot import bot, dp, reminder_loop
from app.config import BOT_TOKEN, HOST, PORT
from app.db import init_db

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("workfin")


async def run_bot():
    if not bot or not BOT_TOKEN:
        log.warning("BOT_TOKEN не задан, бот не запущен")
        return
    asyncio.create_task(reminder_loop())
    while True:
        try:
            await dp.start_polling(bot)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Бот остановился, перезапускаю через 5 секунд")
        else:
            log.warning("Polling завершился, перезапускаю через 5 секунд")
        await asyncio.sleep(5)


async def main():
    init_db()
    bot_task = asyncio.create_task(run_bot())
    config = uvicorn.Config(app, host=HOST, port=PORT, log_level="info")
    server = uvicorn.Server(config)
    try:
        await server.serve()
    finally:
        bot_task.cancel()


if __name__ == "__main__":
    asyncio.run(main())
