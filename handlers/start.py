# -*- coding: utf-8 -*-
"""
Основной хендлер: /start, главное меню, разделы, покупка Leor.
"""

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from keyboards import (
    get_main_keyboard, get_profile_keyboard,
    get_earning_categories_keyboard, get_promotion_categories_keyboard,
    get_packages_keyboard,
)
from utils import get_balance, get_current_rate, calculate_purchase_cost
from config import settings, get_preset_packages
from states import PurchaseStates
from text_ru import (
    TEXT_START, TEXT_EARN_SECTION, TEXT_PROMO_SECTION, TEXT_CHECKS_STUB,
    TEXT_PROFILE_HEADER, TEXT_PROFILE_NAME, TEXT_PROFILE_BALANCE_LINE,
    TEXT_PROFILE_FULL, TEXT_BUY_HEADER, TEXT_BUY_RATE, TEXT_BUY_SELECT,
    TEXT_BUY_CUSTOM_PROMPT, TEXT_BUY_MIN_ERROR, TEXT_BUY_INVALID_FORMAT,
    TEXT_BUY_TOO_LARGE, TEXT_BUY_CONFIRM, TEXT_BUY_ERROR,
    TEXT_BUY_CONFIRMED, TEXT_BUY_PARAMS, TEXT_BUY_CANCEL,
)

router = Router()


@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        TEXT_START,
        reply_markup=get_main_keyboard(),
    )


@router.message(F.text == "Профиль")
async def msg_profile(message: Message):
    from database import Session
    from sqlalchemy import select
    from models import User

    session = Session()
    try:
        user_id = message.from_user.id
        result = await session.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if user is None:
            user = User(id=user_id, balance=0, frozen_balance=0, reserved_balance=0)
            session.add(user)
            await session.commit()
            await session.refresh(user)

        tg_user = message.from_user
        if tg_user.username:
            name = f"{tg_user.first_name} (@{tg_user.username})"
        else:
            name = tg_user.first_name or str(user_id)

        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Чеки", callback_data="stub_checks")],
        ])

        await message.answer(
            f"Профиль\nИмя Telegram: {name}\nБаланс: {user.balance} L",
            reply_markup=kb,
        )
    finally:
        await session.close()


@router.message(F.text == "Заработок")
async def msg_earnings(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Выберите категорию:",
        reply_markup=get_earning_categories_keyboard(),
    )


@router.message(F.text == "Продвижение")
async def msg_promotion(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Выберите категорию:",
        reply_markup=get_promotion_categories_keyboard(),
    )


@router.message(F.text == "Купить Leor")
async def msg_buy_leor_from_menu(message: Message, state: FSMContext):
    rate = get_current_rate()
    text = (
        f"{TEXT_BUY_HEADER}\n"
        f"{TEXT_BUY_RATE.format(rate=rate)}\n\n"
        f"{TEXT_BUY_SELECT}"
    )
    await message.answer(text, reply_markup=get_packages_keyboard(get_preset_packages()))


@router.callback_query(F.data == "stub_checks")
async def cb_checks(callback: CallbackQuery):
    await callback.answer(TEXT_CHECKS_STUB)


@router.callback_query(F.data == "back_to_categories")
async def cb_back_to_categories(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer(
        "Выберите раздел:",
        reply_markup=get_main_keyboard(),
    )


@router.callback_query(F.data == "buy_leor")
async def cb_buy_leor(callback: CallbackQuery, state: FSMContext):
    rate = get_current_rate()

    text = (
        f"{TEXT_BUY_HEADER}\n"
        f"{TEXT_BUY_RATE.format(rate=rate)}\n\n"
        f"{TEXT_BUY_SELECT}"
    )
    await callback.message.edit_text(text, reply_markup=get_packages_keyboard(get_preset_packages()))


@router.callback_query(F.data == "buy_back")
async def cb_buy_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer(
        "Выберите раздел:",
        reply_markup=get_main_keyboard(),
    )


@router.callback_query(F.data.startswith("buy_pkg:"))
async def cb_select_package(callback: CallbackQuery, state: FSMContext):
    _, leor_str = callback.data.split(":", 1)

    # Валидация — только цифры
    if not leor_str.isdigit():
        await callback.answer(TEXT_BUY_INVALID_FORMAT, show_alert=True)
        return

    try:
        leor_amount = int(leor_str)
    except (ValueError, OverflowError):
        await callback.answer(TEXT_BUY_TOO_LARGE, show_alert=True)
        return

    # Проверка диапазона
    if leor_amount < settings.min_purchase:
        await callback.answer(
            TEXT_BUY_MIN_ERROR.format(min=settings.min_purchase),
            show_alert=True
        )
        return

    rate = get_current_rate()
    calc = calculate_purchase_cost(leor_amount, rate)

    text = TEXT_BUY_PARAMS.format(
        leor=leor_amount,
        rate=rate,
        exact=calc["exact_cost"],
        stars=calc["stars_to_pay"],
        bonus=calc["bonus_leor"],
        total=calc["total_leor_credited"],
    )
    await state.update_data(leor_amount=leor_amount, rate=rate)
    await callback.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=TEXT_BUY_CONFIRM, callback_data="confirm_purchase")],
        ]),
    )


