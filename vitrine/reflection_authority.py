"""Transient context for policy decisions. Contains no response or prompt text."""

from dataclasses import dataclass

from vitrine.models.common import (
    identifier_tuple,
    require_identifier,
    require_positive_int,
    require_text,
)
from vitrine.models.errors import VitrineModelValidationError


@dataclass(frozen=True, slots=True, kw_only=True)
class ReflectionScope:
    action: str
    prompt_id: str
    prompt_version: str
    subject_link_id: str | None = None
    reflection_id: str | None = None
    reflection_revision: int | None = None
    issuance_id: str | None = None
    evidence_ids: tuple[str, ...] = ()
    confirmation_id: str | None = None
    page_count: int | None = None

    def __post_init__(self) -> None:
        linked = self.action in {
            "issue_paper",
            "confirm_authorship",
            "finalize_paper",
            "record_typed",
            "revise_typed",
        }
        if not linked and self.action not in {"create_direct", "revise_direct"}:
            raise VitrineModelValidationError("Unknown reflection action.")
        revise = self.action in {"revise_typed", "revise_direct"}
        returned = self.action in {"confirm_authorship", "finalize_paper"}
        evidence = identifier_tuple(self.evidence_ids, "evidence_ids")
        object.__setattr__(self, "evidence_ids", evidence)
        if bool(evidence) != returned:
            raise VitrineModelValidationError("Unexpected reflection evidence scope.")
        require_identifier(self.prompt_id, "prompt_id")
        require_text(self.prompt_version, "prompt_version", maximum=128)
        for name, required in (
            ("subject_link_id", linked),
            ("reflection_id", revise),
            ("reflection_revision", revise),
            ("issuance_id", returned),
            ("confirmation_id", self.action == "finalize_paper"),
            ("page_count", self.action == "issue_paper"),
        ):
            value = getattr(self, name)
            if (value is not None) != required:
                raise VitrineModelValidationError(
                    "Inconsistent reflection authority scope."
                )
            if required:
                if name in {"reflection_revision", "page_count"}:
                    require_positive_int(value, name)
                else:
                    require_identifier(value, name)
