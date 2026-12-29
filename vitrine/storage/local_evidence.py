"""Private B5 initial registration codec. No v1 registry dispatch."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, replace
from datetime import datetime

from vitrine.models.common import canonical_datetime_text, require_identifier
from vitrine.models.identity import ActorAttribution, ProfileRevisionRef

from .dossier import RegistrationIntent
from .serialization import canonical_json_bytes


@dataclass(frozen=True, slots=True, kw_only=True)
class EvidenceContext:
    portfolio_id: str
    portfolio_subject_id: str
    profile_binding_id: str
    profile_revision: ProfileRevisionRef
    actor: ActorAttribution
    authority_id: str
    authority_revision: int
    recorded_at: datetime
    origin_kind: str

    def body(self, i: RegistrationIntent) -> dict[str, object]:
        for name in (
            "portfolio_id",
            "portfolio_subject_id",
            "profile_binding_id",
            "authority_id",
        ):
            require_identifier(getattr(self, name), name)
        if i.revision != 1 or self.origin_kind not in (
            "paper_scan",
            "supplied_document",
        ):
            raise ValueError("Only initial independent registration is supported.")
        if not isinstance(self.profile_revision, ProfileRevisionRef) or not isinstance(
            self.actor, ActorAttribution
        ):
            raise ValueError("Exact profile and actor required.")
        if type(self.authority_revision) is not int or self.authority_revision < 1:
            raise ValueError("Invalid authority revision.")
        return dict(
            schema_version="2",
            record_type="local_evidence",
            id=i.evidence_id,
            revision=1,
            predecessor_ref=None,
            scope=dict(
                portfolio_id=self.portfolio_id,
                portfolio_subject_id=self.portfolio_subject_id,
                profile_binding_id=self.profile_binding_id,
                profile_revision=asdict(self.profile_revision),
            ),
            actor=asdict(self.actor),
            recorded_at=canonical_datetime_text(self.recorded_at),
            authority_ref=dict(
                kind="authority", id=self.authority_id, revision=self.authority_revision
            ),
            media_type=i.media_type,
            byte_length=i.byte_length,
            sha256=i.sha256,
            origin_kind=self.origin_kind,
            creator_assertion="unknown",
            attributed_subject_ref=dict(
                kind="portfolio_subject", id=self.portfolio_subject_id
            ),
            custody_token=i.custody_token,
            registration_intent_id=i.transaction_id,
            disposition="active",
        )

    def bind(self, i: RegistrationIntent) -> RegistrationIntent:
        digest = hashlib.sha256(canonical_json_bytes([self.body(i)])).hexdigest()
        return replace(i, registration_sha256=digest)
