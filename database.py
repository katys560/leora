from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine, AsyncSession
from sqlalchemy.orm import DeclarativeBase
import logging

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

        # star_payments: исправляем telegram_charge_id (nullable) — пересоздание таблицы
        # (SQLite не поддерживает ALTER COLUMN для изменения NOT NULL)
        result = await conn.execute(text("PRAGMA table_info(star_payments)"))
        columns = [row[1] for row in result.fetchall()]
        column_info = {row[1]: {"notnull": row[2], "dflt_value": row[4], "pk": row[5]} for row in result.fetchall()}

        if "telegram_charge_id" in columns and column_info["telegram_charge_id"]["notnull"]:
            # Таблица существует, но telegram_charge_id имеет NOT NULL — пересоздаём
            # 1. Запоминаем все существующие записи
            result = await conn.execute(text("SELECT * FROM star_payments"))
            existing_rows = result.fetchall()
            old_row_info = [dict(zip(columns, row)) for row in existing_rows]

            # 2. Удаляем старые внешние ключи и таблицу
            await conn.execute(text("DROP TABLE IF EXISTS star_payments_old"))
            await conn.execute(text("ALTER TABLE star_payments RENAME TO star_payments_old"))

            # 3. Создаём новую таблицу с nullable telegram_charge_id
            await conn.execute(text("""
                CREATE TABLE star_payments (
                    id INTEGER PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    leor_amount INTEGER NOT NULL,
                    rate_at_purchase REAL NOT NULL,
                    exact_cost REAL NOT NULL,
                    stars_to_pay INTEGER NOT NULL,
                    bonus_leor INTEGER NOT NULL,
                    total_leor_credited INTEGER NOT NULL,
                    telegram_payment_id TEXT,
                    telegram_charge_id TEXT UNIQUE,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    paid_at TIMESTAMP
                )
            """))

            # 4. Переносим все записи
            if old_row_info:
                for row in old_row_info:
                    # Пропускаем записи, где telegram_charge_id уже есть (чтобы не нарушить unique)
                    if row.get("telegram_charge_id") is None:
                        await conn.execute(text("""
                            INSERT INTO star_payments (
                                id, user_id, leor_amount, rate_at_purchase,
                                exact_cost, stars_to_pay, bonus_leor,
                                total_leor_credited, telegram_payment_id,
                                telegram_charge_id, status, created_at, paid_at
                            ) VALUES (:id, :user_id, :leor_amount, :rate_at_purchase,
                                      :exact_cost, :stars_to_pay, :bonus_leor,
                                      :total_leor_credited, :telegram_payment_id,
                                      :telegram_charge_id, :status, :created_at, :paid_at)
                        """), row)

            # 5. Удаляем старую таблицу
            await conn.execute(text("DROP TABLE IF EXISTS star_payments_old"))

            logger = logging.getLogger(__name__)
            logger.info("Миграция star_payments: telegram_charge_id сделан nullable (таблица пересоздана)")
        elif "telegram_payment_id" not in columns:
            # Старый вариант — просто добавляем колонку
            await conn.execute(text(
                "ALTER TABLE star_payments ADD COLUMN telegram_payment_id TEXT"
            ))

        await conn.commit()
