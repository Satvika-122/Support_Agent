from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.data.policy_loader import PolicyData, PolicyLoader, PolicyLoaderError, PolicySection


class PolicyLoaderTests(TestCase):
    def test_successful_loading_returns_policy_data(self) -> None:
        with policy_file(_valid_policy()) as path:
            policy_data = PolicyLoader(path).load()

        self.assertIsInstance(policy_data, PolicyData)
        self.assertEqual(policy_data.title, "Trendly - Shipping & Returns Policy")
        self.assertIn("Only source of truth", policy_data.raw_markdown)

    def test_load_reads_policy_file_only_once(self) -> None:
        with policy_file(_valid_policy()) as path:
            loader = PolicyLoader(path)
            with patch.object(loader, "_read_text", wraps=loader._read_text) as read_text:
                first = loader.load()
                second = loader.load()

        self.assertIs(first, second)
        self.assertEqual(read_text.call_count, 1)

    def test_empty_file_is_rejected(self) -> None:
        with policy_file("  \n\n") as path:
            with self.assertRaisesRegex(PolicyLoaderError, "empty"):
                PolicyLoader(path).load()

    def test_content_before_title_is_malformed_markdown(self) -> None:
        markdown = "Policy intro before title\n# Trendly Policy\n## Shipping\nBody"

        with policy_file(markdown) as path:
            with self.assertRaisesRegex(PolicyLoaderError, "content appears before document title"):
                PolicyLoader(path).load()

    def test_document_must_start_with_level_one_title(self) -> None:
        markdown = "## Shipping\nBody"

        with policy_file(markdown) as path:
            with self.assertRaisesRegex(PolicyLoaderError, "level-1 title"):
                PolicyLoader(path).load()

    def test_multiple_level_one_titles_are_rejected(self) -> None:
        markdown = "# Trendly Policy\n## Shipping\nBody\n# Second Title\n## Returns\nBody"

        with policy_file(markdown) as path:
            with self.assertRaisesRegex(PolicyLoaderError, "multiple level-1"):
                PolicyLoader(path).load()

    def test_invalid_heading_hierarchy_is_rejected(self) -> None:
        markdown = "# Trendly Policy\n### Delivery estimates\nBody"

        with policy_file(markdown) as path:
            with self.assertRaisesRegex(PolicyLoaderError, "heading level jumps"):
                PolicyLoader(path).load()

    def test_duplicate_generated_section_ids_are_rejected(self) -> None:
        markdown = "# Trendly Policy\n## Shipping Fees\nBody\n## Shipping Fees\nMore body"

        with policy_file(markdown) as path:
            with self.assertRaisesRegex(PolicyLoaderError, "duplicate section ID"):
                PolicyLoader(path).load()

    def test_heading_hierarchy_is_preserved(self) -> None:
        with policy_file(_valid_policy()) as path:
            policy_data = PolicyLoader(path).load()

        self.assertEqual(len(policy_data.sections), 2)
        shipping = policy_data.sections[0]
        self.assertIsInstance(shipping, PolicySection)
        self.assertEqual(shipping.heading, "1. Shipping")
        self.assertEqual(shipping.level, 2)
        self.assertEqual([child.heading for child in shipping.children], ["1.1 Dispatch times", "1.2 Delivery estimates"])
        self.assertIn("Shipping intro.", shipping.content)
        self.assertIn("Orders placed before 2:00 PM IST", shipping.children[0].content)

    def test_section_metadata_generation_uses_heading_path(self) -> None:
        with policy_file(_valid_policy()) as path:
            policy_data = PolicyLoader(path).load()

        shipping = policy_data.sections[0]
        dispatch = shipping.children[0]

        self.assertEqual(shipping.section_id, "1-shipping")
        self.assertEqual(dispatch.section_id, "1-shipping.1-1-dispatch-times")

    def test_policy_data_is_frozen(self) -> None:
        with policy_file(_valid_policy()) as path:
            policy_data = PolicyLoader(path).load()

        with self.assertRaises(Exception):
            policy_data.title = "Changed"  # type: ignore[misc]

    def test_section_parsing_keeps_ordered_sections(self) -> None:
        with policy_file(_valid_policy()) as path:
            policy_data = PolicyLoader(path).load()

        self.assertEqual([section.heading for section in policy_data.sections], ["1. Shipping", "2. Returns"])


def policy_file(markdown: str):
    class PolicyFileContext:
        def __enter__(self) -> Path:
            self._tmp_dir = TemporaryDirectory()
            path = Path(self._tmp_dir.name) / "trendly_policy.md"
            path.write_text(markdown, encoding="utf-8")
            return path

        def __exit__(self, exc_type, exc_value, traceback) -> None:
            self._tmp_dir.cleanup()

    return PolicyFileContext()


def _valid_policy() -> str:
    return """# Trendly - Shipping & Returns Policy

Only source of truth.

## 1. Shipping
Shipping intro.

### 1.1 Dispatch times
Orders placed before 2:00 PM IST dispatch the same day.

### 1.2 Delivery estimates
Metro cities: 2-4 business days.

## 2. Returns
Returns intro.

### 2.1 Return window
Items may be returned within 30 calendar days.
"""
