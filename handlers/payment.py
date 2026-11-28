from __future__ import annotations

import logging

from aiogram import Router, F
from aiogram.types import PreCheckoutQuery
from aiogram.types import Message as TGMessage
from aiogram.fsm.context import FSMContext

from states import PurchaseStates
from config import settings
from text_ru import TEXT_BUY_CONFIRMED

logger = logging.getLogger(__name__)

router = Router()


@router.pre_checkout_query(PurchaseStates.CONFIRMING)
async def pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await pre_checkout_query.answer()


@router.message(F.successful_payment)
async def handle_successful_payment(message: TGMessage, state: FSMContext):
    from database import Session
    from sqlalchemy import select
    from models import User, StarPayment
    from models import OperationType
    from utils import update_balance, get_current_rate, calculate_purchase_cost
    from states import PurchaseStates

    payment_info = message.successful_payment
    user_id = message.from_user.id
    charge_id = payment_info.telegram_payment_charge_id

    # --- 1. Безопасная обработка payload (ТЗ §6.3) ---
    # invoice_payload — уже str в aiogram 3.x
    payload = payment_info.invoice_payload
    if not payload.startswith("buy:"):
        return

    # Parse leor_amount and rate from payload: "buy:{leor_amount}:{rate}"
    parts = payload.split(":")
    if len(parts) < 2:
        logger.error(f"Invalid payment payload: {payload}")
        return

    try:
        leor_amount = int(parts[0].replace("buy:", ""))
    except (ValueError, IndexError):
        logger.error(f"Invalid payment payload: {payload}")
        return

    # Extract saved rate from payload; fall back to current rate if missing
    if len(parts) > 2:
        try:
            saved_rate = float(parts[2])
        except (ValueError, IndexError):
            saved_rate = get_current_rate()
    else:
        saved_rate = get_current_rate()

    # --- 2. Проверка параметров платежа (ТЗ §6.3) ---
    # Валюта должна быть XTR
    if payment_info.currency != "XTR":
        logger.error(f"Invalid currency: {payment_info.currency}, expected XTR")
        return

    # Проверка дубликата charge_id ДО начисления
    session = Session()
    try:
        existing = await session.execute(
            select(StarPayment).where(StarPayment.telegram_charge_id == charge_id)
        )
        if existing.scalar_one_or_none():
            logger.info(f"Duplicate payment charge_id: {charge_id}")
            return

        # Use the saved rate from payload, NOT the current rate
        rate = saved_rate
        calc = calculate_purchase_cost(leor_amount, rate)

        # Проверка соответствия суммы Stars (total_amount — в smallest units, для XTR = Stars)
        expected_stars = calc["stars_to_pay"]
        actual_stars = payment_info.total_amount
        if expected_stars != actual_stars:
            logger.error(
                f"Stars mismatch: expected {expected_stars}, got {actual_stars}"
            )
            return

        # Создаём StarPayment и получаем ID через flush (ТЗ §6.4)
        # Сохраняем предвычисленные значения, рассчитанные по курсу из payload
        payment = StarPayment(
            user_id=user_id,
            leor_amount=leor_amount,
            rate_at_purchase=rate,
            exact_cost=calc["exact_cost"],
            stars_to_pay=calc["stars_to_pay"],
            bonus_leor=calc["bonus_leor"],
            total_leor_credited=calc["total_leor_credited"],
            telegram_charge_id=charge_id,
            status="paid",
            paid_at=message.date,
        )
        session.add(payment)
        await session.flush()  # payment.id теперь доступен

        # Начисление LEOR с правильной payment_id
        await update_balance(
            session, user_id, calc["total_leor_credited"],
            OperationType.PURCHASE,
            source_key=f"stars:{charge_id}",
            payment_id=payment.id,
        )
        await session.commit()

        await state.clear_state()
        await state.set_state(None)

        await message.answer(
            TEXT_BUY_CONFIRMED.format(
                total="{:,}".format(calc['total_leor_credited']),
                bonus="{:,}".format(calc['bonus_leor']),
            )
        )
    except Exception as e:
        await session.rollback()
        await message.answer(
            f"Ошибка при обработке оплаты: {e}. Обратитесь в поддержку."
        )
    finally:
        await session.close()
