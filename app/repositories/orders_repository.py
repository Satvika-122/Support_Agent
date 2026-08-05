"""Read-only repository for querying validated Trendly orders data."""

from __future__ import annotations

from app.data import OrdersData
from app.domain import Customer, Order


class OrdersRepositoryError(Exception):
    """Base exception for orders repository failures."""


class OrderNotFound(OrdersRepositoryError):
    """Raised when an order ID is not present in validated data."""


class CustomerNotFound(OrdersRepositoryError):
    """Raised when a customer ID is not present in validated data."""


class OwnershipMismatch(OrdersRepositoryError):
    """Raised when an order does not belong to the provided customer."""


class OrdersRepository:
    """Query interface over already validated orders data."""

    __slots__ = ("_orders_data", "_initialized")

    def __init__(self, orders_data: OrdersData) -> None:
        object.__setattr__(self, "_orders_data", orders_data)
        object.__setattr__(self, "_initialized", True)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_initialized", False):
            raise AttributeError("OrdersRepository is read-only")
        object.__setattr__(self, name, value)

    def get_order(self, order_id: str) -> Order:
        """Return the order for an ID, or raise OrderNotFound."""

        try:
            return self._orders_data.order_index[order_id]
        except KeyError as exc:
            raise OrderNotFound(f"order not found: {order_id}") from exc

    def get_customer(self, customer_id: str) -> Customer:
        """Return the customer for an ID, or raise CustomerNotFound."""

        try:
            return self._orders_data.customer_index[customer_id]
        except KeyError as exc:
            raise CustomerNotFound(f"customer not found: {customer_id}") from exc

    def get_orders_for_customer(self, customer_id: str) -> tuple[Order, ...]:
        """Return all orders for a known customer."""

        if customer_id not in self._orders_data.customer_index:
            raise CustomerNotFound(f"customer not found: {customer_id}")
        return self._orders_data.customer_orders_index[customer_id]

    def order_exists(self, order_id: str) -> bool:
        """Return whether an order ID exists."""

        return order_id in self._orders_data.order_index

    def customer_exists(self, customer_id: str) -> bool:
        """Return whether a customer ID exists."""

        return customer_id in self._orders_data.customer_index

    def validate_order_ownership(self, order_id: str, customer_id: str) -> Order:
        """Return an order only when it belongs to the provided customer."""

        order = self.get_order(order_id)
        self.get_customer(customer_id)
        if order.customer_id != customer_id:
            raise OwnershipMismatch(
                f"order {order_id} belongs to customer {order.customer_id}, not {customer_id}"
            )
        return order
