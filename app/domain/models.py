"""Core domain models for the Trendly support agent.

These models intentionally contain only stable data shape and structural
invariants. Business decisions such as return eligibility belong in the
business-rules module that will be implemented later.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DomainModel(BaseModel):
    """Base configuration shared by all domain models."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        str_strip_whitespace=True,
    )


class OrderStatus(str, Enum):
    """Known order lifecycle states in the assignment dataset."""

    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    PARTIALLY_SHIPPED = "partially_shipped"
    DELAYED = "delayed"
    LOST_IN_TRANSIT = "lost_in_transit"
    CANCELLED = "cancelled"


class PaymentMethod(str, Enum):
    """Supported original payment methods for Trendly orders."""

    PREPAID_CARD = "prepaid_card"
    CREDIT_CARD = "credit_card"
    UPI = "upi"
    CASH_ON_DELIVERY = "cash_on_delivery"
    STORE_CREDIT = "store_credit"


class Customer(DomainModel):
    """A customer known to Trendly."""

    customer_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    email: str = Field(min_length=3)
    phone: str = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def email_must_have_at_symbol(cls, value: str) -> str:
        if "@" not in value:
            raise ValueError("email must contain '@'")
        return value


class OrderItem(DomainModel):
    """A line item inside a Trendly order."""

    sku: str = Field(min_length=1)
    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    size: str = Field(min_length=1)
    qty: int = Field(gt=0)
    price: int = Field(ge=0)
    final_sale: bool
    shipped: Optional[bool] = None
    backorder_eta: Optional[date] = None

    @field_validator("backorder_eta", mode="before")
    @classmethod
    def parse_backorder_eta(cls, value: Any) -> Any:
        return _parse_date(value)


class Order(DomainModel):
    """A customer order with shipment and payment metadata."""

    order_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    status: OrderStatus
    placed_at: datetime
    delivered_at: Optional[datetime]
    expected_delivery: Optional[date]
    carrier: Optional[str]
    tracking_number: Optional[str]
    payment_method: PaymentMethod
    shipping_city: str = Field(min_length=1)
    items: tuple[OrderItem, ...] = Field(min_length=1)
    total: int = Field(ge=0)
    cancelled_at: Optional[datetime] = None
    refund_status: Optional[str] = None

    @field_validator("items", mode="before")
    @classmethod
    def parse_items(cls, value: Any) -> Any:
        if isinstance(value, list):
            return tuple(value)
        return value

    @field_validator("status", mode="before")
    @classmethod
    def parse_status(cls, value: Any) -> Any:
        return _parse_enum(value, OrderStatus)

    @field_validator("payment_method", mode="before")
    @classmethod
    def parse_payment_method(cls, value: Any) -> Any:
        return _parse_enum(value, PaymentMethod)

    @field_validator("placed_at", "delivered_at", "cancelled_at", mode="before")
    @classmethod
    def parse_datetimes(cls, value: Any) -> Any:
        return _parse_datetime(value)

    @field_validator("expected_delivery", mode="before")
    @classmethod
    def parse_expected_delivery(cls, value: Any) -> Any:
        return _parse_date(value)


class EligibilityResult(DomainModel):
    """Deterministic business-rules decision for eligibility workflows."""

    eligible: bool
    decision: Literal["RETURN_ALLOWED", "RETURN_DENIED", "EXCHANGE_ONLY", "ESCALATE"]
    reason: str = Field(min_length=1)
    policy_reference: Optional[str] = None
    requires_human: bool = False


class ToolResult(DomainModel):
    """Consistent result envelope returned by every tool."""

    tool_name: str = Field(min_length=1)
    success: bool
    data: dict[str, Any]
    error: Optional[str] = None


class PolicyChunk(DomainModel):
    """One retrieved chunk from the Trendly policy document."""

    chunk_id: str = Field(min_length=1)
    section_id: str = Field(min_length=1)
    heading: str = Field(min_length=1)
    parent_headings: tuple[str, ...] = ()
    content: str = Field(min_length=1)

    @field_validator("parent_headings", mode="before")
    @classmethod
    def parse_parent_headings(cls, value: Any) -> Any:
        if isinstance(value, list):
            return tuple(value)
        return value

    @field_validator("parent_headings")
    @classmethod
    def parent_headings_must_not_contain_empty_values(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not heading for heading in value):
            raise ValueError("parent headings must not contain empty values")
        return value


class EscalationTicket(DomainModel):
    """A request that must be handed to a human support agent."""

    reason: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    priority: Literal["LOW", "MEDIUM", "HIGH"]


class ConversationState(DomainModel):
    """Shared in-memory conversation shape for current and future stores."""

    session_id: str = Field(min_length=1)
    history: list[dict[str, Any]]
    last_order_id: Optional[str] = None
    last_customer_id: Optional[str] = None
    last_intent: Optional[str] = None


def _parse_enum(value: Any, enum_type: type[Enum]) -> Any:
    if value is None or isinstance(value, enum_type):
        return value
    if isinstance(value, str):
        try:
            return enum_type(value)
        except ValueError:
            return value
    return value


def _parse_date(value: Any) -> Any:
    if value is None or isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return value
    return value


def _parse_datetime(value: Any) -> Any:
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, str):
        normalized_value = value.replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(normalized_value)
        except ValueError:
            return value
    return value
