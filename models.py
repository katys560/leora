import enum
from datetime import datetime, timezone, timedelta
from sqlalchemy import (
    Column, Integer, String, BigInteger, Float, Boolean, DateTime,
    ForeignKey, Text, Enum as SAEnum, UniqueConstraint, Index,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from database import Base


class CampaignStatus(str, enum.Enum):
    ACTIVE = "Активно"
    PAUSED = "На паузе"
    COMPLETED = "Завершено"


class CampaignCategory(str, enum.Enum):
    CHANNEL = "channel"
    GROUP = "group"
    VIEWS = "views"
    REACTIONS = "reactions"
    BOTS = "bots"
    BOT_TASK = "bot_task"
    BOOST = "boost"


class ExecutionStatus(str, enum.Enum):
    PENDING = "pending"
    WAITING_SCREENSHOT = "waiting_screenshot"
    WAITING_APPROVAL = "waiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    IN_PROGRESS = "in_progress"
    EXPIRED = "expired"


class ReactionType(str, enum.Enum):
    EMOJI = "emoji"
    STICKER = "sticker"
    ANIMATION = "animation"


class OperationType(str, enum.Enum):
    EARNINGS = "earnings"
    PURCHASE = "purchase"
    REFUND = "refund"
    FREEZE = "freeze"
    UNFREEZE = "unfreeze"
    REVOKE = "revoke"
    RESERVE = "reserve"
    UNRESERVE = "unreserve"
    CAMPAIGN_BUDGET_USE = "campaign_budget_use"
    CAMPAIGN_BUDGET_REFUND = "campaign_budget_refund"
    CAMPAIGN_REFUND = "campaign_refund"
    BONUS = "bonus"


class User(Base):
    __tablename__ = "users"

    id = Column(BigInteger, primary_key=True)
    first_name = Column(String, nullable=True)
    username = Column(String, nullable=True)
    balance = Column(Integer, default=0, nullable=False)
    frozen_balance = Column(Integer, default=0, nullable=False)
    reserved_balance = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    campaigns = relationship("Campaign", back_populates="owner", foreign_keys="Campaign.owner_id")
    executions = relationship("Execution", back_populates="user", foreign_keys="Execution.user_id")


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(Integer, primary_key=True)
    owner_id = Column(BigInteger, ForeignKey("users.id"), nullable=False)
    category = Column(SAEnum(CampaignCategory), nullable=False)
    status = Column(SAEnum(CampaignStatus), default=CampaignStatus.ACTIVE, nullable=False)

    target_chat_id = Column(BigInteger, nullable=False)
    target_chat_title = Column(String, nullable=True)
    target_chat_username = Column(String, nullable=True)
    target_message_id = Column(Integer, nullable=True)
    bot_type = Column(String, nullable=True)  # "simple_start" / "task_start"

    reactions = Column(String, nullable=True)
    instruction = Column(Text, nullable=True)

    total_count = Column(Integer, nullable=False)
    completed_count = Column(Integer, default=0, nullable=False)
    reward_per_execution = Column(Integer, nullable=False)
    budget_total = Column(Integer, nullable=False)
    budget_used = Column(Integer, default=0, nullable=False)
    budget_refunded = Column(Integer, default=0, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    owner = relationship("User", back_populates="campaigns", foreign_keys=[owner_id])
    executions = relationship("Execution", back_populates="campaign", foreign_keys="Execution.campaign_id")


class Execution(Base):
    __tablename__ = "executions"

    id = Column(Integer, primary_key=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=False)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False)

    status = Column(SAEnum(ExecutionStatus), default=ExecutionStatus.PENDING, nullable=False)

    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    deadline = Column(DateTime(timezone=True), nullable=True)

    reward = Column(Integer, nullable=True)
    rejection_reason = Column(Text, nullable=True)

    evidence_id = Column(Integer, nullable=True)
    evidence_deadline = Column(DateTime(timezone=True), nullable=True)

    control_expires_at = Column(DateTime(timezone=True), nullable=True)
    frozen = Column(Boolean, default=False, nullable=False)
    recovery_deadline = Column(DateTime(timezone=True), nullable=True)

    campaign = relationship("Campaign", back_populates="executions", foreign_keys=[campaign_id])
    user = relationship("User", back_populates="executions", foreign_keys=[user_id])

    __table_args__ = (
        Index("ix_executions_campaign_status", "campaign_id", "status"),
        Index("ix_executions_user_campaign", "user_id", "campaign_id", unique=True,
              sqlite_where=status == ExecutionStatus.IN_PROGRESS),
        # Защита от race condition: один пользователь не может иметь два IN_PROGRESS для одной кампании
        Index("ix_executions_user_campaign_inprogress", "user_id", "campaign_id", "status",
              unique=True,
              sqlite_where=status == ExecutionStatus.IN_PROGRESS),
    )


class BalanceOperation(Base):
    __tablename__ = "balance_operations"

    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False)
    amount = Column(Integer, nullable=False)
    operation_type = Column(SAEnum(OperationType), nullable=False)

    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=True)
    execution_id = Column(Integer, ForeignKey("executions.id"), nullable=True)
    payment_id = Column(Integer, ForeignKey("star_payments.id"), nullable=True)

    source_key = Column(String(255), unique=True, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_balance_operations_source_key", "source_key", unique=True),
    )


