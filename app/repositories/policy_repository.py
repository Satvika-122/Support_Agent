"""Read-only repository for querying validated Trendly policy data."""

from __future__ import annotations

from collections.abc import Iterator

from app.data.policy_loader import PolicyData, PolicySection


class PolicyRepositoryError(Exception):
    """Base exception for policy repository failures."""


class PolicySectionNotFound(PolicyRepositoryError):
    """Raised when a policy section cannot be found."""


class InvalidSectionId(PolicyRepositoryError):
    """Raised when a section ID is not a non-empty string."""


class InvalidPolicyHeading(PolicyRepositoryError):
    """Raised when a heading is not a non-empty string."""


class AmbiguousPolicyHeading(PolicyRepositoryError):
    """Raised when a heading identifies more than one policy section."""


class PolicyRepository:
    """Query interface over already parsed and validated policy data."""

    __slots__ = ("_policy_data", "_section_index", "_heading_index", "_sections", "_initialized")

    def __init__(self, policy_data: PolicyData) -> None:
        if not isinstance(policy_data, PolicyData):
            raise TypeError("policy_data must be a PolicyData instance")

        sections = tuple(_walk_sections(policy_data.sections))
        object.__setattr__(self, "_policy_data", policy_data)
        object.__setattr__(self, "_section_index", {section.section_id: section for section in sections})
        object.__setattr__(self, "_heading_index", _build_heading_index(sections))
        object.__setattr__(self, "_sections", sections)
        object.__setattr__(self, "_initialized", True)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_initialized", False):
            raise AttributeError("PolicyRepository is read-only")
        object.__setattr__(self, name, value)

    def get_document(self) -> PolicyData:
        """Return the validated policy document."""

        return self._policy_data

    def get_root_sections(self) -> tuple[PolicySection, ...]:
        """Return top-level policy sections in source order."""

        return self._policy_data.sections

    def get_section_by_heading(self, heading: str) -> PolicySection:
        """Return the uniquely matching section for an exact heading."""

        _validate_heading(heading)
        matches = self._heading_index.get(heading)
        if matches is None:
            raise PolicySectionNotFound(f"policy section not found for heading: {heading}")
        if len(matches) > 1:
            raise AmbiguousPolicyHeading(f"multiple policy sections use heading: {heading}")
        return matches[0]

    def get_section_by_id(self, section_id: str) -> PolicySection:
        """Return the section for an ID, or raise PolicySectionNotFound."""

        _validate_section_id(section_id)
        try:
            return self._section_index[section_id]
        except KeyError as exc:
            raise PolicySectionNotFound(f"policy section not found: {section_id}") from exc

    def list_sections(self) -> tuple[PolicySection, ...]:
        """Return all sections in depth-first source order."""

        return self._sections

    def section_exists(self, section_id: str) -> bool:
        """Return whether a valid section ID exists."""

        _validate_section_id(section_id)
        return section_id in self._section_index


def _walk_sections(sections: tuple[PolicySection, ...]) -> Iterator[PolicySection]:
    for section in sections:
        yield section
        yield from _walk_sections(section.children)


def _build_heading_index(sections: tuple[PolicySection, ...]) -> dict[str, tuple[PolicySection, ...]]:
    heading_index: dict[str, list[PolicySection]] = {}
    for section in sections:
        heading_index.setdefault(section.heading, []).append(section)
    return {heading: tuple(matches) for heading, matches in heading_index.items()}


def _validate_section_id(section_id: str) -> None:
    if not isinstance(section_id, str) or not section_id.strip():
        raise InvalidSectionId("section ID must be a non-empty string")


def _validate_heading(heading: str) -> None:
    if not isinstance(heading, str) or not heading.strip():
        raise InvalidPolicyHeading("heading must be a non-empty string")
