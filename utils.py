from __future__ import annotations

import math
import hashlib
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import select, update, text, and_, func, case
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import (
    User, BalanceOperation, OperationType, Campaign, CampaignStatus,
)

logger = None  # Импортируется лениво


def _get_logger():
    """Ленивый импорт логгера (избегает циклического импорта)."""
    global logger
    if logger is None:
        import logging
        logger = logging.getLogger(__name__)
    return logger


# Кэш курса для обеспечения стабильности на 72-часовой цикл
_rate_cache = {"value": None, "cycle_key": None}


def _get_rate_cycle_key() -> str:
    """Уникальный ключ для текущего 72-часового цикла.

    Использует epoch-based счётчик для стабильных 72-часовых циклов
    одинаковых для всех пользователей.
    """
    epoch = datetime(2000, 1, 1, tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    seconds_since_epoch = (now - epoch).total_seconds()
    cycle_seconds = settings.rate_update_interval_hours * 3600  # 72 * 3600
    cycle_num = int(seconds_since_epoch) // cycle_seconds
    return str(cycle_num)


def get_current_rate() -> float:
    """Возвращает текущий курс Stars/1000 Leor.

    Курс стабилен в пределах 72-часового цикла.
    Специальный курс (1.30) действует 1 раз в 30 дней, 40 минут,
    в час special_rate_start_hour по часому поясу special_rate_timezone.
    """
    # --- Специальный курс ---
    tz = None
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(settings.special_rate_timezone)
    except (ImportError, LookupError):
        tz = timezone.utc

    now_tz = datetime.now(tz)
    now_utc = datetime.now(timezone.utc)
    day_of_year = now_tz.timetuple().tm_yday
    cycle_day = day_of_year % settings.special_rate_frequency_days
    hour = now_tz.hour

    if cycle_day == 0 and hour == settings.special_rate_start_hour:
        if now_tz.minute < settings.special_rate_duration_minutes:
            return settings.special_rate

    # --- Проверка кэша ---
    current_cycle_key = _get_rate_cycle_key()
    if _rate_cache["value"] is not None and _rate_cache["cycle_key"] == current_cycle_key:
        return _rate_cache["value"]

    # --- Вычисляем курс ---
    seed_str = f"{settings.min_rate}:{settings.max_rate}:{current_cycle_key}"
    seed_hash = int(hashlib.md5(seed_str.encode()).hexdigest(), 16)
    rate = settings.min_rate + (seed_hash % 10000) / 10000.0 * (settings.max_rate - settings.min_rate)
    rate = round(rate, 4)

    _rate_cache["value"] = rate
    _rate_cache["cycle_key"] = current_cycle_key
    return rate


def calculate_purchase_cost(leor_amount: int, rate: float) -> dict:
    """Рассчитывает стоимость покупки Leor за Stars.

    exact_cost = leor_amount / 1000 * rate
    stars_to_pay = ceil(exact_cost)
    bonus = (stars_to_pay - exact_cost) / rate * 1000

    Возвращает dict с полями:
    - exact_cost: float
    - stars_to_pay: int
    - bonus_leor: int
    - total_leor_credited: int
    """
    exact_cost = leor_amount / 1000 * rate
    stars_to_pay = math.ceil(exact_cost)
    difference = stars_to_pay - exact_cost
    bonus_leor = difference / rate * 1000

    if settings.bonus_rounding == "floor":
        bonus_leor = math.floor(bonus_leor)
    elif settings.bonus_rounding == "ceil":
        bonus_leor = math.ceil(bonus_leor)
    else:
        bonus_leor = round(bonus_leor)

    return {
        "exact_cost": exact_cost,
        "stars_to_pay": stars_to_pay,
        "bonus_leor": bonus_leor,
        "total_leor_credited": leor_amount + bonus_leor,
    }


# ==================== ФИНАНСОВАЯ СИСТЕМА ====================


# Поля баланса для обновления
_BALANCE_FIELD_MAP = {
    "balance": User.balance,
    "frozen_balance": User.frozen_balance,
    "reserved_balance": User.reserved_balance,
}

# Перемещение между балансами (откуда, куда)
_BALANCE_TRANSFERS = {
    # Резервирование: balance -> reserved
    OperationType.RESERVE: ("balance", "reserved_balance"),
    # Возврат резерва: reserved -> balance
    OperationType.UNRESERVE: ("reserved_balance", "balance"),
    # Заморозка: balance -> frozen
    OperationType.FREEZE: ("balance", "frozen_balance"),
    # Разморозка: frozen -> balance
    OperationType.UNFREEZE: ("frozen_balance", "balance"),
    # Обычное начисление/списание
    OperationType.EARNINGS: (None, "balance"),
    OperationType.PURCHASE: (None, "balance"),
    OperationType.REFUND: ("balance", None),
    # Окончательный отзыв: balance -= amount (может стать отрицательным)
    OperationType.REVOKE: ("balance", None),
    # Бонус
    OperationType.BONUS: (None, "balance"),
    # Возврат бюджета кампании
    OperationType.CAMPAIGN_REFUND: (None, "balance"),
}


def make_campaign_budget_key(campaign_id: int, operation: str, user_id: int | None = None) -> str:
    """Генерирует уникальный ключ для бюджета кампании.

    Args:
        campaign_id: ID кампании.
        operation: Операция (например, "budget_used" или "budget_refunded").
        user_id: ID пользователя (по умолчанию None).

    Returns:
        Уникальная строка-ключ в формате "camp_{operation}:{campaign_id}[:{user_id}]".
    """
    if user_id:
        return f"camp_{operation}:{campaign_id}:{user_id}"
    return f"camp_{operation}:{campaign_id}"


async def update_campaign_budget(
    session: AsyncSession,
    campaign_id: int,
    field: Literal["budget_used", "budget_refunded"],
    amount: int,
    source_key: str,
    user_id: int | None = None,
) -> None:
    """Обновляет поле бюджета кампании атомарно.

    Args:
        session: AsyncSession SQLAlchemy.
        campaign_id: ID кампании.
        field: Поле бюджета для обновления ("budget_used" или "budget_refunded").
        amount: Сумма обновления.
        source_key: Уникальный ключ источника (защита от дублирования).
        user_id: ID пользователя (по умолчанию None).
    """
    # Проверка дубликата source_key
    existing = await session.execute(
        select(BalanceOperation).where(BalanceOperation.source_key == source_key)
    )
    if existing.scalar_one_or_none():
        _get_logger().warning(f"Duplicate source_key skipped: {source_key}")
        return

    # Атомарное обновление
    field_expr = None
    if field == "budget_used":
        field_expr = Campaign.budget_used + amount
    elif field == "budget_refunded":
        field_expr = Campaign.budget_refunded + amount

    if field_expr is not None:
        await session.execute(
            update(Campaign)
            .where(Campaign.id == campaign_id)
            .values(**{field: field_expr})
        )

        # Запись финансовой операции
        operation = BalanceOperation(
            user_id=0,  # Не привязано к пользователю
            amount=amount,
            operation_type=OperationType.CAMPAIGN_BUDGET_USE if field == "budget_used" else OperationType.CAMPAIGN_BUDGET_REFUND,
            source_key=source_key,
            campaign_id=campaign_id,
        )
        session.add(operation)


async def update_balance(
    session: AsyncSession,
    user_id: int,
    amount: int,
    op_type: OperationType,
    source_key: str | None = None,
    campaign_id: int | None = None,
    execution_id: int | None = None,
    payment_id: int | None = None,
    balance_field: str = "balance",  # legacy параметр для совместимости
) -> None:
    """Централизованный механизм финансовых операций.

    Обеспечивает:
    1. Изменение соответствующего баланса.
    2. Запись операции в balance_operations.
    3. Привязку к кампании/выполнению/платёжу.
    4. Проверку уникальности source_key.
    5. Атомарное сохранение.

    Args:
        session: AsyncSession SQLAlchemy.
        user_id: ID пользователя.
        amount: Сумма (положительная — начисление, отрицательная — списание).
        op_type: Тип операции.
        source_key: Уникальный ключ источника (защита от дублирования).
        campaign_id: ID кампании (если применимо).
        execution_id: ID выполнения (если применимо).
        payment_id: ID платёжа (если применимо).
        balance_field: legacy параметр (игнорируется, используется op_type).
    """
    # Проверка уникальности source_key
    if source_key:
        existing = await session.execute(
            select(BalanceOperation).where(BalanceOperation.source_key == source_key)
        )
        if existing.scalar_one_or_none():
            _get_logger().warning(f"Duplicate source_key skipped: {source_key}")
            return

    # Получаем пользователя (создаём если нет)
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(id=user_id, balance=0, frozen_balance=0, reserved_balance=0)
        session.add(user)
        await session.flush()

    # === Вспомогательная функция: clamp до 0 для SQLite-совместимости ===
    # func.greatest() не поддерживается стандартным SQLite (только PostgreSQL).
    # Используем case() — работает во всех диалектах SQLAlchemy.
    def _safe_subtract(field, amount):
        """field - amount, но не меньше 0."""
        return case(
            (field - amount >= 0, field - amount),
            else_=0,
        )

    # === REVOKE: balance -= abs(amount), но не ниже 0 ===
    if op_type == OperationType.REVOKE:
        abs_amount = abs(amount)
        await session.execute(
            update(User)
            .where(User.id == user_id)
            .values(**{
                _BALANCE_FIELD_MAP["balance"]: _safe_subtract(
                    _BALANCE_FIELD_MAP["balance"], abs_amount
                )
            })
        )
    else:
        # Перемещение между балансами
        transfer = _BALANCE_TRANSFERS.get(op_type)
        if transfer:
            from_field, to_field = transfer

            if from_field and to_field:
                # Перемещение между балансами: from -= amount, to += abs(amount)
                # amount положительный для FREEZE/RESERVE
                abs_amount = abs(amount)

                if op_type == OperationType.FREEZE:
                    # FREEZE: списать abs_amount с balance и зачислить на frozen_balance.
                    # При недостатке balance — ничего не менять, вернуть ошибку.
                    result = await session.execute(
                        update(User)
                        .where(
                            and_(
                                User.id == user_id,
                                User.balance >= abs_amount,
                            )
                        )
                        .values(
                            balance=User.balance - abs_amount,
                            frozen_balance=User.frozen_balance + abs_amount,
                        )
                    )
                    if result.rowcount == 0:
                        raise ValueError(
                            f"Недостаточно средств для FREEZE: "
                            f"требуется {abs_amount}, доступно на balance."
                        )

                elif op_type == OperationType.RESERVE:
                    # RESERVE: аналогично FREEZE — balance -> reserved_balance
                    result = await session.execute(
                        update(User)
                        .where(
                            and_(
                                User.id == user_id,
                                User.balance >= abs_amount,
                            )
                        )
                        .values(
                            balance=User.balance - abs_amount,
                            reserved_balance=User.reserved_balance + abs_amount,
                        )
                    )
                    if result.rowcount == 0:
                        raise ValueError(
                            f"Недостаточно средств для RESERVE: "
                            f"требуется {abs_amount}, доступно на balance."
                        )

                else:
                    # UNRESERVE, UNFREEZE — перемещение без защиты от минуса
                    # (размораживаем/возвращаем то, что было зарезервировано ранее)
                    await session.execute(
                        update(User)
                        .where(User.id == user_id)
                        .values(
                            **{_BALANCE_FIELD_MAP[from_field]: _BALANCE_FIELD_MAP[from_field] - abs_amount}
                        )
                    )
                    await session.execute(
                        update(User)
                        .where(User.id == user_id)
                        .values(
                            **{_BALANCE_FIELD_MAP[to_field]: _BALANCE_FIELD_MAP[to_field] + abs_amount}
                        )
                    )
            elif to_field and not from_field:
                # Только начисление/списание на один баланс
                await session.execute(
                    update(User)
                    .where(User.id == user_id)
                    .values(**{_BALANCE_FIELD_MAP[to_field]: _BALANCE_FIELD_MAP[to_field] + amount})
                )
            elif from_field and not to_field:
                # Только списание с одного баланса (legacy для OperationType.REFUND)
                await session.execute(
                    update(User)
                    .where(User.id == user_id)
                    .values(**{_BALANCE_FIELD_MAP[from_field]: _BALANCE_FIELD_MAP[from_field] + amount})
                )
            else:
                # Ни туда ни сюда — на обычный balance
                await session.execute(
                    update(User)
                    .where(User.id == user_id)
                    .values(balance=User.balance + amount)
                )
        else:
            # По умолчанию на balance
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(balance=User.balance + amount)
            )

    # Запись финансовой операции
    operation = BalanceOperation(
        user_id=user_id,
        amount=amount,
        operation_type=op_type,
        source_key=source_key,
        campaign_id=campaign_id,
        execution_id=execution_id,
        payment_id=payment_id,
    )
    session.add(operation)