class CheckRecord(Base):
    __tablename__ = "check_records"

    id = Column(Integer, primary_key=True)
    execution_id = Column(Integer, ForeignKey("executions.id"), nullable=False)
    user_id = Column(BigInteger, nullable=False)
    evidence_type = Column(SAEnum("screenshot", "reaction", "boost", native_enum=False), nullable=False)
    message_id = Column(Integer, nullable=False)
    approved_by = Column(BigInteger, nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    rejected_at = Column(DateTime(timezone=True), nullable=True)
    rejection_reason = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class StarPayment(Base):
    __tablename__ = "star_payments"

    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False)
    leor_amount = Column(Integer, nullable=False)
    rate_at_purchase = Column(Float, nullable=False)
    exact_cost = Column(Float, nullable=False)
    stars_to_pay = Column(Integer, nullable=False)
    bonus_leor = Column(Integer, nullable=False)
    total_leor_credited = Column(Integer, nullable=False)

    telegram_payment_id = Column(String(255), nullable=True, unique=True)  # внутренний ID, до выставления счёта
    telegram_charge_id = Column(String(255), nullable=True, unique=True)  # ID от Telegram после оплаты
    status = Column(String, default="pending", nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    paid_at = Column(DateTime(timezone=True), nullable=True)


class PendingPaymentRecovery(Base):
    """Вспомогательная таблица для восстановления платежей, где заказ не найден."""
    __tablename__ = "pending_payment_recovery"

    id = Column(Integer, primary_key=True)
    telegram_charge_id = Column(String(255), nullable=True, unique=True)
    telegram_payment_id = Column(String(255), nullable=True)
    user_id = Column(BigInteger, nullable=False)
    currency = Column(String(10), nullable=False)
    total_amount = Column(Integer, nullable=False)
    invoice_payload = Column(Text, nullable=True)
    status = Column(String, default="pending", nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    recovered_at = Column(DateTime(timezone=True), nullable=True)


class SubscriptionControlStatus(str, enum.Enum):
    ACTIVE = "active"
    FROZEN = "frozen"
    RECOVERED = "recovered"
    REVOKED = "revoked"
    COMPLETED = "completed"


class SubscriptionControl(Base):
    __tablename__ = "subscription_controls"

    id = Column(Integer, primary_key=True)
    execution_id = Column(Integer, ForeignKey("executions.id"), nullable=False)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=False)
    target_chat_id = Column(BigInteger, nullable=False)
    reward_amount = Column(Integer, nullable=False)
    control_expires_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(SAEnum(SubscriptionControlStatus), default=SubscriptionControlStatus.ACTIVE, nullable=False)
    recovery_deadline = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
