from __future__ import annotations

from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.exceptions import TelegramAPIError
from datetime import datetime, timezone, timedelta

from config import settings
from models import ExecutionStatus
from text_ru import (
    TEXT_CHECK_NOT_FOUND, TEXT_NO_OWN_JOBS, TEXT_ALREADY_EXECUTING,
    TEXT_BOOST_CONFIRMED, TEXT_NO_JOBS, TEXT_BACK_TO_CATEGORIES,
    TEXT_ERROR_GENERAL, TEXT_TEMP_ERROR,
)

router = Router()


async def _render_boost_page(callback: CallbackQuery, state: FSMContext, page: int = 0):
    """Render a page of boost campaigns with pagination and execution filtering."""
    from database import Session
    from sqlalchemy import select, and_
    from models import Campaign, CampaignStatus, Execution

    ITEMS = settings.items_per_page
    user_id = callback.from_user.id

    # Execution subquery filter — skip campaigns user already started
    # Включая APPROVED — пользователь не видит выполненные задания (ТЗ §3.4)
    pending_statuses = [
        "pending",
        "waiting_screenshot",
        "waiting_approval",
        "in_progress",
        "approved",
    ]

    subq = (
        select(Execution.campaign_id)
        .where(
            and_(
                Execution.user_id == user_id,
                Execution.status.in_(pending_statuses),
            )
        )
        .scalar_subquery()
    )

    session = Session()
    try:
        result = await session.execute(
            select(Campaign)
            .where(
                and_(
                    Campaign.category == "boost",
                    Campaign.status == CampaignStatus.ACTIVE,
                    Campaign.owner_id != user_id,
                    Campaign.completed_count < Campaign.total_count,
                    # Остаток бюджета: total - (used - refunded) > 0
                    (Campaign.budget_total - (Campaign.budget_used - Campaign.budget_refunded)) > 0,
                    Campaign.id.notin_(subq),
                )
            )
            .order_by(
                Campaign.reward_per_execution.desc(),
                Campaign.created_at.asc(),
                Campaign.id.asc(),
            )
            .offset(page * ITEMS)
            .limit(ITEMS + 1)
        )
        campaigns = result.scalars().all()

        if not campaigns:
            await callback.message.edit_text(
                f"Telegram Boost\n{TEXT_NO_JOBS}.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="К категориям", callback_data="earn_back:boost")],
                ]),
            )
            return

        has_next = len(campaigns) > ITEMS
        display = campaigns[:ITEMS]

        kb_builder = InlineKeyboardBuilder()
        for c in display:
            chat_title = c.target_chat_title or f"#{c.target_chat_id}"
            chat_username = c.target_chat_username or chat_title.lstrip("@")
            kb_builder.button(
                text=f"{c.reward_per_execution} L — {chat_title}",
                url=f"https://t.me/{chat_username}",
            )
            kb_builder.button(text="🔄", callback_data=f"boost_check:{c.id}")

        kb_builder.adjust(2)

        # Pagination buttons
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text="◀ Назад", callback_data=f"boost_page:{page - 1}"))
        if has_next:
            nav_buttons.append(InlineKeyboardButton(text="Вперёд ▶", callback_data=f"boost_page:{page + 1}"))
        if nav_buttons:
            kb_builder.row(nav_buttons)

        kb_builder.row([InlineKeyboardButton(text="К категориям", callback_data="earn_back:boost")])

        text = "Telegram Boost\n\n"
        for c in display:
            chat_title = c.target_chat_title or f"#{c.target_chat_id}"
            text += f"• {chat_title}: {c.reward_per_execution} L за буст\n"

        await state.update_data(page=page)
        await callback.message.edit_text(
            text,
            reply_markup=kb_builder.as_markup(),
        )
    except Exception as e:
        try:
            await callback.message.edit_text(f"Ошибка: {e}")
        except Exception:
            pass
    finally:
        await session.close()


@router.callback_query(F.data == "earn_cat:boost")
async def cb_earn_boost(callback: CallbackQuery, state: FSMContext):
    await _render_boost_page(callback, state, page=0)


@router.callback_query(F.data.startswith("boost_page:"))
async def cb_boost_page(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    page = int(parts[1])
    await _render_boost_page(callback, state, page=page)


@router.callback_query(F.data.startswith("boost_check:"))
async def cb_boost_check(callback: CallbackQuery, state: FSMContext):
    from database import Session
    from sqlalchemy import select, and_
    from models import Campaign, Execution, ExecutionStatus, SubscriptionControl, OperationType
    from utils import update_balance, update_campaign_budget
    from aiogram.exceptions import TelegramAPIError
    from main import bot

    parts = callback.data.split(":")
    campaign_id = int(parts[1])

    session = Session()
    try:
        user_id = callback.from_user.id

        result = await session.execute(
            select(Campaign).where(Campaign.id == campaign_id)
        )
        campaign = result.scalar_one_or_none()
        if not campaign:
            await callback.answer("Задание не найдено.")
            return

        if campaign.owner_id == user_id:
            await callback.answer(TEXT_NO_OWN_JOBS)
            return

        # ТЗ §3.2: проверка наличия свободных мест перед принятием выполнения
        if campaign.completed_count >= campaign.total_count:
            await callback.answer("Задание уже выполнено полностью. Свободных мест нет.", show_alert=True)
            return

        existing = await session.execute(
            select(Execution).where(
                and_(
                    Execution.campaign_id == campaign_id,
                    Execution.user_id == user_id,
                    Execution.status.in_([ExecutionStatus.APPROVED, ExecutionStatus.IN_PROGRESS]),
                )
            )
        )
        if existing.scalar_one_or_none():
            await callback.answer(TEXT_ALREADY_EXECUTING, show_alert=True)
            return

        try:
            # aiogram 3.x: snake_case метод
            # get_user_chat_boosts уже возвращает бусты для user_id — проверяем наличие бустов
            boosts = await bot.get_user_chat_boosts(
                chat_id=campaign.target_chat_id,
                user_id=user_id,
            )
        except (TelegramAPIError, Exception):
            await callback.message.answer(
                "Временная техническая ошибка. Попробуйте ещё раз.",
            )
            return

        # boosts.boosts — список бустов этого пользователя в этом чате
        # Пустой список = нет бустов
        # Ошибка Telegram API уже обработана выше
        has_boost = bool(boosts.boosts)

        if not has_boost:
            await callback.answer(
                "Буст не обнаружен. Добавьте буст и проверьте ещё раз.",
                show_alert=True,
            )
            return

        # Double-check duplicate before crediting
        dup_check = await session.execute(
            select(Execution).where(
                and_(
                    Execution.campaign_id == campaign_id,
                    Execution.user_id == user_id,
                    Execution.status.in_([ExecutionStatus.APPROVED, ExecutionStatus.IN_PROGRESS]),
                )
            )
        )
        if dup_check.scalar_one_or_none():
            await callback.answer(TEXT_ALREADY_EXECUTING, show_alert=True)
            return

        source_key = f"boost:{campaign_id}:{user_id}"
        await update_balance(
            session, user_id, campaign.reward_per_execution,
            OperationType.EARNINGS,
            source_key=source_key,
            campaign_id=campaign_id,
        )

        now = datetime.now(timezone.utc)
        control_expires = now + timedelta(days=settings.subscription_control_days)

        execution = Execution(
            campaign_id=campaign_id,
            user_id=user_id,
            status=ExecutionStatus.APPROVED,
            started_at=now,
            completed_at=now,
            reward=campaign.reward_per_execution,
            control_expires_at=control_expires,
        )
        session.add(execution)
        await session.flush()

        campaign.completed_count += 1

        await update_campaign_budget(
            session, campaign_id, "budget_used",
            campaign.reward_per_execution,
            source_key=f"camp_budget_use_boost:{campaign_id}:{user_id}",
        )

        control = SubscriptionControl(
            execution_id=execution.id,
            user_id=user_id,
            campaign_id=campaign_id,
            target_chat_id=campaign.target_chat_id,
            reward_amount=campaign.reward_per_execution,
            control_expires_at=control_expires,
        )
        session.add(control)

        await session.commit()

        await callback.answer(
            f"Буст подтверждён! Начислено {campaign.reward_per_execution} Leor. "
            f"Гарантийный контроль 7 дней.",
            show_alert=True,
        )

    except Exception as e:
        await session.rollback()
        await callback.answer(f"Ошибка: {e}")
    finally:
        await session.close()