async def get_balance(session: AsyncSession, user_id: int) -> int:
    """Возвращает обычный (доступный) баланс пользователя."""
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        return 0
    return user.balance


async def get_frozen_balance(session: AsyncSession, user_id: int) -> int:
    """Возвращает замороженный баланс."""
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    return user.frozen_balance if user else 0


async def get_available_balance(session: AsyncSession, user_id: int) -> int:
    """Возвращает доступный баланс: balance - reserved_balance.

    Это сумма, которую можно использовать для нового резервирования.
    """
    result = await session.execute(
        select(User.balance - User.reserved_balance).where(User.id == user_id)
    )
    value = result.scalar()
    return max(value, 0)


async def get_avg_reward(session: AsyncSession, category: str) -> int | None:
    """Возвращает среднюю награду за одно выполнение среди активных кампаний категории.

    Учитывает только кампании, у которых остались доступные выполнения.
    Возвращает None если активных кампаний нет.
    """
    from sqlalchemy import func

    result = await session.execute(
        select(func.avg(Campaign.reward_per_execution))
        .where(
            and_(
                Campaign.category == category,
                Campaign.status == CampaignStatus.ACTIVE,
                Campaign.completed_count < Campaign.total_count,
            )
        )
    )
    avg = result.scalar()
    if avg is None or avg == 0:
        return None
    return round(avg)


# ==================== ФИЛЬТРЫ ====================

BAD_WORDS = {
    "наркотики", "нарк", "drug", "drugs", "explosive", "бомба",
    "suicide", "самоубийство", "pistol", "revolver", "пистолет",
    "rifle", "винтовка", " оружие", "weapon", "prostit", "простит",
    "porn", "порно", "xxx", "pedophil", "pedophile",
}


def passes_name_filter(chat_title: str) -> bool:
    """Проверяет название чата на запрещённую лексику."""
    title_lower = chat_title.lower()
    for word in BAD_WORDS:
        if word in title_lower:
            return False
    return True
