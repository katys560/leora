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

    # ТЗ §4: проверка по telegram_payment_id из payload
    try:
        session = Session()
        try:
            payload = pre_checkout_query.invoice_payload
            if not payload.startswith("buy:"):
                await pre_checkout_query.answer(ok=False, error_message="Неверный формат заказа.")
                return

            telegram_payment_id = payload.split(":", 1)[1]
            if not telegram_payment_id:
                await pre_checkout_query.answer(ok=False, error_message="Неверный формат заказа.")
                return

            # Ищем ровно один pending-заказ по telegram_payment_id
            result = await session.execute(
                select(StarPayment).where(
                    and_(
                        StarPayment.telegram_payment_id == telegram_payment_id,
                        StarPayment.status == "pending",
                    )
                )
            )
            pending_payment = result.scalar_one_or_none()

            if not pending_payment:
                await pre_checkout_query.answer(ok=False, error_message="Заказ не найден или уже оплачен.")
                return

            # 1. Проверяем принадлежность
            if pending_payment.user_id != pre_checkout_query.from_user.id:
                await pre_checkout_query.answer(ok=False, error_message="Заказ не принадлежит вам.")
                return

            # 2. Проверяем валюту
            if pre_checkout_query.currency != "XTR":
                await pre_checkout_query.answer(ok=False, error_message="Неверная валюта.")
                return

            # 3. Сравниваем сумму
            if pending_payment.stars_to_pay != pre_checkout_query.total_amount:
                await pre_checkout_query.answer(ok=False, error_message="Сумма не соответствует заказу.")
                return

            # Всё ОК
            await pre_checkout_query.answer(ok=True)
        except Exception as e:
            logger.error(f"pre_checkout error: {e}")
            await pre_checkout_query.answer(ok=False, error_message="Внутренняя ошибка.")
        finally:
            await session.close()
    except Exception:
        await pre_checkout_query.answer(ok=False, error_message="Ошибка проверки.")


@router.message(F.successful_payment)
async def handle_successful_payment(message: TGMessage, state: FSMContext):
    from database import Session
    from sqlalchemy import select, and_
    from models import User, StarPayment, OperationType
    from utils import update_balance

    payment_info = message.successful_payment
    user_id = message.from_user.id
    charge_id = payment_info.telegram_payment_charge_id

    session = Session()
    try:
        # --- 1. Проверка дубликата charge_id (ТЗ §5) ---
        existing = await session.execute(
            select(StarPayment).where(StarPayment.telegram_charge_id == charge_id)
        )
        if existing.scalar_one_or_none():
            logger.info(f"Duplicate payment charge_id: {charge_id}")
            return

        # --- 2. Получаем telegram_payment_id из payload ---
        payload = payment_info.invoice_payload
        if not payload.startswith("buy:"):
            logger.error(f"Invalid payload prefix: {payload}")
            return

        telegram_payment_id = payload.split(":", 1)[1]
        if not telegram_payment_id:
            logger.error(f"Empty telegram_payment_id in payload: {payload}")
            return

        # --- 3. Ищем pending-заказ по telegram_payment_id (ТЗ §4) ---
        pending_result = await session.execute(
            select(StarPayment).where(
                and_(
                    StarPayment.telegram_payment_id == telegram_payment_id,
                    StarPayment.status == "pending",
                )
            )
        )
        pending_payment = pending_result.scalar_one_or_none()

        if not pending_payment:
            # ТЗ §3: Заказ не найден, но Telegram подтвердил оплату.
            # Сохраняем данные платежа для восстановления (не игнорируем!).
            from models import PendingPaymentRecovery
            recovery = PendingPaymentRecovery(
                telegram_charge_id=charge_id,
                telegram_payment_id=telegram_payment_id,
                user_id=user_id,
                currency=payment_info.currency,
                total_amount=payment_info.total_amount,
                invoice_payload=payload,
                created_at=message.date,
                status="pending",
            )
            session.add(recovery)
            await session.commit()
            logger.warning(
                f"Платёж {charge_id} не найден в заказах. Сохранено для восстановления."
            )
            return

        # --- 4. Проверяем владельца заказа (ТЗ §4) ---
        if pending_payment.user_id != user_id:
            logger.error(f"User {user_id} trying to pay order for user {pending_payment.user_id}")
            return

        # --- 5. Проверяем валюту (ТЗ §4) ---
        if payment_info.currency != "XTR":
            logger.error(f"Invalid currency: {payment_info.currency}, expected XTR")
            return

        # --- 6. Сверяем сумму (ТЗ §4) ---
        if pending_payment.stars_to_pay != payment_info.total_amount:
            logger.error(
                f"Stars mismatch for payment {pending_payment.id}: "
                f"expected {pending_payment.stars_to_pay}, got {payment_info.total_amount}"
            )
            return

        # --- 7. Обновляем StarPayment и начисляем LEOR (ТЗ §4 — атомарность) ---
        pending_payment.telegram_charge_id = charge_id
        pending_payment.status = "paid"
        pending_payment.paid_at = message.date
        await session.flush()

        # Начисляем LEOR из сохранённых параметров заказа
        await update_balance(
            session, user_id, pending_payment.total_leor_credited,
            OperationType.PURCHASE,
            source_key=f"stars:{charge_id}",
            payment_id=pending_payment.id,
        )

        # --- 8. Фиксируем одну транзакцию (ТЗ §4) ---
        await session.commit()

        # --- 9. Очищаем FSM ---
        await state.clear()

        await message.answer(
            TEXT_BUY_CONFIRMED.format(
                total="{:,}".format(pending_payment.total_leor_credited),
                bonus="{:,}".format(pending_payment.bonus_leor),
            )
        )
    except Exception as e:
        await session.rollback()
        await message.answer(
            f"Ошибка при обработке оплаты: {e}. Обратитесь в поддержку."
        )
    finally:
        await session.close()
