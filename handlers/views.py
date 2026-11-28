from __future__ import annotations

from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, and_
from datetime import datetime, timezone, timedelta

from keyboards import get_approval_keyboard
from states import ViewsStates, MainStates
from text_ru import (
    TEXT_VIEWS_HEADER, TEXT_VIEWS_REWARD, TEXT_VIEWS_INSTRUCTIONS,
    TEXT_NO_JOBS, TEXT_BACK_TO_CATEGORIES, TEXT_SEND_SCREENSHOT_FIRST,
    TEXT_SCREENSHOT_PROMPT, TEXT_SCREENSHOT_SENT, TEXT_SCREENSHOT_WAITING_12H,
    TEXT_CAMPAIGN_NOT_FOUND, TEXT_NO_OWN_JOBS, TEXT_ERROR_GENERAL,
    TEXT_CHECK_NOT_FOUND, TEXT_TEMP_ERROR_CHECK, TEXT_NEW_EVIDENCE,
    TEXT_EVIDENCE_CAMPAIGN, TEXT_EVIDENCE_CATEGORY, TEXT_EVIDENCE_EXECUTOR,
    TEXT_APPROVE_NOTIFICATION, TEXT_CAMPAIGN_COMPLETE,
    TEXT_REJECT_PROMPT, TEXT_REJECT_SAVED, TEXT_REJECT_REASON_HEADER,
    TEXT_APPROVE_DONE, TEXT_APPROVE_UNHANDLED, TEXT_APPROVE_OWNER_ONLY,
    TEXT_TEMP_ERROR,
)

router = Router()


async def _render_views_page(callback: CallbackQuery, state: FSMContext, page: int = 0):
    """Render a page of views campaigns with pagination and execution filtering."""
    from database import Session
    from models import Campaign, CampaignStatus, Execution
    from main import bot
    from config import settings

    ITEMS = settings.items_per_page
    user_id = callback.from_user.id

    # Pending statuses for Execution subquery — filter out campaigns user already started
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
                    Campaign.category == "views",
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
                f"{TEXT_VIEWS_HEADER}\n{TEXT_NO_JOBS}.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=TEXT_BACK_TO_CATEGORIES, callback_data="earn_back:views")],
                ]),
            )
            return

        # Peek: if there's a 9th item, there are more pages
        has_next = len(campaigns) > ITEMS
        display = campaigns[:ITEMS]

        kb_builder = InlineKeyboardBuilder()
        for c in display:
            chat_title = c.target_chat_title or f"#{c.target_chat_id}"
            username = c.target_chat_username or chat_title.lstrip("@")
            link = f"https://t.me/{username}"
            # Кнопка перехода к кампании
            kb_builder.button(
                text=f"{c.reward_per_execution} L — {chat_title}",
                url=link,
            )
            # Кнопка начала выполнения (сохраняет campaign_id в state)
            kb_builder.button(
                text="✅ Выполняю",
                callback_data=f"view_start:{c.id}",
            )
        kb_builder.adjust(2)

        # Pagination buttons
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text="◀ Назад", callback_data=f"views_page:{page - 1}"))
        if has_next:
            nav_buttons.append(InlineKeyboardButton(text="Вперёд ▶", callback_data=f"views_page:{page + 1}"))
        if nav_buttons:
            kb_builder.row(nav_buttons)

        kb_builder.row([InlineKeyboardButton(text="К категориям", callback_data="earn_back:views")])

        text = f"Просмотры\n\n"
        for c in display:
            chat_title = c.target_chat_title or f"#{c.target_chat_id}"
            text += f"• {chat_title}: {c.reward_per_execution} L\n"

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


@router.callback_query(F.data == "earn_cat:views")
async def cb_earn_views(callback: CallbackQuery, state: FSMContext):
    await _render_views_page(callback, state, page=0)


