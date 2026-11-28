import asyncio
import os
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from dotenv import load_dotenv

from database import init_db
from handlers import root_router
from subscription_checker import run_subscription_checker

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot = Bot(token=os.getenv("BOT_TOKEN"), default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()

# Ссылка на фоновую задачу
_sub_checker_task = None


def main():
    global _sub_checker_task

    dp.include_router(root_router)

    async def startup(dispatcher: Dispatcher):
        logger.info("Бот LEORA запускается...")
        await init_db()
        logger.info("База данных инициализирована.")
        await bot.delete_webhook()
        logger.info("Вебхук удалён.")
        # Запускаем фоновую проверку подписок с сохранением ссылки
        _sub_checker_task = asyncio.create_task(run_subscription_checker(bot))
        logger.info("Фоновая задача проверки подписок запущена.")

    dp.startup.register(startup)

    async def shutdown(dispatcher: Dispatcher):
        logger.info("Бот LEORA останавливается...")
        # Отменяем фоновую задачу
        if _sub_checker_task and not _sub_checker_task.done():
            _sub_checker_task.cancel()
            try:
                await _sub_checker_task
            except asyncio.CancelledError:
                pass
            logger.info("Фоновая задача проверки подписок остановлена.")
        await bot.session.close()
        logger.info("Бот остановлен.")

    dp.shutdown.register(shutdown)

    try:
        logger.info("Начинаю polling...")
        # Получаем ВСЕ необходимые типы updates
        dp.run_polling(
            bot,
            allowed_updates=[
                "message",
                "callback_query",
                "message_reaction",
                "my_chat_member",
                "chat_member",
                "pre_checkout_query",
                "shipping_query",
            ],
        )
    except KeyboardInterrupt:
        logger.info("Прервано пользователем.")
    except Exception as e:
        logger.error(f"Ошибка polling: {e}")


if __name__ == "__main__":
    main()
