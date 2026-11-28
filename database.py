from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine, AsyncSession
from sqlalchemy.orm import DeclarativeBase

from config import settings

engine = create_async_engine(settings.database_url, echo=False)
Session = async_sessionmaker(engine, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


async def get_session() -> AsyncSession:
    """Создаёт и возвращает новую сессию. Вызывающий код обязан закрыть её в finally."""
    return Session()


async def init_db():
    """Создаёт все таблицы и применяет миграции схемы."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Миграция схемы для существующей базы:
    # 1. Добавляем reserved_balance в users (если нет)
    # 2. Добавляем status в subscription_controls
    # 3. Убираем is_frozen и is_recovered из subscription_controls
    from sqlalchemy import text

    async with engine.connect() as conn:
        # users: проверяем и добавляем reserved_balance
        result = await conn.execute(text("PRAGMA table_info(users)"))
        columns = [row[1] for row in result.fetchall()]
        if "reserved_balance" not in columns:
            await conn.execute(text(
                "ALTER TABLE users ADD COLUMN reserved_balance INTEGER NOT NULL DEFAULT 0"
            ))

        # subscription_controls: проверяем и добавляем status
        result = await conn.execute(text("PRAGMA table_info(subscription_controls)"))
        columns = [row[1] for row in result.fetchall()]

        if "status" not in columns:
            # Создаём колонку с дефолтом
            await conn.execute(text(
                "ALTER TABLE subscription_controls ADD COLUMN status TEXT NOT NULL DEFAULT 'active'"
            ))
        if "is_frozen" in columns:
            # Переносим существующие данные в status
            await conn.execute(text(
                "UPDATE subscription_controls SET status = 'frozen' WHERE is_frozen = 1 AND is_recovered = 0"
            ))
            await conn.execute(text(
                "UPDATE subscription_controls SET status = 'revoked' WHERE is_frozen = 1 AND is_recovered = 1"
            ))
            await conn.execute(text(
                "UPDATE subscription_controls SET status = 'completed' WHERE is_frozen = 0 AND is_recovered = 1"
            ))
        if "is_recovered" in columns:
            await conn.execute(text(
                "ALTER TABLE subscription_controls DROP COLUMN is_recovered"
            ))
            await conn.execute(text(
                "ALTER TABLE subscription_controls DROP COLUMN is_frozen"
            ))

        # executions: добавляем evidence_deadline если нет
        result = await conn.execute(text("PRAGMA table_info(executions)"))
        columns = [row[1] for row in result.fetchall()]
        if "evidence_deadline" not in columns:
            await conn.execute(text(
                "ALTER TABLE executions ADD COLUMN evidence_deadline TIMESTAMP"
            ))

        # campaigns: добавляем target_chat_username и bot_type если нет
        result = await conn.execute(text("PRAGMA table_info(campaigns)"))
        columns = [row[1] for row in result.fetchall()]
        if "target_chat_username" not in columns:
            await conn.execute(text(
                "ALTER TABLE campaigns ADD COLUMN target_chat_username TEXT"
            ))
        if "bot_type" not in columns:
            await conn.execute(text(
                "ALTER TABLE campaigns ADD COLUMN bot_type TEXT"
            ))

        # star_payments: добавляем telegram_payment_id если нет (ТЗ §2.3 — заказ ДО счёта)
        result = await conn.execute(text("PRAGMA table_info(star_payments)"))
        columns = [row[1] for row in result.fetchall()]
        if "telegram_payment_id" not in columns:
            await conn.execute(text(
                "ALTER TABLE star_payments ADD COLUMN telegram_payment_id TEXT"
            ))

        await conn.commit()
