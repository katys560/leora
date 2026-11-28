from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone, timedelta

from aiogram import Bot
from sqlalchemy import select, and_

from database import Session
from models import (
    SubscriptionControl, SubscriptionControlStatus,
    Campaign, CampaignStatus, User, Execution, ExecutionStatus,
    OperationType,
)
from utils import update_balance, update_campaign_budget

logger = logging.getLogger(__name__)


async def _check_single_control(ctrl: SubscriptionControl, session, bot: Bot) -> None:
    """Обрабатывает один контроль подписки или буста."""
    from models import Campaign
    now = datetime.now(timezone.utc)

    # Определяем категорию кампании для выбора стратегии проверки
    camp_result = await session.execute(
        select(Campaign).where(Campaign.id == ctrl.campaign_id)
    )
    campaign = camp_result.scalar_one_or_none()
    is_boost = campaign and campaign.category.value == "boost"

    # ===== СЛОЙ 1: ACTIVE (идёт семидневный контроль) =====
    if ctrl.status == SubscriptionControlStatus.ACTIVE:
        if now > ctrl.control_expires_at:
            ctrl.status = SubscriptionControlStatus.COMPLETED
            logger.info(f"Контроль {ctrl.id} завершён (подписан/забустен весь период)")
            return

        try:
            if is_boost:
                # Для бустов: проверяем наличие буста в чате
                boosts = await bot.get_user_chat_boosts(
                    chat_id=ctrl.target_chat_id,
                    user_id=ctrl.user_id,
                )
                is_valid = any(b.booster_user_id == ctrl.user_id for b in boosts.boosts)
            else:
                # Для подписок: проверяем членство в чате
                member = await bot.get_chat_member(
                    chat_id=ctrl.target_chat_id,
                    user_id=ctrl.user_id,
                )
                is_valid = member.status in ("member", "administrator", "creator")
        except Exception as exc:
            logger.warning(f"Ошибка Telegram API при проверке контроля {ctrl.id}: {exc}")
            return

        if not is_valid:
            ctrl.status = SubscriptionControlStatus.FROZEN
            ctrl.recovery_deadline = now + timedelta(hours=24)

            await update_balance(
                session, ctrl.user_id, ctrl.reward_amount,
                OperationType.FREEZE,
                source_key=f"freeze_sub:{ctrl.id}",
            )

            await update_campaign_budget(
                session, ctrl.campaign_id, "budget_used",
                -ctrl.reward_amount,
                source_key=f"camp_budget_freeze:{ctrl.id}",
            )
            await update_campaign_budget(
                session, ctrl.campaign_id, "budget_refunded",
                ctrl.reward_amount,
                source_key=f"camp_budget_refund_freeze:{ctrl.id}",
            )

            try:
                camp_result = await session.execute(
                    select(Campaign).where(Campaign.id == ctrl.campaign_id)
                )
                campaign = camp_result.scalar_one_or_none()
                owner_name = campaign.target_chat_title if campaign else "чата"
                if is_boost:
                    await bot.send_message(
                        chat_id=ctrl.user_id,
                        text=(
                            f"⚠️ Ваш буст для {owner_name} удален.\n"
                            f"Награда {ctrl.reward_amount} Leor заморожена.\n"
                            f"У вас 24 часа на повторный буст."
                        ),
                    )
                else:
                    await bot.send_message(
                        chat_id=ctrl.user_id,
                        text=(
                            f"⚠️ Вы отписались от {owner_name}.\n"
                            f"Награда {ctrl.reward_amount} Leor заморожена.\n"
                            f"У вас 24 часа на повторную подписку."
                        ),
                    )
            except Exception as exc:
                logger.warning(f"Ошибка отправки уведомления пользователю {ctrl.user_id}: {exc}")

            logger.info(f"{'Буст' if is_boost else 'Отписка'} пользователя {ctrl.user_id} от {ctrl.target_chat_id} (ctrl {ctrl.id})")

    # ===== СЛОЙ 2: FROZEN (ожидание восстановления) =====
    elif ctrl.status == SubscriptionControlStatus.FROZEN:
        try:
            if is_boost:
                boosts = await bot.get_user_chat_boosts(
                    chat_id=ctrl.target_chat_id,
                    user_id=ctrl.user_id,
                )
                is_valid = any(b.booster_user_id == ctrl.user_id for b in boosts.boosts)
            else:
                member = await bot.get_chat_member(
                    chat_id=ctrl.target_chat_id,
                    user_id=ctrl.user_id,
                )
                is_valid = member.status in ("member", "administrator", "creator")
        except Exception as exc:
            logger.warning(f"Ошибка Telegram API при проверке frozen контроля {ctrl.id}: {exc}")
            return

        if is_valid:
            ctrl.status = SubscriptionControlStatus.RECOVERED

            await update_balance(
                session, ctrl.user_id, ctrl.reward_amount,
                OperationType.UNFREEZE,
                source_key=f"unfreeze_sub:{ctrl.id}",
            )

            await update_campaign_budget(
                session, ctrl.campaign_id, "budget_used",
                ctrl.reward_amount,
                source_key=f"camp_budget_unfreeze:{ctrl.id}",
            )
            await update_campaign_budget(
                session, ctrl.campaign_id, "budget_refunded",
                -ctrl.reward_amount,
                source_key=f"camp_budget_refund_unfreeze:{ctrl.id}",
            )

            ctrl.control_expires_at = now + timedelta(days=7)

            try:
                if is_boost:
                    await bot.send_message(
                        chat_id=ctrl.user_id,
                        text="✅ Буст восстановлен. Награда разблокирована.\nНовый 7-дневный контроль начат."
                    )
                else:
                    await bot.send_message(
                        chat_id=ctrl.user_id,
                        text="✅ Подписка восстановлена. Награда разблокирована.\nНовый 7-дневный контроль начат."
                    )
            except Exception as exc:
                logger.warning(f"Ошибка отправки уведомления о восстановлении {ctrl.user_id}: {exc}")

            logger.info(f"Восстановление {'буста' if is_boost else 'подписки'} пользователя {ctrl.user_id} (ctrl {ctrl.id})")

        elif now > ctrl.recovery_deadline:
            # REVOKE: balance не уйдёт в минус благодаря func.greatest(0, ...) в utils.py
            await update_balance(
                session, ctrl.user_id, ctrl.reward_amount,
                OperationType.REVOKE,
                source_key=f"revoke_sub:{ctrl.id}",
            )

            ctrl.status = SubscriptionControlStatus.REVOKED

            # === FIX 1: Return the reward to the campaign owner ===
            camp_result = await session.execute(select(Campaign).where(Campaign.id == ctrl.campaign_id))
            campaign = camp_result.scalar_one_or_none()
            if campaign:
                # Refund to campaign owner
                await update_balance(
                    session, campaign.owner_id, ctrl.reward_amount,
                    OperationType.CAMPAIGN_REFUND,
                    source_key=f"revoke_refund_owner:{ctrl.id}",
                    campaign_id=campaign.id,
                )

            try:
                if is_boost:
                    await bot.send_message(
                        chat_id=ctrl.user_id,
                        text="❌ 24 часа на восстановление буста истекли. "
                             f"Награда {ctrl.reward_amount} Leor окончательно отозвана."
                    )
                else:
                    await bot.send_message(
                        chat_id=ctrl.user_id,
                        text="❌ 24 часа на восстановление подписки истекли. "
                             f"Награда {ctrl.reward_amount} Leor окончательно отозвана."
                    )
            except Exception as exc:
                logger.warning(f"Ошибка отправки уведомления об отзыве {ctrl.user_id}: {exc}")

            logger.info(f"Отзыв {'буста' if is_boost else 'подписки'} пользователя {ctrl.user_id} (ctrl {ctrl.id})")


