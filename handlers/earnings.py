from __future__ import annotations

from aiogram import Router, F
from aiogram.types import CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select, and_
from sqlalchemy.orm import joinedload
from datetime import datetime, timezone

from config import settings
from models import (
    Campaign, CampaignStatus, Execution, ExecutionStatus,
    OperationType,
)
from text_ru import (
    TEXT_NO_JOBS, TEXT_BACK_TO_CATEGORIES, TEXT_PAGE_BACK, TEXT_PAGE_FORWARD,
    TEXT_NAVIGATION_ERROR, TEXT_SUB_NOT_FOUND, TEXT_SUB_CONFIRMED,
    TEXT_CAMPAIGN_COMPLETE, TEXT_NO_OWN_JOBS, TEXT_ALREADY_EXECUTING,
    TEXT_TEMP_ERROR,
    CAT_CHANNEL, CAT_GROUP, CAT_VIEWS, CAT_REACTIONS, CAT_BOTS, CAT_BOOST,
)

router = Router()
router.name = "earnings_handler"


CATEGORY_NAME_MAP: dict[str, str] = {
    "channel": CAT_CHANNEL,
    "group": CAT_GROUP,
    "views": CAT_VIEWS,
    "reactions": CAT_REACTIONS,
    "bots": CAT_BOTS,
    "boost": CAT_BOOST,
}


def _build_back_button(context: str, category: str) -> InlineKeyboardButton:
    """Создаёт кнопку возврата в категории."""
    prefix = "earn_back" if context == "earn" else "promo_back"
    return InlineKeyboardButton(
        text=TEXT_BACK_TO_CATEGORIES,
        callback_data=f"{prefix}:{category}"
    )


def _build_pagination_kb(page: int, total_pages: int, context: str = "earn") -> list[InlineKeyboardButton]:
    """Строит строку пагинации с учётом контекста (earn / promo)."""
    buttons = []
    if total_pages > 1:
        if page > 0:
            buttons.append(InlineKeyboardButton(
                text=TEXT_PAGE_BACK,
                callback_data=f"page:{page - 1}:{total_pages}:{context}",
            ))
        else:
            buttons.append(InlineKeyboardButton(
                text=TEXT_PAGE_BACK,
                callback_data=f"page:0:{total_pages}:{context}",
            ))
        if page < total_pages - 1:
            buttons.append(InlineKeyboardButton(
                text=TEXT_PAGE_FORWARD,
                callback_data=f"page:{page + 1}:{total_pages}:{context}",
            ))
        else:
            buttons.append(InlineKeyboardButton(
                text=TEXT_PAGE_FORWARD,
                callback_data=f"page:{page}:{total_pages}:{context}",
            ))
    return buttons


# ---------------------------------------------------------------------------
# Unified job listing — replaces _render_jobs + _render_jobs_promo
# ---------------------------------------------------------------------------