@router.callback_query(F.data.startswith("views_page:"))
async def cb_views_page(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    page = int(parts[1])
    await _render_views_page(callback, state, page=page)


@router.callback_query(F.data.startswith("view_start:"))
async def cb_view_start(callback: CallbackQuery, state: FSMContext):
    """Пользователь нажал '✅ Выполняю' на конкретной кампании."""
    parts = callback.data.split(":")
    campaign_id = int(parts[1])
    await state.set_state(ViewsStates.WAITING_SCREENSHOT)
    await state.update_data(campaign_id=campaign_id, page=0)
    await callback.message.answer(TEXT_SCREENSHOT_PROMPT)
    await callback.answer()


@router.callback_query(F.data == "next_view")
async def cb_next_view(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    page = data.get("page", 0)
    await _render_views_page(callback, state, page=page + 1)


@router.callback_query(F.data == "send_screenshot")
async def cb_send_screenshot(callback: CallbackQuery, state: FSMContext):
    current_state = await state.get_state()
    if current_state != ViewsStates.WAITING_SCREENSHOT:
        await callback.answer(TEXT_SEND_SCREENSHOT_FIRST, show_alert=True)
        return
    await callback.answer(TEXT_SCREENSHOT_PROMPT)


@router.message(ViewsStates.WAITING_SCREENSHOT, F.content_type == "photo")
async def msg_screenshot_views(message: Message, state: FSMContext):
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
            await message.answer(TEXT_CAMPAIGN_NOT_FOUND)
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

        # === ЗАЩИТА: проверка на существующее ожидающее выполнение ===
        # Исключаем повторную отправку скриншотов и несколько заявок на одно задание
        # Включая APPROVED — чтобы нельзя было отправить скриншот после уже одобренного выполнения
        existing = await session.execute(
            select(Execution).where(
                and_(
                    Execution.campaign_id == campaign_id,
                    Execution.user_id == user_id,
                    Execution.status.in_([
                        ExecutionStatus.WAITING_SCREENSHOT,
                        ExecutionStatus.WAITING_APPROVAL,
                        ExecutionStatus.IN_PROGRESS,
                        ExecutionStatus.APPROVED,
                    ]),
                )
            )
        )
        if existing.scalar_one_or_none():
            await message.answer(
                "У вас уже есть ожидающее выполнение по этой кампании. "
                "Дождитесь проверки текущего задания."
            )
            return

        now = datetime.now(timezone.utc)
        deadline = now + timedelta(hours=12)

        execution = Execution(
            campaign_id=campaign_id,
            user_id=user_id,
            status=ExecutionStatus.WAITING_APPROVAL,
            started_at=now,
            evidence_deadline=deadline,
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
        await session.flush()

        execution.evidence_id = check.id

        owner_id = campaign.owner_id
        owner_text = (
            f"{TEXT_NEW_EVIDENCE}\n"
            f"{TEXT_EVIDENCE_CAMPAIGN.format(campaign_title=campaign.target_chat_title)}\n"
            f"{TEXT_EVIDENCE_CATEGORY.format(category=campaign.category.value)}\n"
            f"{TEXT_EVIDENCE_EXECUTOR.format(username=message.from_user.username or message.from_user.first_name)}\n"
        )

        await bot.send_photo(
            chat_id=owner_id,
            photo=photo.file_id,
            caption=owner_text,
            reply_markup=get_approval_keyboard(execution.id, campaign_id),
        )

        await state.clear()
        await message.answer(TEXT_SCREENSHOT_WAITING_12H)

        await session.commit()
    except Exception as e:
        await session.rollback()
        await message.answer(f"Ошибка: {e}")
    finally:
        await session.close()


@router.callback_query(F.data.startswith("views_approve:"))
async def cb_views_check(callback: CallbackQuery, state: FSMContext):
    """Проверка выполнения через 🔄 для просмотров."""
    from database import Session
    from models import Campaign, Execution, ExecutionStatus
    from aiogram.exceptions import TelegramAPIError
    from main import bot

    parts = callback.data.split(":")
    campaign_id = int(parts[1])

    session = Session()
    try:
        user_id = callback.from_user.id

        result = await session.execute(select(Campaign).where(Campaign.id == campaign_id))
        campaign = result.scalar_one_or_none()
        if not campaign:
            await callback.answer("Задание не найдено.")
            return

        if campaign.owner_id == user_id:
            await callback.answer("Нельзя выполнять собственные задания.")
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
                        ExecutionStatus.WAITING_SCREENSHOT,
                    ]),
                )
            )
        )
        if existing.scalar_one_or_none():
            await callback.answer("Вы уже выполняли это задание.", show_alert=True)
            return

        await callback.message.answer("Для просмотров требуется скриншот. Нажмите «Отправить скриншот».")
    except Exception:
        pass
    finally:
        await session.close()


