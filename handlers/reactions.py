from __future__ import annotations

import logging

from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, and_
from datetime import datetime, timezone, timedelta

from keyboards import get_approval_keyboard
from states import ReactionStates
from config import settings
from text_ru import (
    TEXT_REACTIONS_HEADER, TEXT_NEXT_BUTTON, TEXT_BACK_TO_CATEGORIES,
    TEXT_NO_JOBS, TEXT_AUTO_WAITING, TEXT_AUTO_DONE,
    TEXT_SCREENSHOT_REACTION, TEXT_SCREENSHOT_REACTION_EXISTS,
    TEXT_SCREENSHOT_SENT, TEXT_CAMPAIGN_NOT_FOUND, TEXT_NO_OWN_JOBS,
    TEXT_TEMP_ERROR_CHECK, TEXT_CHECK_NOT_FOUND, TEXT_APPROVE_UNHANDLED,
    TEXT_APPROVE_OWNER_ONLY, TEXT_APPROVE_DONE, TEXT_APPROVE_NOTIFICATION,
    TEXT_REJECT_PROMPT, TEXT_REJECT_SAVED, TEXT_REJECT_REASON_HEADER,
    TEXT_CAMPAIGN_COMPLETE, TEXT_NEW_EVIDENCE, TEXT_EVIDENCE_CAMPAIGN,
    TEXT_EVIDENCE_CATEGORY, TEXT_EVIDENCE_EXECUTOR,
    TEXT_ERROR_GENERAL, TEXT_TEMP_ERROR, TEXT_CHECK_NOT_FOUND,
)

logger = logging.getLogger(__name__)

router = Router()
router.name = "reactions_handler"

CATEGORY_NAME_MAP: dict[str, str] = {
    "reactions": "Реакции",
}

# Кэш типов чатов (группа/канал) для определения auto vs screenshot
_chat_type_cache: dict[int, str] = {}


async def _render_reactions_page(callback: CallbackQuery, state: FSMContext, page: int = 0):
    """Render a page of reaction campaigns with A/S detection, pagination and execution filtering."""
    from database import Session
    from models import Campaign, CampaignStatus, Execution
    from main import bot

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
                    Campaign.category == "reactions",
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
                "Реакции\nЗаданий пока нет.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="К категориям", callback_data="earn_back:reactions")],
                ]),
            )
            return

        has_next = len(campaigns) > ITEMS
        display = campaigns[:ITEMS]

        kb_builder = InlineKeyboardBuilder()
        for c in display:
            chat_title = c.target_chat_title or f"#{c.target_chat_id}"
            username = c.target_chat_username or chat_title.lstrip("@")
            link = f"https://t.me/{username}"

            # Определяем тип: группа или супергруппа → авто, канал → скриншот
            # API-вызов на каждую кампанию дорог — используем кэш
            cache_key = c.target_chat_id
            if cache_key not in _chat_type_cache:
                try:
                    chat_member = await bot.get_chat(cache_key)
                    _chat_type_cache[cache_key] = chat_member.type
                except Exception:
                    # Не смогли определить → скриншот (безопасный fallback)
                    _chat_type_cache[cache_key] = "channel"
            has_auto = _chat_type_cache[cache_key] in ("group", "supergroup")

            if has_auto:
                kb_builder.button(text=f"A · {c.reward_per_execution} L", url=link)
                kb_builder.button(text="🔄", callback_data=f"reaction_auto:{c.id}")
            else:
                kb_builder.button(text=f"S · {c.reward_per_execution} L", url=link)
                kb_builder.button(text="🔄", callback_data=f"reaction_screenshot:{c.id}")

        # Pagination buttons
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text="◀ Назад", callback_data=f"reactions_page:{page - 1}"))
        if has_next:
            nav_buttons.append(InlineKeyboardButton(text="Вперёд ▶", callback_data=f"reactions_page:{page + 1}"))
        if nav_buttons:
            kb_builder.row(nav_buttons)

        kb_builder.row([InlineKeyboardButton(text="К категориям", callback_data="earn_back:reactions")])

        # Текст: показываем информацию О КАЖДОМ задании (ТЗ §3.1 пункт 5)
        msg_text = "Реакции\n\n"
        for idx, c in enumerate(display, 1):
            chat_title = c.target_chat_title or f"#{c.target_chat_id}"
            task_text = f"{idx}. {chat_title} — {c.reward_per_execution} L"
            cache_key = c.target_chat_id
            if cache_key not in _chat_type_cache:
                try:
                    chat_member = await bot.get_chat(cache_key)
                    _chat_type_cache[cache_key] = chat_member.type
                except Exception:
                    _chat_type_cache[cache_key] = "channel"
            task_has_auto = _chat_type_cache[cache_key] in ("group", "supergroup")
            if task_has_auto:
                msg_text += f"   (авто) допустимые: {c.reactions}\n"
            else:
                msg_text += f"   (скриншот)\n"

        await state.update_data(page=page)
        await callback.message.edit_text(
            msg_text,
            reply_markup=kb_builder.as_markup(),
        )
    except Exception as e:
        try:
            await callback.message.edit_text(f"Ошибка: {e}")
        except Exception:
            pass
    finally:
        await session.close()


@router.callback_query(F.data == "earn_cat:reactions")
async def cb_earn_reactions(callback: CallbackQuery, state: FSMContext):
    await _render_reactions_page(callback, state, page=0)


@router.callback_query(F.data.startswith("reactions_page:"))
async def cb_reactions_page(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    page = int(parts[1])
    await _render_reactions_page(callback, state, page=page)


@router.callback_query(F.data == "next_reaction")
async def cb_next_reaction(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    page = data.get("page", 0)
    await _render_reactions_page(callback, state, page=page + 1)


@router.callback_query(F.data.startswith("reaction_auto:"))
async def cb_reaction_auto(callback: CallbackQuery, state: FSMContext):
    from database import Session
    from models import Campaign, Execution, ExecutionStatus
    from main import bot
    import utils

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

        execution = Execution(
            campaign_id=campaign_id,
            user_id=user_id,
            status=ExecutionStatus.IN_PROGRESS,
            started_at=datetime.now(timezone.utc),
        )
        session.add(execution)

        # Резервируем бюджет кампании при начале выполнения (АТОМАРНО с commit)
        await utils.update_campaign_budget(
            session, campaign_id, "budget_used",
            campaign.reward_per_execution,
            source_key=f"reaction_reserve:{campaign_id}:{user_id}",
        )

        try:
            await session.flush()
            await session.commit()
        except Exception:
            await session.rollback()
            await callback.answer("Вы уже выполняете это задание. Дождитесь завершения.", show_alert=True)
            return

        await callback.answer(
            TEXT_AUTO_WAITING,
            show_alert=True,
        )
        await callback.message.answer(
            TEXT_AUTO_DONE
        )

    except Exception as e:
        await session.rollback()
        await callback.answer(f"Ошибка: {e}")
    finally:
        await session.close()


@router.callback_query(F.data.startswith("reaction_screenshot:"))
async def cb_reaction_screenshot(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    campaign_id = int(parts[1])

    session = Session()
    try:
        result = await session.execute(select(Campaign).where(Campaign.id == campaign_id))
        campaign = result.scalar_one_or_none()
        if not campaign:
            await callback.answer("Задание не найдено.")
            return

        user_id = callback.from_user.id
        if campaign.owner_id == user_id:
            await callback.answer(TEXT_NO_OWN_JOBS, show_alert=True)
            return
    finally:
        await session.close()

    await state.set_state(ReactionStates.WAITING_SCREENSHOT)
    await state.update_data(campaign_id=campaign_id)
    await callback.answer(TEXT_SCREENSHOT_REACTION)


@router.message(ReactionStates.WAITING_SCREENSHOT, F.content_type == "photo")
async def msg_reaction_screenshot(message: Message, state: FSMContext):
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
                        ExecutionStatus.IN_PROGRESS,
                        ExecutionStatus.APPROVED,
                    ]),
                )
            )
        )
        if existing.scalar_one_or_none():
            await message.answer(TEXT_SCREENSHOT_REACTION_EXISTS)
            await state.clear()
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
        execution.evidence_id = check.id

        owner_id = campaign.owner_id
        text = (
            f"Скриншот реакции\n"
            f"Кампания: {campaign.target_chat_title}\n"
            f"Исполнитель: @{message.from_user.username or message.from_user.first_name}"
        )

        await bot.send_photo(
            chat_id=owner_id,
            photo=photo.file_id,
            caption=text,
            reply_markup=get_approval_keyboard(execution.id, campaign_id),
        )

        await state.clear()
        await message.answer(TEXT_SCREENSHOT_SENT)
        await session.commit()
    except Exception as e:
        await session.rollback()
        await message.answer(f"Ошибка: {e}")
    finally:
        await session.close()


# ---------- Обработчик message_reaction для авто-проверки реакций ----------

async def _notify_campaign_complete(bot, campaign):
    """Отправляет уведомление заказчику о завершении кампании."""
    try:
        await bot.send_message(
            chat_id=campaign.owner_id,
            text=(
                f"🎉 Кампания #{campaign.id} завершена!\n"
                f"Объект: {campaign.target_chat_title}\n"
                f"Категория: {campaign.category.value}\n"
                f"Всего выполнений: {campaign.completed_count}/{campaign.total_count}"
            ),
        )
    except Exception as exc:
        logger.warning(f"Ошибка отправки уведомления о завершении кампании {campaign.id}: {exc}")


async def _process_reaction_update(update, new_reaction_emoji: str):
    """Проверяет, соответствует ли реакция авто-заданию, и начисляет награду."""
    import utils
    from database import Session
    from models import (
        Campaign, Execution, ExecutionStatus,
        OperationType,
    )
    from utils import update_balance
    from main import bot

    session = Session()
    try:
        user_id = update.user.id if update.user else None
        if not user_id:
            return

        message_id = update.message_id
        chat_id = update.chat.id

        result = await session.execute(
            select(Execution)
            .where(
                and_(
                    Execution.user_id == user_id,
                    Execution.status == ExecutionStatus.IN_PROGRESS,
                )
            )
        )
        executions = result.scalars().all()

        if not executions:
            return

        for execution in executions:
            camp_result = await session.execute(
                select(Campaign).where(Campaign.id == execution.campaign_id)
            )
            campaign = camp_result.scalar_one_or_none()
            if not campaign:
                continue

            if campaign.category.value != "reactions":
                continue

            if campaign.target_chat_id != chat_id:
                continue
            if campaign.target_message_id != message_id:
                continue

            allowed_reactions = campaign.reactions
            if not allowed_reactions:
                continue

            allowed_list = [r.strip() for r in allowed_reactions.split(",")]
            if new_reaction_emoji not in allowed_list:
                continue

            execution.status = ExecutionStatus.APPROVED
            execution.completed_at = datetime.now(timezone.utc)
            execution.reward = campaign.reward_per_execution
            campaign.completed_count += 1

            source_key = f"reaction_auto:{campaign.id}:{user_id}:{execution.id}"
            await update_balance(
                session, user_id, campaign.reward_per_execution,
                OperationType.EARNINGS,
                source_key=source_key,
                campaign_id=campaign.id,
                execution_id=execution.id,
            )
            # Бюджет уже зарезервирован при IN_PROGRESS — дублировать не нужно
            await session.commit()

            try:
                await bot.send_message(
                    chat_id=user_id,
                    text=f"✅ Реакция подтверждена!\nНачислено: {campaign.reward_per_execution} Leor"
                )
            except Exception as exc:
                logger.error(f"Ошибка отправки уведомления о реакции {user_id}: {exc}")

            await _notify_campaign_complete(bot, campaign)
            return

    except Exception as e:
        logger.error(f"Ошибка обработки реакции: {e}")
        await session.rollback()
    finally:
        await session.close()


@router.message_reaction()
async def msg_reaction_updated(update):
    """Обработчик изменения реакции на сообщении (auto-reaction check)."""
    try:
        if update.new_reaction:
            for reaction in update.new_reaction:
                if hasattr(reaction, 'emoji') and reaction.emoji:
                    await _process_reaction_update(
                        update=update,
                        new_reaction_emoji=reaction.emoji,
                    )
                    break
    except Exception as e:
        logger.error(f"Ошибка в msg_reaction_updated: {e}")