@router.callback_query(F.data == "buy_custom")
async def cb_custom_amount(callback: CallbackQuery, state: FSMContext):
    await state.set_state(PurchaseStates.WAITING_CUSTOM_AMOUNT)
    await callback.answer(
        TEXT_BUY_CUSTOM_PROMPT.format(min=settings.min_purchase)
    )


@router.message(PurchaseStates.WAITING_CUSTOM_AMOUNT)
async def msg_custom_amount(message: Message, state: FSMContext):
    try:
        amount = int(message.text.strip().replace(" ", ""))
    except ValueError:
        await message.answer(TEXT_BUY_INVALID_FORMAT)
        return

    if amount < settings.min_purchase:
        await message.answer(TEXT_BUY_MIN_ERROR.format(min=settings.min_purchase))
        return

    rate = get_current_rate()
    calc = calculate_purchase_cost(amount, rate)

    text = TEXT_BUY_PARAMS.format(
        leor=amount,
        rate=rate,
        exact=calc["exact_cost"],
        stars=calc["stars_to_pay"],
        bonus=calc["bonus_leor"],
        total=calc["total_leor_credited"],
    )
    await state.update_data(leor_amount=amount, rate=rate)
    await message.answer(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=TEXT_BUY_CONFIRM, callback_data="confirm_purchase")],
        ]),
    )


@router.callback_query(F.data == "confirm_purchase")
async def cb_confirm_purchase(callback: CallbackQuery, state: FSMContext):
    from states import PurchaseStates
    from aiogram.types import LabeledPrice
    from database import Session
    from sqlalchemy import select, and_
    from models import StarPayment
    from utils import calculate_purchase_cost
    import uuid

    data = await state.get_data()
    leor_amount = data.get("leor_amount")
    rate = data.get("rate", get_current_rate())

    if leor_amount is None:
        await callback.answer(TEXT_BUY_ERROR)
        return

    # Вычисляем calc для нового заказа
    calc = calculate_purchase_cost(leor_amount, rate)

    # Создаём StarPayment со статусом "pending" ДО выставления счёта (ТЗ §2.3)
    # Сохраняем значения в обычные переменные до закрытия сессии (ТЗ §2)
    session = Session()
    try:
        # Ищем существующий pending-заказ для этого пользователя и суммы
        existing = await session.execute(
            select(StarPayment).where(
                and_(
                    StarPayment.user_id == callback.from_user.id,
                    StarPayment.status == "pending",
                    StarPayment.leor_amount == leor_amount,
                )
            )
        )
        pending = existing.scalar_one_or_none()

        if pending:
            # Повторное нажатие — используем существующий заказ с его параметрами
            # Пересчитываем calc из сохранённых rate_at_purchase и leor_amount
            calc = calculate_purchase_cost(pending.leor_amount, pending.rate_at_purchase)
            # Извлекаем значения ДО закрытия сессии
            payment_id = pending.id
            leor_amount_val = pending.leor_amount
            stars_amount = pending.stars_to_pay
            telegram_payment_id = pending.telegram_payment_id
        else:
            # Новый заказ
            payment_id = str(uuid.uuid4())[:16]
            payment = StarPayment(
                user_id=callback.from_user.id,
                leor_amount=leor_amount,
                rate_at_purchase=rate,
                exact_cost=calc["exact_cost"],
                stars_to_pay=calc["stars_to_pay"],
                bonus_leor=calc["bonus_leor"],
                total_leor_credited=calc["total_leor_credited"],
                telegram_payment_id=payment_id,
                status="pending",
            )
            session.add(payment)
            await session.commit()
            # Извлекаем значения ДО закрытия сессии
            leor_amount_val = leor_amount
            stars_amount = calc["stars_to_pay"]
            telegram_payment_id = payment_id
    except Exception as e:
        await session.rollback()
        await callback.answer(f"Ошибка при создании заказа: {e}")
        return
    finally:
        await session.close()

    # Параметры счёта — используем обычные переменные, а не ORM-объект
    invoice_title = f"Покупка {leor_amount_val:,} Leor"
    invoice_description = f"{calc['total_leor_credited']:,} Leor (включая бонус)"
    # Payload содержит уникальный ID заказа (ТЗ §3)
    invoice_payload = f"buy:{telegram_payment_id}"

    from main import bot
    try:
        await bot.send_invoice(
            chat_id=callback.message.chat.id,
            title=invoice_title,
            description=invoice_description,
            payload=invoice_payload,  # aiogram 3.x: invoice_payload должен быть str
            currency=settings.stars_currency,
            prices=[LabeledPrice(label=invoice_title, amount=stars_amount)],
        )
    except Exception as e:
        # ТЗ §6: ошибка при отправке invoice
        # Заказ уже сохранён в БД — не удаляем его!
        # Он будет использован при повторном нажатии кнопки.
        logger.error(f"Ошибка при отправке invoice: {e}")
        await callback.answer(f"Ошибка при выставлении счёта. Попробуйте ещё раз.")
        # Не меняем состояние пользователя — при повторном нажатии будет найден существующий pending
        return

    await state.set_state(PurchaseStates.CONFIRMING)
    await state.update_data(
        leor_amount=leor_amount_val,
        rate=calc["exact_cost"],  # сохраняем exact_cost, а не rate
        payment_id=payment_id,
        telegram_payment_id=telegram_payment_id,
        stars_amount=stars_amount,
    )
