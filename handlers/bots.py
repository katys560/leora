from __future__ import annotations

from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from datetime import datetime, timezone, timedelta
from sqlalchemy import select, and_

from keyboards import get_approval_keyboard
from config import settings
from states import BotTaskStates
from models import Campaign, CampaignStatus, Execution, ExecutionStatus
from text_ru import (
    TEXT_INVALID_BOT_TYPE, TEXT_CHECK_NOT_FOUND, TEXT_NO_OWN_JOBS,
    TEXT_ALREADY_EXECUTING, TEXT_CAMPAIGN_NOT_FOUND, TEXT_SCREENSHOT_SENT,
    TEXT_BOT_TIME_EXPIRED, TEXT_ERROR_GENERAL, TEXT_NO_JOBS,
)

router = Router()


@router.callback_query(F.data == "earn_cat:bots")
async def cb_earn_bots(callback: CallbackQuery, state: FSMContext):
    kb = InlineKeyboardBuilder()
    kb.button(text="Просто Start", callback_data="bot_type:simple_start")
    kb.button(text="Start + задание", callback_data="bot_type:task_start")
    await callback.message.edit_text(
        "Выберите тип задания для ботов:",
        reply_markup=kb.as_markup(),
    )


async def _render_bots_page(callback: CallbackQuery, state: FSMContext, bot_type: str, page: int = 0):
    """Render a page of bot campaigns with pagination and execution filtering."""
    from database import Session
    from models import Campaign, CampaignStatus, Execution

    ITEMS = settings.items_per_page
    valid_types = ["simple_start", "task_start"]
    if bot_type not in valid_types:
        await callback.answer(TEXT_INVALID_BOT_TYPE, show_alert=True)
        return

    category_filter = (
        Campaign.category == "bots"
        if bot_type == "simple_start"
        else Campaign.category == "bot_task"
    )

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
                    category_filter,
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

        bot_label = "Просто Start" if bot_type == "simple_start" else "Start + задание"

        if not campaigns:
            await callback.message.edit_text(
                f"Боты · {bot_label}\n{TEXT_NO_JOBS}.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="К категориям", callback_data="earn_back:bots")],
                ]),
            )
            return

        has_next = len(campaigns) > ITEMS
        display = campaigns[:ITEMS]

        kb_builder = InlineKeyboardBuilder()
        for c in display:
            bot_name = c.target_chat_title or f"#{c.target_chat_id}"
            bot_username = c.target_chat_username or bot_name.lstrip("@")
            kb_builder.button(
                text=f"{c.reward_per_execution} L — {bot_name}",
                url=f"https://t.me/{bot_username}",
            )
            kb_builder.button(text="🔄", callback_data=f"bot_check:{c.id}")
        kb_builder.adjust(2)

        # Pagination buttons
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text="◀ Назад", callback_data=f"bots_page:{bot_type}:{page - 1}"))
        if has_next:
            nav_buttons.append(InlineKeyboardButton(text="Вперёд ▶", callback_data=f"bots_page:{bot_type}:{page + 1}"))
        if nav_buttons:
            kb_builder.row(nav_buttons)

        kb_builder.row([InlineKeyboardButton(text="К категориям", callback_data="earn_back:bots")])

        text = f"Боты · {bot_label}\n\n"
        for c in display:
            bot_name = c.target_chat_title or f"#{c.target_chat_id}"
            text += f"• {bot_name}: {c.reward_per_execution} L\n"

        await state.update_data(bot_type=bot_type, page=page)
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


