"""Load and validate the Trendly policy markdown document.

This module only preserves the source document structure. It does not chunk,
embed, retrieve, search, evaluate policy, or expose repository methods.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class PolicyLoaderError(Exception):
    """Raised when the policy document cannot be loaded or validated."""


class PolicySection(BaseModel):
    """One markdown heading and the content nested directly under it."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    section_id: str = Field(min_length=1)
    heading: str = Field(min_length=1)
    level: int = Field(ge=2, le=6)
    content: str = ""
    children: tuple["PolicySection", ...] = ()

    @field_validator("children", mode="before")
    @classmethod
    def normalize_children(cls, value: object) -> object:
        if isinstance(value, list):
            return tuple(value)
        return value


class PolicyData(BaseModel):
    """Validated policy document with original hierarchy preserved."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    title: str = Field(min_length=1)
    sections: tuple[PolicySection, ...] = Field(min_length=1)
    raw_markdown: str = Field(min_length=1)

    @field_validator("sections", mode="before")
    @classmethod
    def normalize_sections(cls, value: object) -> object:
        if isinstance(value, list):
            return tuple(value)
        return value


class _SectionBuilder:
    def __init__(self, *, section_id: str, heading: str, level: int) -> None:
        self.section_id = section_id
        self.heading = heading
        self.level = level
        self.content_lines: list[str] = []
        self.children: list[_SectionBuilder] = []

    def to_policy_section(self) -> PolicySection:
        return PolicySection(
            section_id=self.section_id,
            heading=self.heading,
            level=self.level,
            content="\n".join(self.content_lines).strip(),
            children=tuple(child.to_policy_section() for child in self.children),
        )


class PolicyLoader:
    """Loads trendly_policy.md exactly once and validates its hierarchy."""

    _heading_pattern = re.compile(r"^(#{1,6})\s+(.+?)\s*$")

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._loaded_data: Optional[PolicyData] = None

    def load(self) -> PolicyData:
        """Read, parse, validate, and preserve the policy document once."""

        if self._loaded_data is not None:
            return self._loaded_data

        raw_markdown = self._read_text()
        self._loaded_data = self._parse_markdown(raw_markdown)
        return self._loaded_data

    def _read_text(self) -> str:
        try:
            raw_markdown = self._path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise PolicyLoaderError(f"policy document not found: {self._path}") from exc

        if not raw_markdown.strip():
            raise PolicyLoaderError("policy document is empty")
        return raw_markdown

    def _parse_markdown(self, raw_markdown: str) -> PolicyData:
        title: Optional[str] = None
        root_sections: list[_SectionBuilder] = []
        stack: list[_SectionBuilder] = []
        seen_section_ids: set[str] = set()

        for line_number, line in enumerate(raw_markdown.splitlines(), start=1):
            heading_match = self._heading_pattern.match(line)
            if heading_match is None:
                if title is None and line.strip():
                    raise PolicyLoaderError(
                        f"malformed markdown at line {line_number}: content appears before document title"
                    )
                if stack:
                    stack[-1].content_lines.append(line)
                continue

            level = len(heading_match.group(1))
            heading = heading_match.group(2).strip()
            if not heading:
                raise PolicyLoaderError(f"malformed markdown at line {line_number}: empty heading")

            if title is None:
                if level != 1:
                    raise PolicyLoaderError(
                        f"invalid heading hierarchy at line {line_number}: document must start with a level-1 title"
                    )
                title = heading
                continue

            if level == 1:
                raise PolicyLoaderError(
                    f"invalid heading hierarchy at line {line_number}: multiple level-1 titles are not allowed"
                )

            previous_level = stack[-1].level if stack else 1
            if level > previous_level + 1:
                raise PolicyLoaderError(
                    f"invalid heading hierarchy at line {line_number}: heading level jumps from {previous_level} to {level}"
                )

            while stack and stack[-1].level >= level:
                stack.pop()

            parent_path = [section.heading for section in stack]
            section_id = _generate_section_id((*parent_path, heading))
            if section_id in seen_section_ids:
                raise PolicyLoaderError(f"duplicate section ID generated: {section_id}")
            seen_section_ids.add(section_id)

            section = _SectionBuilder(section_id=section_id, heading=heading, level=level)
            if stack:
                stack[-1].children.append(section)
            else:
                root_sections.append(section)
            stack.append(section)

        if title is None:
            raise PolicyLoaderError("malformed markdown: missing document title")
        if not root_sections:
            raise PolicyLoaderError("malformed markdown: document must contain at least one policy section")

        try:
            return PolicyData(
                title=title,
                sections=tuple(section.to_policy_section() for section in root_sections),
                raw_markdown=raw_markdown,
            )
        except ValidationError as exc:
            raise PolicyLoaderError(f"invalid policy document structure: {exc}") from exc


def _generate_section_id(headings: tuple[str, ...]) -> str:
    slug_parts = [_slugify(heading) for heading in headings]
    return ".".join(part for part in slug_parts if part)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug
