from __future__ import annotations

import re
import time
from aiogram import Router, F
from aiogram.types import (
    CallbackQuery, Message,
    ReplyKeyboardMarkup, KeyboardButton,
    KeyboardButtonRequestChat,
    KeyboardButtonRequestUsers,
    ChatShared,
    UserShared,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, and_

from keyboards import (
    get_promotion_categories_keyboard,
    get_campaign_management_keyboard,
)
from config import settings
from states import CreateCampaignStates, EditCampaignStates
from models import ReactionType, CampaignStatus, CampaignCategory, ExecutionStatus
from text_ru import (
    TEXT_CHAT_FETCH_ERROR, TEXT_PROMO_NAME_FILTER, TEXT_INSUFFICIENT_DETAIL,
    TEXT_INSUFFICIENT_FOR_PUBLISH, TEXT_NO_OWN_JOBS, TEXT_TEMP_ERROR_CHECK,
    TEXT_CAMPAIGN_NOT_FOUND, TEXT_EDIT_PARAMS, TEXT_EDIT_ACTION,
    TEXT_EDIT_CANCELLED, TEXT_EDIT_INVALID_ACTION, TEXT_EDIT_COUNT_OR_REWARD,
    TEXT_EDIT_COUNT_CHANGED, TEXT_EDIT_COUNT_CHANGED_DEBIT,
    TEXT_EDIT_COUNT_CHANGED_CREDIT, TEXT_EDIT_COUNT_NO_CHANGE,
    TEXT_EDIT_REWARD_CHANGED, TEXT_CAMPAIGN_PAUSED, TEXT_CAMPAIGN_RESUMED,
    TEXT_CAMPAIGN_DELETED, TEXT_CAMPAIGN_STOPPED_OLD,
)

router = Router()


CHANNEL_REQUEST = KeyboardButtonRequestChat(
    text="Добавить канал из Telegram",
    chat_is_channel=True,
    request_id=1,
)
GROUP_REQUEST = KeyboardButtonRequestChat(
    text="Добавить группу из Telegram",
    chat_is_channel=False,
    request_id=1,
)
BOT_REQUEST = KeyboardButtonRequestUsers(
    text="Добавить бота из Telegram",
    user_is_bot=True,
    request_id=1,
)

CHANNEL_KB = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📢 Выбрать канал", request_chat=CHANNEL_REQUEST)]],
    resize_keyboard=True,
    one_time_keyboard=False,
)
GROUP_KB = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="💬 Выбрать группу", request_chat=GROUP_REQUEST)]],
    resize_keyboard=True,
    one_time_keyboard=False,
)
BOT_KB = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="🤖 Выбрать бота", request_users=BOT_REQUEST)]],
    resize_keyboard=True,
    one_time_keyboard=False,
)

# Быстрые кнопки количества
COUNT_PRESETS = [10, 25, 50, 100]


@router.callback_query(F.data.startswith("promo_cat:"))
async def cb_promo_category(callback: CallbackQuery, state: FSMContext):
    cat = callback.data.split(":", 1)[1]
    await state.set_state(CreateCampaignStates.WAITING_OBJECT)
    await state.update_data(category=cat)

    if cat == "bots":
        kb = InlineKeyboardBuilder()
        kb.button(text="Просто Start", callback_data="promo_bot_type:simple_start")
        kb.button(text="Start + задание", callback_data="promo_bot_type:task_start")
        await callback.message.answer("Выберите тип задания для ботов:", reply_markup=kb.as_markup())
        return

    kb_map = {
        "channel": CHANNEL_KB,
        "group": GROUP_KB,
    }
    msg_map = {
        "channel": "Выберите канал из списка Telegram.",
        "group": "Выберите группу из списка Telegram.",
        "views": "Отправьте ссылку на канал и ID публикации.\nФормат: https://t.me/channel/123",
        "reactions": "Отправьте ссылку на чат и публикацию.\nФормат: https://t.me/chat/123\nЗатем укажите допустимые реакции через запятую.",
        "boost": "Отправьте ссылку на канал или группу для Boost.",
    }

    if cat in kb_map:
        await callback.message.answer(msg_map[cat], reply_markup=kb_map[cat])
    else:
        await callback.message.answer(msg_map[cat])


@router.callback_query(F.data.startswith("promo_bot_type:"))
async def cb_promo_bot_type(callback: CallbackQuery, state: FSMContext):
    _, bot_type = callback.data.split(":", 1)
    await state.update_data(category="bots", bot_type=bot_type)
    await state.set_state(CreateCampaignStates.WAITING_OBJECT)
    await callback.message.answer("Выберите бота из списка Telegram.", reply_markup=BOT_KB)
    await callback.answer()


@router.callback_query(F.data.startswith("promo_back:"))
async def cb_promo_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        "Выберите категорию:",
        reply_markup=get_promotion_categories_keyboard(),
    )


# ─── Объект ────────────────────────────────────────────────────────

@router.message(
    CreateCampaignStates.WAITING_OBJECT,
    F.chat_shared,
)
async def msg_chat_shared(message: Message, state: FSMContext):
    shared = message.chat_shared
    await state.update_data(target_chat_id=shared.chat_id)

    from aiogram.exceptions import TelegramAPIError
    from main import bot
    from database import Session
    from utils import passes_name_filter

    session = Session()
    try:
        chat = await bot.get_chat(chat_id=shared.chat_id)
        title = chat.title or f"#{shared.chat_id}"
        username = chat.username or f"{shared.chat_id}"

        data = await state.get_data()
        category = data.get("category", "")
        if category in ("channel", "group") and not passes_name_filter(title):
            await message.answer("Название не проходит фильтр. Выберите другой чат.")
            await state.set_state(CreateCampaignStates.WAITING_OBJECT)
            return

        await state.update_data(object_name=title, target_chat_id=shared.chat_id, target_chat_username=username)
        await _request_count(message, state)
    except TelegramAPIError as exc:
        desc = exc.description if hasattr(exc, 'description') else str(exc)
        await message.answer(
            f"Не удалось получить информацию о чате: {desc}.\n\n"
            f"Убедитесь, что бот LEORA добавлен в этот канал/группу и является администратором.\n"
            f"Попробуйте выбрать другой объект."
        )
        await state.set_state(CreateCampaignStates.WAITING_OBJECT)
    finally:
        await session.close()


@router.message(
    CreateCampaignStates.WAITING_OBJECT,
    F.user_shared,
)
async def msg_user_shared(message: Message, state: FSMContext):
    shared = message.user_shared
    if shared.user_is_bot:
        await state.update_data(target_chat_id=shared.user_id)
        await state.set_state(CreateCampaignStates.WAITING_OBJECT)

        from main import bot

        try:
            user = await bot.get_user_administrator_bot_info(bot_id=shared.user_id)
            name = user.user.first_name or f"#{shared.user_id}"
            username = user.user.username or f"{shared.user_id}"
            await state.update_data(object_name=name, target_chat_id=shared.user_id, target_chat_username=username)
        except Exception:
            await state.update_data(target_chat_id=shared.user_id, object_name=f"#{shared.user_id}", target_chat_username=f"{shared.user_id}")

        await _request_count(message, state)


@router.message(
    CreateCampaignStates.WAITING_OBJECT,
    F.text.startswith("https://t.me/"),
)
async def msg_link_received(message: Message, state: FSMContext):
    link = message.text.strip()

    match = re.search(r't\.me/([^/\?]+)(?:/(\d+))?', link)
    if not match:
        await message.answer("Некорректная ссылка. Используйте формат https://t.me/channel/123")
        return

    username = match.group(1)
    msg_id_str = match.group(2)

    await state.update_data(object_username=username)

    if msg_id_str:
        await state.update_data(target_message_id=int(msg_id_str))
    else:
        await state.update_data(target_message_id=None)

    await _request_reward(message, state)


# ─── Шаг 1: Количество (до награды — собираем объект и total_count) ─

async def _request_count(message: Message, state: FSMContext) -> None:
    await state.set_state(CreateCampaignStates.WAITING_REWARD)
    await _request_reward_message(message, state)


async def _request_reward(message: Message, state: FSMContext) -> None:
    """Fallback для link-категорий (views/reactions/boost) — сразу запрашиваем награду."""
    data = await state.get_data()
    if not data.get("reward"):
        await _request_reward_message(message, state)
    else:
        await _request_count_step_from_reward(message, state, data["reward"])


async def _request_reward_message(message: Message, state: FSMContext) -> None:
    from database import Session
    from utils import get_avg_reward, get_available_balance

    data = await state.get_data()
    category = data.get("category", "channel")

    session = Session()
    try:
        user_id = message.from_user.id
        avg_reward = await get_avg_reward(session, category)
        recommended = settings.recommended_rewards.get(category, 0)

        avg_text = f"{avg_reward:,} L" if avg_reward else "Пока нет данных"
        rec_text = f"{recommended:,} L" if recommended else "Не задана"

        text = (
            f"Награда за выполнение\n"
            f"Средняя награда в категории: {avg_text}\n"
            f"Рекомендуемая награда: {rec_text}\n\n"
            f"Введите свою сумму в Leor или нажмите кнопку с рекомендуемой суммой."
        )

        kb_rows: list[list[InlineKeyboardButton]] = []
        if recommended:
            kb_rows.append([
                InlineKeyboardButton(
                    text=f"✓ {recommended:,} L (рекомендуемая)",
                    callback_data=f"rec_reward:{recommended}",
                )
            ])

        await state.set_state(CreateCampaignStates.WAITING_REWARD)
        await state.update_data(category=category)
        await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows) if kb_rows else None)
    finally:
        await session.close()


@router.callback_query(F.data.startswith("rec_reward:"))
async def cb_recommended_reward(callback: CallbackQuery, state: FSMContext):
    _, rec = callback.data.split(":", 1)
    reward = int(rec)
    await _request_count_step_from_reward(callback.message, state, reward)


@router.message(CreateCampaignStates.WAITING_REWARD)
async def msg_reward_input(message: Message, state: FSMContext):
    try:
        reward = int(message.text.strip())
        if reward <= 0:
            await message.answer("Награда должна быть положительным числом.")
            return
    except ValueError:
        await message.answer("Введите корректное число.")
        return

    await state.update_data(reward=reward)
    await _request_count_step_from_reward(message, state, reward)


async def _request_count_step_from_reward(message: Message, state: FSMContext, reward: int) -> None:
    from database import Session
    from utils import get_available_balance

    session = Session()
    try:
        user_id = message.from_user.id
        available = await get_available_balance(session, user_id)
        max_count = available // reward if reward > 0 else 0

        kb_rows: list[list[InlineKeyboardButton]] = []

        presets = []
        for p in COUNT_PRESETS:
            if p <= max_count:
                presets.append(p)

        if presets:
            for i in range(0, len(presets), 2):
                row = [InlineKeyboardButton(text=str(presets[i]), callback_data=f"cnt:{presets[i]}")]
                if i + 1 < len(presets):
                    row.append(InlineKeyboardButton(text=str(presets[i + 1]), callback_data=f"cnt:{presets[i+1]}"))
                kb_rows.append(row)

        if max_count > 0:
            kb_rows.append([InlineKeyboardButton(text="MAX", callback_data=f"cnt:MAX")])

        text = (
            f"Количество выполнений\n"
            f"Доступно максимум: {max_count:,} (при награде {reward} L за выполнение)"
        )

        kb = InlineKeyboardMarkup(inline_keyboard=kb_rows) if kb_rows else None
        await state.set_state(CreateCampaignStates.WAITING_TOTAL_COUNT)
        await state.update_data(max_count=max_count, reward=reward)
        await message.answer(text, reply_markup=kb)
    finally:
        await session.close()


@router.message(CreateCampaignStates.WAITING_TOTAL_COUNT)
async def msg_manual_count(message: Message, state: FSMContext) -> None:
    from database import Session
    from utils import get_available_balance

    try:
        count = int(message.text.strip())
        if count <= 0:
            await message.answer("Количество должно быть положительным числом.")
            return
    except ValueError:
        await message.answer("Введите корректное число.")
        return

    data = await state.get_data()
    max_count = data.get("max_count", 0)
    reward = data.get("reward", 0)

    if count > max_count:
        await message.answer(
            f"Недостаточно средств. Максимум: {max_count:,} выполнений при {reward} L за каждое."
        )
        return

    await state.update_data(total_count=count)
    await _preview_campaign(message, state, data)


@router.callback_query(F.data.startswith("cnt:"))
async def cb_count_selected(callback: CallbackQuery, state: FSMContext):
    _, val = callback.data.split(":", 1)
    data = await state.get_data()
    max_count = data.get("max_count", 0)
    reward = data.get("reward", 0)

    if val == "MAX":
        count = max_count
    else:
        count = int(val)

    if count <= 0:
        await callback.answer("Недостаточно средств для этого количества.", show_alert=True)
        return

    if count > max_count:
        await callback.answer(
            f"Максимум: {max_count:,}. Введите другое значение.",
            show_alert=True,
        )
        return

    await state.update_data(total_count=count)
    await _preview_campaign(callback.message, state, data)


# ─── Шаг 4: Предпросмотр ───────────────────────────────────────────