@router.callback_query(F.data.startswith("bot_type:"))
async def cb_bot_type(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    bot_type = parts[1]
    await _render_bots_page(callback, state, bot_type=bot_type, page=0)


@router.callback_query(F.data.startswith("bots_page:"))
async def cb_bots_page(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    bot_type = parts[1]
    page = int(parts[2])
    data = await state.get_data()
    current_type = data.get("bot_type", bot_type)
    await _render_bots_page(callback, state, bot_type=current_type, page=page)


@router.callback_query(F.data.startswith("bot_check:"))
async def cb_bot_check(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    campaign_id = int(parts[1])

    from database import Session
    from models import Campaign, Execution, ExecutionStatus

    session = Session()
    try:
        user_id = callback.from_user.id
        result = await session.execute(select(Campaign).where(Campaign.id == campaign_id))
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
                    Execution.status.in_([
                        ExecutionStatus.APPROVED,
                        ExecutionStatus.IN_PROGRESS,
                        ExecutionStatus.WAITING_APPROVAL,
                    ]),
                )
            )
        )
        if existing.scalar_one_or_none():
            await callback.answer(TEXT_ALREADY_EXECUTING, show_alert=True)
            return

        await state.set_state(BotTaskStates.WAITING_SCREENSHOT)
        await state.update_data(campaign_id=campaign_id)

        instruction = campaign.instruction or "Нажмите /start в боте и отправьте скриншот."

        # Устанавливаем deadline в зависимости от типа задания (ТЗ: оба типа имеют ограничения)
        # Используем campaign.bot_type (устанавливается при создании кампании)
        is_task = campaign.bot_type == "task_start"
        if is_task:
            max_minutes = settings.bot_task_max_minutes
            deadline = datetime.now(timezone.utc) + timedelta(minutes=max_minutes)
            instruction += f"\n\nВремя на выполнение: {max_minutes} минут."
        else:
            # simple_start — более быстрое ограничение
            max_minutes = settings.bot_simple_start_max_minutes
            deadline = datetime.now(timezone.utc) + timedelta(minutes=max_minutes)
            instruction += f"\n\nВремя на выполнение: {max_minutes} минут."

        await state.update_data(deadline=deadline.isoformat())
        await callback.message.answer(instruction + "\n\nПосле выполнения отправьте скриншот в этом чате.")
    finally:
        await session.close()


@router.message(BotTaskStates.WAITING_SCREENSHOT, F.content_type == "photo")
async def msg_bot_screenshot(message: Message, state: FSMContext):
    from database import Session
    from models import Campaign, Execution, ExecutionStatus, CheckRecord
    from main import bot

    session = Session()
    try:
        data = await state.get_data()
        campaign_id = data.get("campaign_id")
        if not campaign_id:
            await message.answer("Ошибка: задание не найдено. Отправьте /start заново.")
            await state.clear()
            return

        result = await session.execute(select(Campaign).where(Campaign.id == campaign_id))
        campaign = result.scalar_one_or_none()
        if not campaign:
            await message.answer("Задание не найдено.")
            await state.clear()
            return

        user_id = message.from_user.id
        if campaign.owner_id == user_id:
            await message.answer(TEXT_NO_OWN_JOBS)
            await state.clear()
            return

        # ТЗ §3.2: проверка наличия свободных мест перед принятием выполнения
        if campaign.completed_count >= campaign.total_count:
            await message.answer("Задание уже выполнено полностью. Свободных мест нет.")
            await state.clear()
            return

        existing = await session.execute(
            select(Execution).where(
                and_(
                    Execution.campaign_id == campaign_id,
                    Execution.user_id == user_id,
                    Execution.status.in_([
                        ExecutionStatus.WAITING_APPROVAL,
                        ExecutionStatus.WAITING_SCREENSHOT,
                    ]),
                )
            )
        )
        if existing.scalar_one_or_none():
            await message.answer(TEXT_ALREADY_EXECUTING)
            await state.clear()
            return

        deadline_str = data.get("deadline")
        if deadline_str:
            deadline = datetime.fromisoformat(deadline_str)
            if message.date > deadline:
                await message.answer(TEXT_BOT_TIME_EXPIRED)
                await state.clear()
                return

        now = datetime.now(timezone.utc)
        evidence_deadline = now + timedelta(hours=12)

        execution = Execution(
            campaign_id=campaign_id,
            user_id=user_id,
            status=ExecutionStatus.WAITING_APPROVAL,
            started_at=now,
            evidence_deadline=evidence_deadline,
            deadline=deadline,
        )
        session.add(execution)
        await session.flush()

        photo = message.photo[-1]
        check = CheckRecord(
            execution_id=execution.id,
            user_id=user_id,
            evidence_type="screenshot",
            message_id=message.message_id,
        )
        session.add(check)
        execution.evidence_id = check.id

        owner_id = campaign.owner_id
        bot_type_label = "Просто Start" if campaign.category.value == "bots" else "Start + задание"
        text = (
            f"Скриншот бота\n"
            f"Кампания: {campaign.target_chat_title}\n"
            f"Тип: {bot_type_label}\n"
            f"Исполнитель: @{message.from_user.username or message.from_user.first_name}"
        )

        await bot.send_photo(
            chat_id=owner_id,
            photo=photo.file_id,
            caption=text,
            reply_markup=get_approval_keyboard(execution.id, campaign_id),
        )

        await state.clear()
        await message.answer("Скриншот отправлен на проверку. Срок: 12 часов.")
        await session.commit()
    except Exception as e:
        await session.rollback()
        await message.answer(f"Ошибка: {e}")
    finally:
        await session.close()