@router.callback_query(F.data.startswith("approve:"))
async def cb_approve(callback: CallbackQuery, state: FSMContext):
    from database import Session
    from sqlalchemy import select
    from models import Campaign, Execution, CheckRecord, CampaignStatus, OperationType
    from utils import update_balance, update_campaign_budget
    from main import bot

    parts = callback.data.split(":")
    execution_id = int(parts[1])
    campaign_id = int(parts[2])

    session = Session()
    try:
        result = await session.execute(
            select(Execution).where(Execution.id == execution_id)
        )
        execution = result.scalar_one_or_none()
        if not execution or execution.status != ExecutionStatus.WAITING_APPROVAL:
            await callback.answer(TEXT_APPROVE_UNHANDLED)
            return

        camp_result = await session.execute(
            select(Campaign).where(Campaign.id == campaign_id)
        )
        campaign = camp_result.scalar_one_or_none()
        if not campaign or campaign.owner_id != callback.from_user.id:
            await callback.answer(TEXT_APPROVE_OWNER_ONLY)
            return

        execution.status = ExecutionStatus.APPROVED
        execution.completed_at = datetime.now(timezone.utc)
        execution.reward = campaign.reward_per_execution

        campaign.completed_count += 1

        await update_campaign_budget(
            session, campaign_id, "budget_used",
            campaign.reward_per_execution,
            source_key=f"camp_budget_use_approve:{execution_id}",
        )

        check_result = await session.execute(
            select(CheckRecord).where(CheckRecord.id == execution.evidence_id)
        )
        check = check_result.scalar_one_or_none()
        if check:
            check.approved_by = callback.from_user.id
            check.approved_at = datetime.now(timezone.utc)

        source_key = f"approve:{execution_id}:{campaign_id}"
        await update_balance(
            session, execution.user_id, campaign.reward_per_execution,
            OperationType.EARNINGS,
            source_key=source_key,
            campaign_id=campaign_id,
            execution_id=execution_id,
        )

        # Subscription control для channel/group
        if campaign.category.value in ("channel", "group"):
            from models import SubscriptionControl
            from datetime import datetime, timezone, timedelta
            control_expires_at = datetime.now(timezone.utc) + timedelta(
                days=__import__("config").settings.subscription_control_days
            )
            execution.control_expires_at = control_expires_at
            execution.frozen = False
            control = SubscriptionControl(
                execution_id=execution.id,
                user_id=execution.user_id,
                campaign_id=campaign_id,
                target_chat_id=campaign.target_chat_id,
                reward_amount=campaign.reward_per_execution,
                control_expires_at=control_expires_at,
            )
            session.add(control)

        await session.commit()

        # Уведомление о завершении кампании
        await _notify_campaign_complete(bot, campaign)

        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.answer(TEXT_APPROVE_DONE)

        await bot.send_message(
            chat_id=execution.user_id,
            text=TEXT_APPROVE_NOTIFICATION.format(reward=campaign.reward_per_execution)
        )

    except Exception as e:
        await session.rollback()
        await callback.answer(f"Ошибка: {e}")
    finally:
        await session.close()


@router.callback_query(F.data.startswith("reject:"))
async def cb_reject(callback: CallbackQuery, state: FSMContext):
    from database import Session
    from sqlalchemy import select
    from models import Campaign, Execution, CheckRecord

    parts = callback.data.split(":")
    execution_id = int(parts[1])
    campaign_id = int(parts[2])

    session = Session()
    try:
        result = await session.execute(
            select(Execution).where(Execution.id == execution_id)
        )
        execution = result.scalar_one_or_none()
        if not execution or execution.status != ExecutionStatus.WAITING_APPROVAL:
            await callback.answer(TEXT_APPROVE_UNHANDLED)
            return

        camp_result = await session.execute(
            select(Campaign).where(Campaign.id == campaign_id)
        )
        campaign = camp_result.scalar_one_or_none()
        if not campaign or campaign.owner_id != callback.from_user.id:
            await callback.answer(TEXT_APPROVE_OWNER_ONLY)
            return

        text = TEXT_REJECT_PROMPT
        await state.set_state(MainStates.WAITING_REJECTION)
        await state.update_data(execution_id=execution_id, campaign_id=campaign_id)
        await callback.message.answer(text)
    except Exception as e:
        await session.rollback()
        await callback.answer(f"Ошибка: {e}")
    finally:
        await session.close()


@router.message(MainStates.WAITING_REJECTION)
async def msg_rejection_reason(message: Message, state: FSMContext):
    from database import Session
    from sqlalchemy import select
    from models import Execution, CheckRecord
    from main import bot

    data = await state.get_data()
    execution_id = data.get("execution_id")
    campaign_id = data.get("campaign_id")

    session = Session()
    try:
        result = await session.execute(
            select(Execution).where(Execution.id == execution_id)
        )
        execution = result.scalar_one_or_none()
        if not execution:
            await message.answer(TEXT_CAMPAIGN_NOT_FOUND)
            await state.clear()
            return

        rejection_reason = message.text.strip()
        execution.status = ExecutionStatus.REJECTED
        execution.rejection_reason = rejection_reason

        check_result = await session.execute(
            select(CheckRecord).where(CheckRecord.id == execution.evidence_id)
        )
        check = check_result.scalar_one_or_none()
        if check:
            check.rejected_at = datetime.now(timezone.utc)
            check.rejection_reason = rejection_reason

        await session.commit()

        await bot.send_message(
            chat_id=execution.user_id,
            text=TEXT_REJECT_REASON_HEADER.format(reason=rejection_reason)
        )

        await state.clear()
        await message.answer(TEXT_REJECT_SAVED)
    except Exception as e:
        await session.rollback()
        await message.answer(TEXT_ERROR_GENERAL.format(error=e))
    finally:
        await session.close()


async def _notify_campaign_complete(bot, campaign):
    """Отправляет уведомление заказчику о завершении кампании."""
    import logging
    logger = logging.getLogger(__name__)
    try:
        await bot.send_message(
            chat_id=campaign.owner_id,
            text=TEXT_CAMPAIGN_COMPLETE.format(
                id=campaign.id,
                obj=campaign.target_chat_title,
                cat=campaign.category.value,
                done=campaign.completed_count,
                total=campaign.total_count,
            ),
        )
    except Exception as exc:
        logger.warning(f"Ошибка отправки уведомления: {exc}")
