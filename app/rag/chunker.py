"""Semantic chunk construction from the validated policy hierarchy."""

from __future__ import annotations

from app.data.policy_loader import PolicySection
from app.domain import PolicyChunk
from app.repositories import PolicyRepository


class PolicyChunker:
    """Builds self-contained policy chunks from repository-provided sections."""

    def __init__(self, policy_repository: PolicyRepository) -> None:
        self._policy_repository = policy_repository

    def build_chunks(self) -> tuple[PolicyChunk, ...]:
        """Return one semantic chunk per section with direct policy content."""

        chunks: list[PolicyChunk] = []
        for section in self._policy_repository.get_root_sections():
            self._append_section_chunks(section, (), chunks)
        return tuple(chunks)

    def _append_section_chunks(
        self,
        section: PolicySection,
        parent_headings: tuple[str, ...],
        chunks: list[PolicyChunk],
    ) -> None:
        section_content = section.content.strip()
        if section_content:
            heading_path = " > ".join((*parent_headings, section.heading))
            chunks.append(
                PolicyChunk(
                    chunk_id=f"policy:{section.section_id}",
                    section_id=section.section_id,
                    heading=section.heading,
                    parent_headings=parent_headings,
                    content=f"Section: {heading_path}\n\n{section_content}",
                )
            )

        child_parent_headings = (*parent_headings, section.heading)
        for child in section.children:
            self._append_section_chunks(child, child_parent_headings, chunks)