async def _check_expired_evidence(session, bot: Bot) -> int:
    """Проверяет доказательства с истёкшим сроком (12 часов).

    Возвращает количество обработанных истёкших доказательств.
    """
    now = datetime.now(timezone.utc)
    count = 0

    result = await session.execute(
        select(Execution)
        .where(
            and_(
                Execution.status == ExecutionStatus.WAITING_APPROVAL,
                Execution.evidence_deadline != None,
                Execution.evidence_deadline < now,
            )
        )
    )
    executions = result.scalars().all()

    for execution in executions:
        campaign = execution.campaign
        if not campaign:
            continue

        execution.status = ExecutionStatus.EXPIRED

        # Освобождаем бюджет: возвращаем в campaign.budget_used уменьшение
        # и в budget_refunded увеличиваем
        reward = execution.reward or 0
        if reward > 0:
            await update_campaign_budget(
                session, campaign.id, "budget_used",
                -reward,
                source_key=f"camp_expire_unuse:{execution.id}",
            )
            await update_campaign_budget(
                session, campaign.id, "budget_refunded",
                reward,
                source_key=f"camp_expire_refund:{execution.id}",
            )

            # Если кампания удалена — возвращаем заказчику
            if campaign.status == CampaignStatus.COMPLETED:
                # === FIX 3: Use correct remaining budget formula ===
                used = campaign.budget_used - campaign.budget_refunded
                actual_remaining = campaign.budget_total - used

                if actual_remaining < 0:
                    actual_remaining = 0

                if actual_remaining > 0:
                    # Campaign is deleted — refund to owner via UNRESERVE
                    await update_balance(
                        session, campaign.owner_id, actual_remaining,
                        OperationType.UNRESERVE,
                        source_key=f"expire_refund_owner:{execution.id}",
                        campaign_id=campaign.id,
                    )

        try:
            await bot.send_message(
                chat_id=execution.user_id,
                text=(
                    "⏰ Доказательство не было проверено в течение 12 часов. "
                    "Выполнение истекло.\n\n"
                    "Если кампания всё ещё активна и есть доступные места, "
                    "вы можете выполнить задание заново и отправить новое доказательство."
                ),
            )
        except Exception as exc:
            logger.warning(f"Ошибка отправки уведомления об истечении {execution.user_id}: {exc}")

        count += 1
        logger.info(f"Доказательство истекло: execution {execution.id}, campaign {campaign.id}")

    return count