async def _render_jobs_list(
    callback: CallbackQuery,
    state: FSMContext,
    edit: bool = True,
    context: str = "earn",
) -> None:
    """Универсальный рендер списка заданий (earn / promo).

    * context — "earn" или "promo", определяет callback префикс кнопки
      «К категориям» и префикс пагинации.
    """
    from database import Session
    from main import bot

    session = Session()
    try:
        user_id = callback.from_user.id
        data = await state.get_data()
        category = data.get("category", "channel")
        page = data.get("page", 0)
        ITEMS = settings.items_per_page

        pending_statuses = [
            ExecutionStatus.APPROVED,
            ExecutionStatus.IN_PROGRESS,
            ExecutionStatus.WAITING_SCREENSHOT,
            ExecutionStatus.WAITING_APPROVAL,
        ]

        # Уже выполненные или текущие выполнения пользователя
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

        # === Запрос кампаний ===
        result = await session.execute(
            select(Campaign)
            .where(
                Campaign.category == category,
                Campaign.status == CampaignStatus.ACTIVE,
                Campaign.owner_id != user_id,
                Campaign.completed_count < Campaign.total_count,
                # Остаток бюджета: total - (used - refunded) > 0
                (Campaign.budget_total - (Campaign.budget_used - Campaign.budget_refunded)) > 0,
                Campaign.id.notin_(subq),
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

        # Общее количество
        total_result = await session.execute(
            select(Campaign.id)
            .where(
                Campaign.category == category,
                Campaign.status == CampaignStatus.ACTIVE,
                Campaign.owner_id != user_id,
                Campaign.completed_count < Campaign.total_count,
                # Остаток бюджета: total - (used - refunded) > 0
                (Campaign.budget_total - (Campaign.budget_used - Campaign.budget_refunded)) > 0,
                Campaign.id.notin_(subq),
            )
        )
        total_count = len(total_result.scalars().all())
        total_pages = max((total_count + ITEMS - 1) // ITEMS, 1)

        # Кнопка «К категориям»
        back_btn = _build_back_button(context, category)

        if not campaigns:
            cat_name = CATEGORY_NAME_MAP.get(category, category)
            text = f"{cat_name}\n{TEXT_NO_JOBS}."
            kb = InlineKeyboardMarkup(inline_keyboard=[[back_btn]])
            if edit:
                await callback.message.edit_text(text, reply_markup=kb)
            else:
                await callback.message.answer(text, reply_markup=kb)
            await state.update_data(page=0)
            return

        display_campaigns = campaigns[:ITEMS]
        kb_builder = InlineKeyboardBuilder()

        for c in display_campaigns:
            chat_title = c.target_chat_title or f"#{c.target_chat_id}"
            username = c.target_chat_username or chat_title.lstrip("@")
            link = f"https://t.me/{username}"
            reward_text = f"{c.reward_per_execution} L"

            kb_builder.button(text=reward_text, url=link)
            kb_builder.button(text="🔄", callback_data=f"check:{c.id}")
            kb_builder.adjust(2)

        # Пагинация
        pagination_kb = _build_pagination_kb(page, total_pages, context=context)
        kb_builder.row(pagination_kb)
        kb_builder.row([back_btn])

        cat_name = CATEGORY_NAME_MAP.get(category, category)
        header = f"{cat_name}"

        if edit:
            await callback.message.edit_text(
                header,
                reply_markup=kb_builder.as_markup(),
            )
        else:
            await callback.message.answer(
                header,
                reply_markup=kb_builder.as_markup(),
            )

        await state.update_data(page=page, category=category)

    except Exception as e:
        try:
            await callback.message.edit_text(f"Ошибка: {e}")
        except Exception:
            pass
    finally:
        await session.close()


# ---------------------------------------------------------------------------
# Callback handlers
# ---------------------------------------------------------------------------

@router.callback_query(F.data.startswith("earn_cat:"))
async def cb_earn_category(callback: CallbackQuery, state: FSMContext):
    cat = callback.data.split(":", 1)[1]
    await state.update_data(category=cat, page=0)
    await _render_jobs_list(callback, state, edit=True, context="earn")


@router.callback_query(F.data.startswith("promo_cat:"))
async def cb_promo_category(callback: CallbackQuery, state: FSMContext):
    """Список заданий в разделе "Продвижение"."""
    cat = callback.data.split(":", 1)[1]
    await state.update_data(category=cat, page=0)
    await _render_jobs_list(callback, state, edit=True, context="promo")


@router.callback_query(F.data.startswith("page:"))
async def cb_pagination(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    if len(parts) < 4:
        await callback.answer(TEXT_NAVIGATION_ERROR)
        return

    context = parts[3]  # "earn" или "promo"
    new_page = int(parts[1])
    total = int(parts[2])

    if total == 0 or new_page < 0 or new_page >= total:
        await callback.answer(TEXT_NAVIGATION_ERROR)
        return

    await callback.answer()
    await _render_jobs_list(callback, state, edit=True, context=context)


# ---------------------------------------------------------------------------
# Check / Execute handler
# ---------------------------------------------------------------------------

@router.callback_query(F.data.startswith("check:"))
async def cb_check(callback: CallbackQuery, state: FSMContext):
    from database import Session
    from utils import update_balance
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
            await callback.answer(TEXT_NO_OWN_JOBS)
            return

        if campaign.owner_id == user_id:
            await callback.answer(TEXT_NO_OWN_JOBS)
            return

        # Проверка: не выполняется ли уже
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
            await callback.answer(TEXT_ALREADY_EXECUTING, show_alert=True)
            return

        try:
            member = await bot.get_chat_member(
                chat_id=campaign.target_chat_id,
                user_id=user_id,
            )
        except (TelegramAPIError, Exception):
            await callback.message.answer(TEXT_TEMP_ERROR)
            return

        is_member = member.status in ("member", "administrator", "creator")

        if not is_member:
            await callback.answer(
                TEXT_SUB_NOT_FOUND,
                show_alert=True,
            )
            return

        # Создаём выполнение
        now = datetime.now(timezone.utc)
        execution = Execution(
            campaign_id=campaign_id,
            user_id=user_id,
            status=ExecutionStatus.APPROVED,
            started_at=now,
            completed_at=now,
            reward=campaign.reward_per_execution,
        )
        session.add(execution)
        await session.flush()

        campaign.completed_count += 1

        # Subscription control для channel/group
        if campaign.category.value in ("channel", "group"):
            import datetime as _dt
            control_expires_at = now + _dt.timedelta(days=settings.subscription_control_days)
            execution.control_expires_at = control_expires_at
            execution.frozen = False

            from models import SubscriptionControl
            control = SubscriptionControl(
                execution_id=execution.id,
                user_id=user_id,
                campaign_id=campaign_id,
                target_chat_id=campaign.target_chat_id,
                reward_amount=campaign.reward_per_execution,
                control_expires_at=control_expires_at,
            )
            session.add(control)

        source_key = f"earn:{campaign_id}:{user_id}:{execution.id}"

        # FIX 2 — source_key включает user_id
        await update_campaign_budget(
            session, campaign_id, "budget_used",
            campaign.reward_per_execution,
            source_key=f"camp_budget_use:{campaign_id}:{user_id}",
        )

        await update_balance(
            session, user_id, campaign.reward_per_execution,
            OperationType.EARNINGS,
            source_key=source_key,
            campaign_id=campaign_id,
            execution_id=execution.id,
        )
        await session.commit()

        # Уведомление о завершении кампании
        await _notify_campaign_complete(bot, campaign)

        await callback.answer(
            TEXT_SUB_CONFIRMED.format(reward=campaign.reward_per_execution),
            show_alert=True,
        )

    except Exception as e:
        await session.rollback()
        try:
            await callback.message.edit_text(f"Ошибка: {e}")
        except Exception:
            pass
    finally:
        await session.close()


# ---------------------------------------------------------------------------
# Back / Navigation handlers
# ---------------------------------------------------------------------------

@router.callback_query(F.data.startswith("promo_back:"))
async def cb_promo_back(callback: CallbackQuery, state: FSMContext):
    from keyboards import get_promotion_categories_keyboard
    cat = callback.data.split(":", 1)[1]
    await state.clear()
    await callback.message.edit_text(
        "Выберите категорию:",
        reply_markup=get_promotion_categories_keyboard(),
    )


@router.callback_query(F.data.startswith("earn_back:"))
async def cb_earn_back(callback: CallbackQuery, state: FSMContext):
    from keyboards import get_earning_categories_keyboard
    cat = callback.data.split(":", 1)[1]
    await state.clear()
    await callback.message.edit_text(
        "Выберите категорию:",
        reply_markup=get_earning_categories_keyboard(),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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
        import logging
        logging.getLogger(__name__).warning(
            f"Ошибка отправки уведомления о завершении кампании {campaign.id}: {exc}"
        )


async def update_campaign_budget(session, campaign_id, field, amount, source_key):
    """Атомарное обновление поля бюджета кампании."""
    from models import BalanceOperation, Campaign
    from sqlalchemy import update

    existing = await session.execute(
        select(BalanceOperation).where(BalanceOperation.source_key == source_key)
    )
    if existing.scalar_one_or_none():
        return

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

        operation = BalanceOperation(
            user_id=0,
            amount=amount,
            source_key=source_key,
            campaign_id=campaign_id,
        )
        session.add(operation)
