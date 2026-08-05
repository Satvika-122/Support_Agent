from unittest import TestCase

from app.data.policy_loader import PolicyData, PolicySection
from app.repositories.policy_repository import (
    AmbiguousPolicyHeading,
    InvalidPolicyHeading,
    InvalidSectionId,
    PolicyRepository,
    PolicySectionNotFound,
)


class PolicyRepositoryTests(TestCase):
    def setUp(self) -> None:
        self.policy_data = _policy_data()
        self.repository = PolicyRepository(self.policy_data)

    def test_get_document_returns_validated_policy_data(self) -> None:
        document = self.repository.get_document()

        self.assertIs(document, self.policy_data)
        self.assertIsInstance(document, PolicyData)

    def test_get_root_sections_preserves_source_order(self) -> None:
        sections = self.repository.get_root_sections()

        self.assertIsInstance(sections, tuple)
        self.assertEqual([section.heading for section in sections], ["Shipping", "Returns"])
        self.assertTrue(all(isinstance(section, PolicySection) for section in sections))

    def test_get_section_by_heading_returns_unique_match(self) -> None:
        section = self.repository.get_section_by_heading("Dispatch times")

        self.assertIsInstance(section, PolicySection)
        self.assertEqual(section.section_id, "shipping.dispatch-times")

    def test_get_section_by_heading_rejects_unknown_heading(self) -> None:
        with self.assertRaisesRegex(PolicySectionNotFound, "not found"):
            self.repository.get_section_by_heading("Unknown")

    def test_get_section_by_heading_rejects_invalid_heading(self) -> None:
        for heading in ("", "   ", 1):
            with self.subTest(heading=heading):
                with self.assertRaises(InvalidPolicyHeading):
                    self.repository.get_section_by_heading(heading)  # type: ignore[arg-type]

    def test_get_section_by_heading_rejects_ambiguous_heading(self) -> None:
        repository = PolicyRepository(_policy_data_with_duplicate_heading())

        with self.assertRaisesRegex(AmbiguousPolicyHeading, "multiple"):
            repository.get_section_by_heading("Details")

    def test_get_section_by_id_returns_section_in_constant_time_index(self) -> None:
        section = self.repository.get_section_by_id("returns.return-window")

        self.assertIsInstance(section, PolicySection)
        self.assertEqual(section.heading, "Return window")

    def test_get_section_by_id_rejects_unknown_id(self) -> None:
        with self.assertRaisesRegex(PolicySectionNotFound, "not found"):
            self.repository.get_section_by_id("unknown")

    def test_get_section_by_id_rejects_invalid_id(self) -> None:
        for section_id in ("", "   ", 1):
            with self.subTest(section_id=section_id):
                with self.assertRaises(InvalidSectionId):
                    self.repository.get_section_by_id(section_id)  # type: ignore[arg-type]

    def test_list_sections_returns_depth_first_source_order(self) -> None:
        sections = self.repository.list_sections()

        self.assertIsInstance(sections, tuple)
        self.assertEqual(
            [section.section_id for section in sections],
            ["shipping", "shipping.dispatch-times", "returns", "returns.return-window"],
        )
        self.assertTrue(all(isinstance(section, PolicySection) for section in sections))

    def test_section_exists_uses_section_id_index(self) -> None:
        self.assertTrue(self.repository.section_exists("shipping"))
        self.assertFalse(self.repository.section_exists("missing"))

    def test_section_exists_rejects_invalid_id(self) -> None:
        with self.assertRaises(InvalidSectionId):
            self.repository.section_exists("")

    def test_repository_is_immutable(self) -> None:
        with self.assertRaisesRegex(AttributeError, "read-only"):
            self.repository._sections = ()  # type: ignore[misc]

    def test_repository_does_not_mutate_policy_data(self) -> None:
        original_dump = self.policy_data.model_dump(mode="json")

        self.repository.get_document()
        self.repository.get_root_sections()
        self.repository.get_section_by_heading("Shipping")
        self.repository.get_section_by_id("returns")
        self.repository.list_sections()
        self.repository.section_exists("shipping.dispatch-times")

        self.assertEqual(self.policy_data.model_dump(mode="json"), original_dump)

    def test_constructor_requires_policy_data(self) -> None:
        with self.assertRaisesRegex(TypeError, "PolicyData"):
            PolicyRepository("not-policy-data")  # type: ignore[arg-type]


def _policy_data() -> PolicyData:
    return PolicyData(
        title="Trendly Policy",
        raw_markdown="# Trendly Policy",
        sections=(
            PolicySection(
                section_id="shipping",
                heading="Shipping",
                level=2,
                content="Shipping policy.",
                children=(
                    PolicySection(
                        section_id="shipping.dispatch-times",
                        heading="Dispatch times",
                        level=3,
                        content="Dispatch policy.",
                    ),
                ),
            ),
            PolicySection(
                section_id="returns",
                heading="Returns",
                level=2,
                content="Returns policy.",
                children=(
                    PolicySection(
                        section_id="returns.return-window",
                        heading="Return window",
                        level=3,
                        content="Return window policy.",
                    ),
                ),
            ),
        ),
    )


def _policy_data_with_duplicate_heading() -> PolicyData:
    return PolicyData(
        title="Trendly Policy",
        raw_markdown="# Trendly Policy",
        sections=(
            PolicySection(
                section_id="shipping",
                heading="Shipping",
                level=2,
                children=(
                    PolicySection(
                        section_id="shipping.details",
                        heading="Details",
                        level=3,
                    ),
                ),
            ),
            PolicySection(
                section_id="returns",
                heading="Returns",
                level=2,
                children=(
                    PolicySection(
                        section_id="returns.details",
                        heading="Details",
                        level=3,
                    ),
                ),
            ),
        ),
    )