async def _preview_campaign(message: Message, state: FSMContext, data: dict | None = None) -> None:
    from database import Session
    from utils import get_available_balance
    from models import User

    if data is None:
        data = await state.get_data()

    category = data.get("category", "")
    obj_name = data.get("object_name", "")
    total_count = data.get("total_count", 0)
    reward = data.get("reward", 0)

    session = Session()
    try:
        user_id = message.from_user.id
        available = await get_available_balance(session, user_id)
        budget = total_count * reward

        if available < budget:
            await message.edit_text(
                f"Недостаточно средств. Нужно: {budget:,} Leor. "
                f"На балансе: {available:,} Leor. "
                f"Не хватает: {budget - available:,} Leor."
            )
            return

        # Инструкция для ботов (Start + задание)
        instruction = data.get("instruction", "")
        if category == "bots" and data.get("bot_type") == "task_start" and not instruction:
            await state.set_state(CreateCampaignStates.WAITING_INSTRUCTION)
            await message.edit_text(
                "Введите инструкцию для исполнителя (что нужно сделать):\n"
                "После отправки инструкция будет добавлена к заданию."
            )
            return

        display_category = category
        if category == "bots" and data.get("bot_type") == "task_start":
            display_category = "bots / Start + задание"

        text = (
            f"Создание задания\n"
            f"Категория: {display_category}\n"
            f"Объект: {obj_name}\n"
            f"Количество выполнений: {total_count:,}\n"
            f"Награда за выполнение: {reward} L\n"
            f"Общий бюджет: {budget:,} L\n\n"
            f"[ Опубликовать ]"
        )
        await state.set_state(CreateCampaignStates.WAITING_CONFIRMATION)
        await state.update_data(budget=budget)
        await message.edit_text(
            text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Опубликовать", callback_data="publish_campaign")],
                [InlineKeyboardButton(text="Изменить параметры", callback_data="edit_params")],
            ]),
        )
    finally:
        await session.close()


@router.message(CreateCampaignStates.WAITING_INSTRUCTION)
async def msg_instruction(message: Message, state: FSMContext):
    instruction = message.text.strip()
    if not instruction:
        await message.answer("Инструкция не может быть пустой.")
        return

    await state.update_data(instruction=instruction)

    data = await state.get_data()
    total_count = data.get("total_count", 0)
    reward = data.get("reward", 0)
    budget = data.get("budget", total_count * reward)

    text = (
        f"Создание задания\n"
        f"Категория: bots / Start + задание\n"
        f"Объект: {data.get('object_name', '')}\n"
        f"Инструкция: {instruction[:50]}{'...' if len(instruction) > 50 else ''}\n"
        f"Количество выполнений: {total_count:,}\n"
        f"Награда за выполнение: {reward} L\n"
        f"Общий бюджет: {budget:,} L\n\n"
        f"[ Опубликовать ]"
    )
    await state.set_state(CreateCampaignStates.WAITING_CONFIRMATION)
    await state.update_data(budget=budget)
    await message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Опубликовать", callback_data="publish_campaign")],
            [InlineKeyboardButton(text="Изменить параметры", callback_data="edit_params")],
        ]),
    )


# ─── Публикация ────────────────────────────────────────────────────

