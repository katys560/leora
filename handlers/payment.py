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
async def pre_checkout(pre_checkout_query: PreCheckoutQuery, state: FSMContext):
    from database import Session
    from sqlalchemy import select, and_
    from models import StarPayment

    # ТЗ §2.3: проверка существования заказа, пользователя, валюты, суммы и статуса
    try:
        session = Session()
        try:
            user_id = pre_checkout_query.from_user.id
            # Проверяем, что существует pending-заказ для этого пользователя
            result = await session.execute(
                select(StarPayment).where(
                    and_(
                        StarPayment.user_id == user_id,
                        StarPayment.status == "pending",
                    )
                )
            )
            pending = result.scalar_one_or_none()
            if not pending:
                await pre_checkout_query.answer("Заказ не найден. Оплачено не будет.", error=True)
                await state.clear()
                return

            # Проверяем валюту
            if pending.stars_to_pay != pre_checkout_query.invoice_info.total_amount:
                await pre_checkout_query.answer("Сумма платежа не соответствует заказу.", error=True)
                await state.clear()
                return

            await pre_checkout_query.answer()
        except Exception as e:
            logger.error(f"pre_checkout validation error: {e}")
            await pre_checkout_query.answer(error=True)
        finally:
            await session.close()
    except Exception:
        await pre_checkout_query.answer(error=True)


@router.message(F.successful_payment)
async def handle_successful_payment(message: TGMessage, state: FSMContext):
    from database import Session
    from sqlalchemy import select, and_
    from models import User, StarPayment
    from models import OperationType
    from utils import update_balance, get_current_rate
    from states import PurchaseStates

    payment_info = message.successful_payment
    user_id = message.from_user.id
    charge_id = payment_info.telegram_payment_charge_id

    # --- 1. Безопасная обработка payload (ТЗ §6.3) ---
    # invoice_payload — уже str в aiogram 3.x
    payload = payment_info.invoice_payload
    if not payload.startswith("buy:"):
        return

    parts = payload.split(":", 2)
    if len(parts) != 3:
        logger.error(f"Invalid payment payload: {payload}")
        return

    try:
        payload_leor_amount = int(parts[1])
    except ValueError:
        logger.error(f"Invalid leor_amount in payload: {payload}")
        return

    try:
        payload_rate = float(parts[2])
    except ValueError:
        payload_rate = get_current_rate()

    # --- 2. Проверка параметров платежа (ТЗ §6.3) ---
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

        # --- 3. Находим pending-заказ пользователя по user_id + leor_amount (ТЗ §2.3 пункт 4) ---
        pending_result = await session.execute(
            select(StarPayment).where(
                and_(
                    StarPayment.user_id == user_id,
                    StarPayment.status == "pending",
                    StarPayment.leor_amount == payload_leor_amount,
                )
            )
        )
        pending_payment = pending_result.scalar_one_or_none()

        if not pending_payment:
            logger.error(f"No pending StarPayment found for user {user_id}, leor_amount {payload_leor_amount}")
            return

        # --- 4. Используем сохранённые параметры заказа, а не payload (ТЗ §2.3 пункт 4) ---
        leor_amount = pending_payment.leor_amount
        rate = pending_payment.rate_at_purchase
        expected_stars = pending_payment.stars_to_pay
        total_leor = pending_payment.total_leor_credited
        bonus_leor = pending_payment.bonus_leor

        # --- 5. Сверяем фактическую сумму Stars с ожидаемой ---
        actual_stars = payment_info.total_amount
        if expected_stars != actual_stars:
            logger.error(
                f"Stars mismatch for payment {pending_payment.id}: "
                f"expected {expected_stars}, got {actual_stars}"
            )
            return

        # Обновляем статус StarPayment — сохраняем charge_id от Telegram
        pending_payment.telegram_charge_id = charge_id
        pending_payment.status = "paid"
        pending_payment.paid_at = message.date
        await session.flush()

        # --- 6. Начисляем LEOR из сохранённых параметров заказа ---
        await update_balance(
            session, user_id, total_leor,
            OperationType.PURCHASE,
            source_key=f"stars:{charge_id}",
            payment_id=pending_payment.id,
        )
        await session.commit()

        # Очистка FSM-состояния (clear_state() не существует в aiogram 3.x)
        await state.clear()
        await state.set_state(None)

        await message.answer(
            TEXT_BUY_CONFIRMED.format(
                total="{:,}".format(total_leor),
                bonus="{:,}".format(bonus_leor),
            )
        )
    except Exception as e:
        await session.rollback()
        await message.answer(
            f"Ошибка при обработке оплаты: {e}. Обратитесь в поддержку."
        )
    finally:
        await session.close()
