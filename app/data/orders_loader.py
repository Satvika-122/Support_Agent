"""Load and validate the fixed Trendly orders dataset.

This module is deliberately limited to data loading. It does not provide
repository lookup methods, business decisions, planner behavior, or tool APIs.
"""

from __future__ import annotations

import json
from json import JSONDecodeError
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Optional

from pydantic import ValidationError

from app.domain import Customer, Order


class OrdersLoaderError(Exception):
    """Raised when the orders dataset cannot be loaded or validated."""


class OrdersData:
    """Validated orders dataset and read-only indexes built from it."""

    def __init__(
        self,
        *,
        customers: tuple[Customer, ...],
        orders: tuple[Order, ...],
        order_index: Mapping[str, Order],
        customer_index: Mapping[str, Customer],
        customer_orders_index: Mapping[str, tuple[Order, ...]],
    ) -> None:
        self._customers = customers
        self._orders = orders
        self._order_index = MappingProxyType(dict(order_index))
        self._customer_index = MappingProxyType(dict(customer_index))
        self._customer_orders_index = MappingProxyType(dict(customer_orders_index))

    @property
    def customers(self) -> tuple[Customer, ...]:
        return self._customers

    @property
    def orders(self) -> tuple[Order, ...]:
        return self._orders

    @property
    def order_index(self) -> Mapping[str, Order]:
        return self._order_index

    @property
    def customer_index(self) -> Mapping[str, Customer]:
        return self._customer_index

    @property
    def customer_orders_index(self) -> Mapping[str, tuple[Order, ...]]:
        return self._customer_orders_index


class OrdersLoader:
    """Loads orders.json exactly once and validates dataset integrity."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._loaded_data: Optional[OrdersData] = None

    def load(self) -> OrdersData:
        """Read, parse, validate, and index the dataset once."""

        if self._loaded_data is not None:
            return self._loaded_data

        raw_payload = self._read_json()
        customers_payload = self._required_list(raw_payload, "customers")
        orders_payload = self._required_list(raw_payload, "orders")

        customers = self._parse_customers(customers_payload)
        orders = self._parse_orders(orders_payload)

        customer_index = self._build_customer_index(customers)
        order_index = self._build_order_index(orders)
        customer_orders_index = self._build_customer_orders_index(orders, customer_index)

        self._loaded_data = OrdersData(
            customers=customers,
            orders=orders,
            order_index=order_index,
            customer_index=customer_index,
            customer_orders_index=customer_orders_index,
        )
        return self._loaded_data

    def _read_json(self) -> dict[str, Any]:
        try:
            with self._path.open("r", encoding="utf-8") as dataset_file:
                payload = json.load(dataset_file)
        except FileNotFoundError as exc:
            raise OrdersLoaderError(f"orders dataset not found: {self._path}") from exc
        except JSONDecodeError as exc:
            raise OrdersLoaderError(
                f"malformed JSON in orders dataset at line {exc.lineno}, column {exc.colno}: {exc.msg}"
            ) from exc

        if not isinstance(payload, dict):
            raise OrdersLoaderError("orders dataset root must be a JSON object")
        return payload

    @staticmethod
    def _required_list(payload: dict[str, Any], field_name: str) -> list[Any]:
        value = payload.get(field_name)
        if not isinstance(value, list):
            raise OrdersLoaderError(f"orders dataset field '{field_name}' must be a list")
        if not value:
            raise OrdersLoaderError(f"orders dataset field '{field_name}' cannot be empty")
        return value

    @staticmethod
    def _parse_customers(records: list[Any]) -> tuple[Customer, ...]:
        parsed: list[Customer] = []
        for index, record in enumerate(records):
            try:
                parsed.append(Customer.model_validate(_without_metadata_fields(record)))
            except ValidationError as exc:
                raise OrdersLoaderError(
                    f"malformed customer record at customers[{index}]: {_format_validation_error(exc)}"
                ) from exc
        return tuple(parsed)

    @staticmethod
    def _parse_orders(records: list[Any]) -> tuple[Order, ...]:
        parsed: list[Order] = []
        for index, record in enumerate(records):
            try:
                parsed.append(Order.model_validate(_without_metadata_fields(record)))
            except ValidationError as exc:
                raise OrdersLoaderError(
                    f"malformed order record at orders[{index}]: {_format_validation_error(exc)}"
                ) from exc
        return tuple(parsed)

    @staticmethod
    def _build_customer_index(customers: tuple[Customer, ...]) -> dict[str, Customer]:
        customer_index: dict[str, Customer] = {}
        for customer in customers:
            if customer.customer_id in customer_index:
                raise OrdersLoaderError(f"duplicate customer ID: {customer.customer_id}")
            customer_index[customer.customer_id] = customer
        return customer_index

    @staticmethod
    def _build_order_index(orders: tuple[Order, ...]) -> dict[str, Order]:
        order_index: dict[str, Order] = {}
        for order in orders:
            if order.order_id in order_index:
                raise OrdersLoaderError(f"duplicate order ID: {order.order_id}")
            order_index[order.order_id] = order
        return order_index

    @staticmethod
    def _build_customer_orders_index(
        orders: tuple[Order, ...], customer_index: Mapping[str, Customer]
    ) -> dict[str, tuple[Order, ...]]:
        grouped_orders: dict[str, list[Order]] = {customer_id: [] for customer_id in customer_index}
        for order in orders:
            if order.customer_id not in customer_index:
                raise OrdersLoaderError(
                    f"invalid customer reference: order {order.order_id} references unknown customer {order.customer_id}"
                )
            grouped_orders[order.customer_id].append(order)
        return {customer_id: tuple(customer_orders) for customer_id, customer_orders in grouped_orders.items()}


def _format_validation_error(exc: ValidationError) -> str:
    messages: list[str] = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ())) or "record"
        messages.append(f"{location}: {error.get('msg', 'invalid value')}")
    return "; ".join(messages)


def _without_metadata_fields(record: Any) -> Any:
    if not isinstance(record, dict):
        return record
    return {key: value for key, value in record.items() if not key.startswith("_")}