@router.callback_query(F.data == "publish_campaign")
async def cb_publish(callback: CallbackQuery, state: FSMContext):
    from database import Session
    from models import Campaign, User, CampaignStatus, CampaignCategory
    from utils import get_available_balance, update_balance, OperationType, passes_name_filter
    from aiogram.exceptions import TelegramAPIError
    from main import bot

    data = await state.get_data()
    category = data.get("category", "")
    obj_name = data.get("object_name", "")
    total_count = data.get("total_count", 0)
    reward = data.get("reward", 0)
    budget = data.get("budget", total_count * reward)
    target_chat_id = data.get("target_chat_id")
    reactions = data.get("reactions")
    instruction = data.get("instruction")
    bot_type = data.get("bot_type", "")
    target_message_id = data.get("target_message_id")
    target_chat_username = data.get("target_chat_username")

    # Build proper username link for object display
    if target_chat_username:
        display_obj = target_chat_username
    else:
        display_obj = obj_name

    session = Session()
    try:
        user_id = callback.from_user.id

        result = await session.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if user is None:
            user = User(id=user_id, balance=0, frozen_balance=0, reserved_balance=0)
            session.add(user)
            await session.commit()
            await session.refresh(user)

        available = await get_available_balance(session, user_id)
        if available < budget:
            await callback.message.edit_text(
                f"Недостаточно средств. Нужно: {budget:,} Leor. Доступно: {available:,} Leor."
            )
            return

        if category in ("channel", "group") and not passes_name_filter(display_obj):
            await callback.message.edit_text("Название не проходит фильтр. Выберите другой чат.")
            await state.set_state(CreateCampaignStates.WAITING_OBJECT)
            return

        if not target_chat_id:
            await callback.message.edit_text("Не указан целевой объект. Попробуйте снова.")
            await state.set_state(CreateCampaignStates.WAITING_OBJECT)
            return

        # Verify bot has access and resolve chat info for channel/group
        if category in ("channel", "group"):
            try:
                chat = await bot.get_chat(chat_id=target_chat_id)
                target_chat_id = chat.id
                target_chat_username = chat.username
            except TelegramAPIError:
                await callback.message.edit_text(
                    "Бот не может получить доступ к этому чату. "
                    "Убедитесь, что бот является участником/администратором."
                )
                return

        # Check bot permissions for subscription checks (for channel/group)
        if category in ("channel", "group"):
            try:
                # aiogram 3.x: get_chat_administrators (возвращает list)
                admins = await bot.get_chat_administrators(chat_id=target_chat_id)
                # Проверяем, что бот есть в администраторах
                bot_found = any(a.user.id == bot.id for a in admins)
                if not bot_found:
                    raise TelegramAPIError("Бот не является администратором чата")
            except TelegramAPIError:
                await callback.message.edit_text(
                    "Бот не имеет прав для проверки подписки в этом чате. "
                    "Добавьте бота как администратора."
                )
                return

        cam_cat = CampaignCategory.BOT_TASK if (category == "bots" and bot_type == "task_start") else CampaignCategory(category)

        campaign = Campaign(
            owner_id=user_id,
            category=cam_cat,
            status=CampaignStatus.ACTIVE,
            target_chat_id=target_chat_id,
            target_chat_title=display_obj,
            target_chat_username=target_chat_username,
            target_message_id=target_message_id,
            bot_type=bot_type if bot_type else None,
            reactions=reactions,
            instruction=instruction,
            total_count=total_count,
            completed_count=0,
            reward_per_execution=reward,
            budget_total=budget,
            budget_used=0,
            budget_refunded=0,
        )
        session.add(campaign)
        await session.flush()

        await update_balance(
            session, user_id, budget,
            OperationType.RESERVE,
            source_key=f"reserve:{campaign.id}",
            campaign_id=campaign.id,
        )
        await session.commit()

        await state.clear()
        await callback.message.edit_text(
            f"Кампания #{campaign.id} опубликована! "
            f"Бюджет {budget:,} Leor зарезервирован."
        )
    except Exception as e:
        await session.rollback()
        await callback.message.edit_text(f"Ошибка при публикации: {e}")
    finally:
        await session.close()


@router.callback_query(F.data == "edit_params")
async def cb_edit_params(callback: CallbackQuery, state: FSMContext):
    """Возврат к изменению параметров (перезапуск создания)."""
    # Считаем категорию ДО очистки стейта
    data = await state.get_data()
    category = data.get("category", "channel")

    await state.clear()
    await state.set_state(CreateCampaignStates.WAITING_OBJECT)
    await state.update_data(category=category)

    if category == "bots":
        await callback.message.edit_text("Выберите тип задания для ботов:")
        kb = InlineKeyboardBuilder()
        kb.button(text="Просто Start", callback_data="promo_bot_type:simple_start")
        kb.button(text="Start + задание", callback_data="promo_bot_type:task_start")
        return

    kb_map = {
        "channel": CHANNEL_KB,
        "group": GROUP_KB,
    }
    msg_map = {
        "channel": "Выберите канал из списка Telegram.",
        "group": "Выберите группу из списка Telegram.",
        "views": "Отправьте ссылку на канал и ID публикации.\nФормат: https://t.me/channel/123",
        "reactions": "Отправьте ссылку на чат и публикацию.\nФормат: https://t.me/chat/123",
        "boost": "Отправьте ссылку на канал или группу для Boost.",
    }

    if category in kb_map:
        await callback.message.edit_text(msg_map[category], reply_markup=kb_map[category])
    else:
        await callback.message.edit_text(msg_map.get(category, "Укажите параметры заново."))


# ─── Мои кампании ───────────────────────────────────────────────────

@router.callback_query(F.data == "my_campaigns")
async def cb_my_campaigns(callback: CallbackQuery, state: FSMContext):
    from database import Session
    from models import Campaign

    session = Session()
    try:
        user_id = callback.from_user.id
        result = await session.execute(
            select(Campaign)
            .where(Campaign.owner_id == user_id)
            .order_by(Campaign.id.desc())
        )
        campaigns = result.scalars().all()

        if not campaigns:
            await callback.message.edit_text("У вас нет кампаний.")
            return

        kb_builder = InlineKeyboardBuilder()
        for c in campaigns:
            remaining = c.total_count - c.completed_count
            text = (
                f"{c.category.value}: {c.target_chat_title}\n"
                f"Выполнено: {c.completed_count}/{c.total_count}\n"
                f"Награда: {c.reward_per_execution} L\n"
                f"Осталось: {remaining}\n"
                f"Бюджет: {c.budget_used}/{c.budget_total} L\n"
                f"Статус: {c.status.value}"
            )
            kb_builder.button(text=text, callback_data=f"campaign_manage:{c.id}")
        kb_builder.row([InlineKeyboardButton(text="К категориям", callback_data="promo_back:channel")])

        await callback.message.edit_text(
            "Мои кампании:",
            reply_markup=kb_builder.as_markup(),
        )
    finally:
        await session.close()


