from datetime import date, datetime, timezone
from unittest import TestCase

from app.data import OrdersData
from app.domain import Customer, Order, OrderItem, OrderStatus, PaymentMethod
from app.repositories import (
    CustomerNotFound,
    OrderNotFound,
    OrdersRepository,
    OwnershipMismatch,
)


class OrdersRepositoryTests(TestCase):
    def test_get_order_returns_order_domain_model(self) -> None:
        repository = OrdersRepository(_orders_data())

        order = repository.get_order("TR-1001")

        self.assertIsInstance(order, Order)
        self.assertEqual(order.order_id, "TR-1001")

    def test_get_customer_returns_customer_domain_model(self) -> None:
        repository = OrdersRepository(_orders_data())

        customer = repository.get_customer("C-100")

        self.assertIsInstance(customer, Customer)
        self.assertEqual(customer.name, "Ananya Rao")

    def test_get_orders_for_customer_returns_tuple_of_order_models(self) -> None:
        repository = OrdersRepository(_orders_data())

        orders = repository.get_orders_for_customer("C-100")

        self.assertIsInstance(orders, tuple)
        self.assertEqual([order.order_id for order in orders], ["TR-1001", "TR-1002"])
        self.assertTrue(all(isinstance(order, Order) for order in orders))

    def test_order_exists_returns_boolean(self) -> None:
        repository = OrdersRepository(_orders_data())

        self.assertTrue(repository.order_exists("TR-1001"))
        self.assertFalse(repository.order_exists("TR-9999"))

    def test_customer_exists_returns_boolean(self) -> None:
        repository = OrdersRepository(_orders_data())

        self.assertTrue(repository.customer_exists("C-100"))
        self.assertFalse(repository.customer_exists("C-999"))

    def test_validate_order_ownership_returns_owned_order(self) -> None:
        repository = OrdersRepository(_orders_data())

        order = repository.validate_order_ownership("TR-1001", "C-100")

        self.assertEqual(order.order_id, "TR-1001")
        self.assertEqual(order.customer_id, "C-100")

    def test_get_order_raises_for_invalid_order_id(self) -> None:
        repository = OrdersRepository(_orders_data())

        with self.assertRaisesRegex(OrderNotFound, "order not found: TR-9999"):
            repository.get_order("TR-9999")

    def test_get_customer_raises_for_invalid_customer_id(self) -> None:
        repository = OrdersRepository(_orders_data())

        with self.assertRaisesRegex(CustomerNotFound, "customer not found: C-999"):
            repository.get_customer("C-999")

    def test_get_orders_for_customer_raises_for_invalid_customer_id(self) -> None:
        repository = OrdersRepository(_orders_data())

        with self.assertRaisesRegex(CustomerNotFound, "customer not found: C-999"):
            repository.get_orders_for_customer("C-999")

    def test_validate_order_ownership_raises_for_mismatch(self) -> None:
        repository = OrdersRepository(_orders_data())

        with self.assertRaisesRegex(OwnershipMismatch, "TR-1001 belongs to customer C-100"):
            repository.validate_order_ownership("TR-1001", "C-101")

    def test_validate_order_ownership_raises_order_not_found_first(self) -> None:
        repository = OrdersRepository(_orders_data())

        with self.assertRaises(OrderNotFound):
            repository.validate_order_ownership("TR-9999", "C-100")

    def test_validate_order_ownership_raises_customer_not_found(self) -> None:
        repository = OrdersRepository(_orders_data())

        with self.assertRaises(CustomerNotFound):
            repository.validate_order_ownership("TR-1001", "C-999")

    def test_repository_is_immutable(self) -> None:
        repository = OrdersRepository(_orders_data())

        with self.assertRaisesRegex(AttributeError, "read-only"):
            repository.anything = object()  # type: ignore[attr-defined]

    def test_repository_never_mutates_orders_data(self) -> None:
        orders_data = _orders_data()
        original_order_keys = tuple(orders_data.order_index.keys())
        original_customer_keys = tuple(orders_data.customer_index.keys())
        original_customer_orders = orders_data.customer_orders_index["C-100"]
        repository = OrdersRepository(orders_data)

        repository.get_order("TR-1001")
        repository.get_customer("C-100")
        repository.get_orders_for_customer("C-100")
        repository.order_exists("TR-1002")
        repository.customer_exists("C-101")
        repository.validate_order_ownership("TR-1002", "C-100")

        self.assertEqual(tuple(orders_data.order_index.keys()), original_order_keys)
        self.assertEqual(tuple(orders_data.customer_index.keys()), original_customer_keys)
        self.assertIs(orders_data.customer_orders_index["C-100"], original_customer_orders)

    def test_repository_does_not_expose_internal_indexes(self) -> None:
        repository = OrdersRepository(_orders_data())

        self.assertFalse(hasattr(repository, "order_index"))
        self.assertFalse(hasattr(repository, "customer_index"))
        self.assertFalse(hasattr(repository, "customer_orders_index"))


def _orders_data() -> OrdersData:
    customers = (_customer("C-100", "Ananya Rao"), _customer("C-101", "Marcus Bell"))
    order_1 = _order("TR-1001", "C-100", OrderStatus.DELIVERED)
    order_2 = _order("TR-1002", "C-100", OrderStatus.IN_TRANSIT)
    order_3 = _order("TR-1003", "C-101", OrderStatus.CANCELLED)
    orders = (order_1, order_2, order_3)

    return OrdersData(
        customers=customers,
        orders=orders,
        order_index={order.order_id: order for order in orders},
        customer_index={customer.customer_id: customer for customer in customers},
        customer_orders_index={"C-100": (order_1, order_2), "C-101": (order_3,)},
    )


def _customer(customer_id: str, name: str) -> Customer:
    return Customer(
        customer_id=customer_id,
        name=name,
        email=f"{customer_id.lower()}@example.com",
        phone="+91-98765-10001",
    )


def _order(order_id: str, customer_id: str, status: OrderStatus) -> Order:
    return Order(
        order_id=order_id,
        customer_id=customer_id,
        status=status,
        placed_at=datetime(2026, 7, 20, 10, 14, tzinfo=timezone.utc),
        delivered_at=None,
        expected_delivery=date(2026, 7, 31),
        carrier="BlueDart",
        tracking_number="BD8871209341",
        payment_method=PaymentMethod.PREPAID_CARD,
        shipping_city="Bengaluru",
        items=(
            OrderItem(
                sku="TR-DRS-014",
                name="Linen Wrap Dress",
                category="apparel",
                size="M",
                qty=1,
                price=3499,
                final_sale=False,
            ),
        ),
        total=3499,
    )
