import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
from unittest import TestCase
from unittest.mock import patch

from app.data import OrdersLoader, OrdersLoaderError
from app.domain import Customer, Order, OrderStatus


class OrdersLoaderTests(TestCase):
    def test_successful_loading_builds_validated_data_and_indexes(self) -> None:
        with dataset_file(_valid_payload()) as path:
            data = OrdersLoader(path).load()

        self.assertEqual(len(data.customers), 2)
        self.assertEqual(len(data.orders), 3)
        self.assertIsInstance(data.customers[0], Customer)
        self.assertIsInstance(data.orders[0], Order)
        self.assertEqual(data.order_index["TR-1001"].status, OrderStatus.DELIVERED)
        self.assertEqual(data.customer_index["C-100"].name, "Ananya Rao")
        self.assertEqual(
            [order.order_id for order in data.customer_orders_index["C-100"]],
            ["TR-1001", "TR-1002"],
        )

    def test_metadata_fields_are_ignored_before_domain_validation(self) -> None:
        payload = _valid_payload()
        payload["customers"][0]["_note_for_designers"] = "metadata only"
        payload["orders"][0]["_note_for_designers"] = "metadata only"

        with dataset_file(payload) as path:
            data = OrdersLoader(path).load()

        self.assertEqual(data.customers[0].customer_id, "C-100")
        self.assertEqual(data.orders[0].order_id, "TR-1001")

    def test_indexes_are_read_only_mapping_views(self) -> None:
        with dataset_file(_valid_payload()) as path:
            data = OrdersLoader(path).load()

        self.assertIsInstance(data.order_index, MappingProxyType)
        with self.assertRaises(TypeError):
            data.order_index["TR-9999"] = data.orders[0]  # type: ignore[index]

    def test_loader_reads_json_only_once(self) -> None:
        with dataset_file(_valid_payload()) as path:
            loader = OrdersLoader(path)
            with patch.object(loader, "_read_json", wraps=loader._read_json) as read_json:
                first = loader.load()
                second = loader.load()

        self.assertIs(first, second)
        self.assertEqual(read_json.call_count, 1)

    def test_malformed_json_raises_meaningful_error(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "orders.json"
            path.write_text('{"customers": [', encoding="utf-8")

            with self.assertRaisesRegex(OrdersLoaderError, "malformed JSON"):
                OrdersLoader(path).load()

    def test_duplicate_customer_ids_are_rejected(self) -> None:
        payload = _valid_payload()
        payload["customers"].append(copy.deepcopy(payload["customers"][0]))

        with dataset_file(payload) as path:
            with self.assertRaisesRegex(OrdersLoaderError, "duplicate customer ID: C-100"):
                OrdersLoader(path).load()

    def test_duplicate_order_ids_are_rejected(self) -> None:
        payload = _valid_payload()
        payload["orders"].append(copy.deepcopy(payload["orders"][0]))

        with dataset_file(payload) as path:
            with self.assertRaisesRegex(OrdersLoaderError, "duplicate order ID: TR-1001"):
                OrdersLoader(path).load()

    def test_invalid_enum_values_are_rejected(self) -> None:
        payload = _valid_payload()
        payload["orders"][0]["status"] = "returned"

        with dataset_file(payload) as path:
            with self.assertRaisesRegex(OrdersLoaderError, r"orders\[0\].*status"):
                OrdersLoader(path).load()

    def test_invalid_customer_references_are_rejected(self) -> None:
        payload = _valid_payload()
        payload["orders"][0]["customer_id"] = "C-999"

        with dataset_file(payload) as path:
            with self.assertRaisesRegex(OrdersLoaderError, "invalid customer reference"):
                OrdersLoader(path).load()

    def test_invalid_dates_are_rejected(self) -> None:
        payload = _valid_payload()
        payload["orders"][0]["placed_at"] = "not-a-date"

        with dataset_file(payload) as path:
            with self.assertRaisesRegex(OrdersLoaderError, r"orders\[0\].*placed_at"):
                OrdersLoader(path).load()

    def test_invalid_numeric_values_are_rejected(self) -> None:
        payload = _valid_payload()
        payload["orders"][0]["total"] = -1

        with dataset_file(payload) as path:
            with self.assertRaisesRegex(OrdersLoaderError, r"orders\[0\].*total"):
                OrdersLoader(path).load()

    def test_missing_required_fields_are_rejected(self) -> None:
        payload = _valid_payload()
        del payload["orders"][0]["payment_method"]

        with dataset_file(payload) as path:
            with self.assertRaisesRegex(OrdersLoaderError, r"orders\[0\].*payment_method"):
                OrdersLoader(path).load()

    def test_required_top_level_lists_are_validated(self) -> None:
        payload = _valid_payload()
        payload["customers"] = []

        with dataset_file(payload) as path:
            with self.assertRaisesRegex(OrdersLoaderError, "customers.*cannot be empty"):
                OrdersLoader(path).load()


def dataset_file(payload: dict):
    class DatasetContext:
        def __enter__(self) -> Path:
            self._tmp_dir = TemporaryDirectory()
            path = Path(self._tmp_dir.name) / "orders.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            return path

        def __exit__(self, exc_type, exc_value, traceback) -> None:
            self._tmp_dir.cleanup()

    return DatasetContext()


def _valid_payload() -> dict:
    return {
        "_note": "test dataset",
        "customers": [
            {
                "customer_id": "C-100",
                "name": "Ananya Rao",
                "email": "ananya.rao@example.com",
                "phone": "+91-98765-10001",
            },
            {
                "customer_id": "C-101",
                "name": "Marcus Bell",
                "email": "marcus.bell@example.com",
                "phone": "+1-415-555-0102",
            },
        ],
        "orders": [
            {
                "order_id": "TR-1001",
                "customer_id": "C-100",
                "status": "delivered",
                "placed_at": "2026-07-08T16:40:00Z",
                "delivered_at": "2026-07-14T09:20:00Z",
                "expected_delivery": "2026-07-14",
                "carrier": "Delhivery",
                "tracking_number": "DL5520998112",
                "payment_method": "credit_card",
                "shipping_city": "Mumbai",
                "items": [
                    {
                        "sku": "TR-TSH-002",
                        "name": "Everyday Cotton Tee",
                        "category": "apparel",
                        "size": "L",
                        "qty": 2,
                        "price": 899,
                        "final_sale": False,
                    }
                ],
                "total": 1798,
            },
            {
                "order_id": "TR-1002",
                "customer_id": "C-100",
                "status": "partially_shipped",
                "placed_at": "2026-07-22T08:30:00Z",
                "delivered_at": None,
                "expected_delivery": "2026-08-02",
                "carrier": "Delhivery",
                "tracking_number": "DL5521440087",
                "payment_method": "upi",
                "shipping_city": "Bengaluru",
                "items": [
                    {
                        "sku": "TR-JNS-021",
                        "name": "High-Rise Straight Jeans",
                        "category": "apparel",
                        "size": "28",
                        "qty": 1,
                        "price": 2799,
                        "final_sale": False,
                        "shipped": True,
                    },
                    {
                        "sku": "TR-BLT-005",
                        "name": "Woven Leather Belt",
                        "category": "accessories",
                        "size": "M",
                        "qty": 1,
                        "price": 1299,
                        "final_sale": False,
                        "shipped": False,
                        "backorder_eta": "2026-08-09",
                    },
                ],
                "total": 4098,
            },
            {
                "order_id": "TR-1003",
                "customer_id": "C-101",
                "status": "cancelled",
                "placed_at": "2026-07-25T21:05:00Z",
                "delivered_at": None,
                "expected_delivery": None,
                "carrier": None,
                "tracking_number": None,
                "payment_method": "upi",
                "shipping_city": "Bengaluru",
                "items": [
                    {
                        "sku": "TR-SCF-027",
                        "name": "Silk Scarf",
                        "category": "accessories",
                        "size": "FS",
                        "qty": 1,
                        "price": 1799,
                        "final_sale": False,
                    }
                ],
                "total": 1799,
                "cancelled_at": "2026-07-26T06:40:00Z",
                "refund_status": "processed",
            },
        ],
    }