# ─── Управление кампанией ──────────────────────────────────────────

@router.callback_query(F.data.startswith("campaign_manage:"))
async def cb_campaign_manage(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    campaign_id = int(parts[1])

    from database import Session
    from models import Campaign, Execution

    session = Session()
    try:
        user_id = callback.from_user.id
        result = await session.execute(
            select(Campaign).where(
                and_(Campaign.id == campaign_id, Campaign.owner_id == user_id)
            )
        )
        campaign = result.scalar_one_or_none()
        if not campaign:
            await callback.answer("Кампания не найдена или у вас нет к ней доступа.")
            return

        exec_result = await session.execute(
            select(Execution).where(Execution.campaign_id == campaign_id)
        )
        has_executions = exec_result.scalar_one_or_none() is not None

        text = (
            f"Кампания #{campaign.id}\n"
            f"Категория: {campaign.category.value}\n"
            f"Объект: {campaign.target_chat_title}\n"
            f"Выполнено: {campaign.completed_count}/{campaign.total_count}\n"
            f"Награда: {campaign.reward_per_execution} L\n"
            f"Бюджет: {campaign.budget_used}/{campaign.budget_total} L\n"
            f"Статус: {campaign.status.value}"
        )
        await callback.message.edit_text(
            text,
            reply_markup=get_campaign_management_keyboard(campaign_id, has_executions, status=campaign.status.value),
        )
    finally:
        await session.close()


@router.callback_query(F.data.startswith("pause_campaign:"))
@router.callback_query(F.data.startswith("delete_campaign:"))
async def cb_campaign_control(callback: CallbackQuery, state: FSMContext):
    from database import Session
    from models import Campaign, CampaignStatus, User, Execution, ExecutionStatus
    from utils import update_balance, OperationType

    session = Session()
    try:
        parts = callback.data.split(":")
        action = parts[0]
        campaign_id = int(parts[1])

        user_id = callback.from_user.id

        result = await session.execute(
            select(Campaign).where(
                and_(
                    Campaign.id == campaign_id,
                    Campaign.owner_id == user_id,
                )
            )
        )
        campaign = result.scalar_one_or_none()
        if not campaign:
            await callback.answer("Кампания не найдена или у вас нет к ней доступа.")
            return

        if action == "pause_campaign":
            if campaign.status == CampaignStatus.ACTIVE:
                campaign.status = CampaignStatus.PAUSED
                await callback.message.edit_text(
                    callback.message.text,
                    reply_markup=get_campaign_management_keyboard(campaign_id, False, status="На паузе"),
                )
                await callback.answer("Кампания поставлена на паузу.")
            elif campaign.status == CampaignStatus.PAUSED:
                campaign.status = CampaignStatus.ACTIVE
                await callback.message.edit_text(
                    callback.message.text,
                    reply_markup=get_campaign_management_keyboard(campaign_id, False, status="Активно"),
                )
                await callback.answer("Кампания продолжена.")
        elif action == "delete_campaign":
            # === Проверка на активные/ожидающие выполнения ===
            active_execs = await session.execute(
                select(Execution).where(
                    and_(
                        Execution.campaign_id == campaign_id,
                        Execution.status.in_([
                            ExecutionStatus.PENDING,
                            ExecutionStatus.IN_PROGRESS,
                            ExecutionStatus.WAITING_SCREENSHOT,
                            ExecutionStatus.WAITING_APPROVAL,
                        ]),
                    )
                )
            )
            if active_execs.scalar_one_or_none():
                await callback.answer(
                    "Нельзя удалить кампанию с активными или ожидающими выполнениями. "
                    "Дождитесь завершения или отклоните их."
                )
                return

            # === ТЗ §4.3: Возврат неиспользованного бюджета ===
            # Считаем уже выплаченные награды (APPROVED executions)
            executed_count = campaign.completed_count
            executed_budget = executed_count * campaign.reward_per_execution

            # Остаток = budget_total - budget_used + budget_refunded
            # Но budget_used уже включает executed_budget, поэтому:
            # фактический неиспользованный = budget_total - (budget_used - budget_refunded)
            used = campaign.budget_used - campaign.budget_refunded
            remaining_budget = campaign.budget_total - used
            if remaining_budget < 0:
                remaining_budget = 0

            if remaining_budget > 0:
                await update_balance(
                    session, user_id, remaining_budget,
                    OperationType.UNRESERVE,
                    source_key=f"unreserve_delete:{campaign_id}",
                    campaign_id=campaign_id,
                )

            # Soft-delete: помечаем все pending executions как expired
            for status in ExecutionStatus:
                await session.execute(
                    update(Execution)
                    .where(
                        and_(
                            Execution.campaign_id == campaign_id,
                            Execution.status.in_([
                                ExecutionStatus.PENDING,
                                ExecutionStatus.IN_PROGRESS,
                                ExecutionStatus.WAITING_SCREENSHOT,
                                ExecutionStatus.WAITING_APPROVAL,
                                ExecutionStatus.APPROVED,
                            ]),
                        )
                    )
                    .values(status=ExecutionStatus.EXPIRED)
                )

            campaign.status = CampaignStatus.COMPLETED
            await callback.message.edit_text(
                f"Кампания удалена. Возвращено {remaining_budget:,} Leor."
            )

        await session.commit()
    except Exception as e:
        await session.rollback()
        await callback.answer(f"Ошибка: {e}")
    finally:
        await session.close()


@router.callback_query(F.data.startswith("edit_campaign:"))
async def cb_edit_campaign(callback: CallbackQuery, state: FSMContext):
    from database import Session
    from models import Campaign, Execution

    session = Session()
    try:
        parts = callback.data.split(":")
        campaign_id = int(parts[1])

        user_id = callback.from_user.id

        result = await session.execute(
            select(Campaign).where(
                and_(
                    Campaign.id == campaign_id,
                    Campaign.owner_id == user_id,
                )
            )
        )
        campaign = result.scalar_one_or_none()
        if not campaign:
            await callback.answer("Кампания не найдена или у вас нет к ней доступа.")
            return

        # Проверяем, есть ли выполнения — если да, редактирование запрещено (ТЗ §4.3)
        exec_result = await session.execute(
            select(Execution).where(Execution.campaign_id == campaign_id)
        )
        has_executions = exec_result.scalar_one_or_none() is not None

        await state.set_state(EditCampaignStates.WAITING_EDIT_ACTION)
        await state.update_data(
            campaign_id=campaign_id,
            edit_nonce=int(time.time()),
            has_executions=has_executions,
        )

        if has_executions:
            # ТЗ §4.3: редактирование после первого выполнения запрещено
            await callback.message.edit_text(
                "Редактирование запрещено: у кампании уже есть выполнения.\n\n"
                "Доступны: Пауза/Продолжить, Удаление."
            )
            await callback.answer()
        else:
            text = "Выберите действие:\n\n1 — Изменить количество\n2 — Изменить награду\n3 — Назад"
            await callback.message.edit_text(text)
            await callback.answer()
    except Exception as e:
        await session.rollback()
        await callback.answer(f"Ошибка: {e}")
    finally:
        await session.close()


@router.message(EditCampaignStates.WAITING_EDIT_ACTION)
async def msg_edit_action(message: Message, state: FSMContext):
    action = message.text.strip()

    if action == "3":
        await state.clear()
        await message.answer("Редактирование отменено.")
        return

    text = "Введите новое значение:"
    if action == "1":
        await state.set_state(EditCampaignStates.WAITING_NEW_COUNT)
    elif action == "2":
        await state.set_state(EditCampaignStates.WAITING_NEW_REWARD)
    else:
        await message.answer("Неизвестное действие.")
        return

    await message.answer(text)


@router.message(EditCampaignStates.WAITING_NEW_COUNT)
async def msg_new_count(message: Message, state: FSMContext):
    from database import Session
    from models import Campaign, Execution, User, ExecutionStatus
    from utils import update_balance, OperationType
    from sqlalchemy import and_

    try:
        new_count = int(message.text.strip())
        if new_count <= 0:
            await message.answer("Количество должно быть положительным числом.")
            return
    except ValueError:
        await message.answer("Введите корректное число.")
        return

    data = await state.get_data()
    campaign_id = data.get("campaign_id")
    user_id = message.from_user.id

    # ТЗ §4.3: редактирование запрещено, если есть выполнения
    if data.get("has_executions"):
        await message.answer("Редактирование запрещено: у кампании уже есть выполнения.")
        await state.clear()
        return

    session = Session()
    try:
        result = await session.execute(
            select(Campaign).where(
                and_(
                    Campaign.id == campaign_id,
                    Campaign.owner_id == user_id,
                )
            )
        )
        campaign = result.scalar_one_or_none()
        if not campaign:
            await message.answer("Кампания не найдена или у вас нет к ней доступа.")
            await state.clear()
            return

        if new_count < campaign.completed_count:
            await message.answer(
                f"Новое количество ({new_count}) меньше уже выполненных ({campaign.completed_count})."
            )
            await state.clear()
            return

        active_execs = await session.execute(
            select(Execution).where(
                and_(
                    Execution.campaign_id == campaign_id,
                    Execution.status.in_([
                        ExecutionStatus.WAITING_APPROVAL,
                        ExecutionStatus.IN_PROGRESS,
                        ExecutionStatus.WAITING_SCREENSHOT,
                    ]),
                )
            )
        )
        if active_execs.scalar_one_or_none():
            await message.answer("Нельзя изменить количество: есть активные выполнения.")
            await state.clear()
            return

        nonce = data.get("edit_nonce", 0)
        budget_diff = (new_count - campaign.total_count) * campaign.reward_per_execution
        if budget_diff > 0:
            await update_balance(
                session, user_id, budget_diff,
                OperationType.RESERVE,
                source_key=f"edit_count_increase:{campaign_id}:{new_count}:{nonce}",
                campaign_id=campaign_id,
            )
        elif budget_diff < 0:
            await update_balance(
                session, user_id, -budget_diff,
                OperationType.UNRESERVE,
                source_key=f"edit_count_decrease:{campaign_id}:{new_count}:{nonce}",
                campaign_id=campaign_id,
            )

        campaign.total_count = new_count
        campaign.budget_total = new_count * campaign.reward_per_execution

        await session.commit()
        await state.clear()
        if budget_diff > 0:
            await message.answer(f"Количество изменено на {new_count}. Списано {budget_diff} Leor.")
        elif budget_diff < 0:
            await message.answer(f"Количество изменено на {new_count}. Возвращено {-budget_diff} Leor.")
        else:
            await message.answer(f"Количество изменено на {new_count}. Бюджет не изменился.")
    except Exception as e:
        await session.rollback()
        await message.answer(f"Ошибка: {e}")
    finally:
        await session.close()


@router.message(EditCampaignStates.WAITING_NEW_REWARD)
async def msg_new_reward(message: Message, state: FSMContext):
    from database import Session
    from models import Campaign, Execution, ExecutionStatus
    from utils import update_balance, OperationType
    from sqlalchemy import and_

    try:
        new_reward = int(message.text.strip())
        if new_reward <= 0:
            await message.answer("Награда должна быть положительным числом.")
            return
    except ValueError:
        await message.answer("Введите корректное число.")
        return

    data = await state.get_data()
    campaign_id = data.get("campaign_id")
    user_id = message.from_user.id

    # ТЗ §4.3: редактирование запрещено, если есть выполнения
    if data.get("has_executions"):
        await message.answer("Редактирование запрещено: у кампании уже есть выполнения.")
        await state.clear()
        return

    session = Session()
    try:
        result = await session.execute(
            select(Campaign).where(
                and_(
                    Campaign.id == campaign_id,
                    Campaign.owner_id == user_id,
                )
            )
        )
        campaign = result.scalar_one_or_none()
        if not campaign:
            await message.answer("Кампания не найдена или у вас нет к ней доступа.")
            await state.clear()
            return

        active_execs = await session.execute(
            select(Execution).where(
                and_(
                    Execution.campaign_id == campaign_id,
                    Execution.status.in_([
                        ExecutionStatus.WAITING_APPROVAL,
                        ExecutionStatus.IN_PROGRESS,
                        ExecutionStatus.WAITING_SCREENSHOT,
                    ]),
                )
            )
        )
        if active_execs.scalar_one_or_none():
            await message.answer("Нельзя изменить награду: есть активные выполнения.")
            await state.clear()
            return

        nonce = data.get("edit_nonce", 0)
        remaining_slots = campaign.total_count - campaign.completed_count
        budget_diff = (new_reward - campaign.reward_per_execution) * remaining_slots
        if budget_diff > 0:
            await update_balance(
                session, user_id, budget_diff,
                OperationType.RESERVE,
                source_key=f"edit_reward_increase:{campaign_id}:{new_reward}:{nonce}",
                campaign_id=campaign_id,
            )
        elif budget_diff < 0:
            await update_balance(
                session, user_id, -budget_diff,
                OperationType.UNRESERVE,
                source_key=f"edit_reward_decrease:{campaign_id}:{new_reward}:{nonce}",
                campaign_id=campaign_id,
            )

        campaign.reward_per_execution = new_reward
        campaign.budget_total = campaign.total_count * new_reward

        await session.commit()
        await state.clear()
        await message.answer(f"Награда изменена на {new_reward} L.")
    except Exception as e:
        await session.rollback()
        await message.answer(f"Ошибка: {e}")
    finally:
        await session.close()