async def check_subscriptions(bot: Bot) -> None:
    """Фоновая проверка подписок и истёкших доказательств."""
    session = Session()
    try:
        now = datetime.now(timezone.utc)

        # 1. Проверка подписок (ACTIVE + FROZEN)
        result = await session.execute(
            select(SubscriptionControl)
            .where(
                SubscriptionControl.status.in_([
                    SubscriptionControlStatus.ACTIVE,
                    SubscriptionControlStatus.FROZEN,
                ])
            )
        )
        controls = result.scalars().all()

        for ctrl in controls:
            try:
                await _check_single_control(ctrl, session, bot)
            except Exception as exc:
                logger.error(f"Ошибка обработки контроля {ctrl.id}: {exc}")
                continue

        # 2. Проверка истёкших доказательств
        expired_count = await _check_expired_evidence(session, bot)
        if expired_count > 0:
            logger.info(f"Обработано {expired_count} истёкших доказательств")

        await session.commit()

    except Exception as exc:
        logger.error(f"Ошибка фоновой проверки: {exc}")
        await session.rollback()
    finally:
        await session.close()


async def run_subscription_checker(bot: Bot) -> None:
    """Запускает фоновую проверку подписок каждые 5 минут."""
    while True:
        try:
            await check_subscriptions(bot)
        except Exception as exc:
            logger.error(f"Критическая ошибка фоновой проверки: {exc}")
        await asyncio.sleep(300)
