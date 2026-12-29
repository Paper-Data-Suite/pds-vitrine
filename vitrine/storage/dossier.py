"""B5 registration intent codec and recovery decisions. No filesystem effects."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import PurePosixPath

from vitrine.models.common import require_identifier

from .errors import VitrineStorageValidationError
from .serialization import canonical_json_bytes


def _digest(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _positive(value: int) -> None:
    if type(value) is not int or value < 1:
        raise VitrineStorageValidationError("Expected positive integer.")


@dataclass(frozen=True, slots=True, kw_only=True)
class RegistrationIntent:
    """Private transaction witness. Authority must be checked independently."""

    transaction_id: str
    request_id: str
    evidence_id: str
    revision: int
    expected_state_revision: int
    expected_state_sha256: str
    registration_sha256: str
    media_type: str
    byte_length: int
    sha256: str

    def __post_init__(self) -> None:
        for number in (self.revision, self.expected_state_revision, self.byte_length):
            _positive(number)
        if self.byte_length > 32 * 1024 * 1024 or self.media_type not in (
            "application/pdf",
            "image/png",
            "image/jpeg",
        ):
            raise VitrineStorageValidationError("Unsupported document size or type.")
        require_identifier(self.request_id, "request_id")
        require_identifier(self.evidence_id, "evidence_id")
        for value, length in (
            (self.transaction_id, 32),
            (self.expected_state_sha256, 64),
            (self.registration_sha256, 64),
            (self.sha256, 64),
        ):
            if not isinstance(value, str) or not re.fullmatch(
                "[0-9a-f]{%d}" % length, value
            ):
                raise VitrineStorageValidationError("Invalid transaction or digest.")

    @property
    def custody_token(self) -> str:
        return _digest(["local_evidence", self.evidence_id, self.revision])

    def paths(self, *, desktop: bool) -> dict[str, PurePosixPath]:
        """Relative names only. Never use as a substitute for guarded opens."""
        if type(desktop) is not bool:
            raise VitrineStorageValidationError("Explicit store mode required.")
        root = PurePosixPath("vitrine-v2" if desktop else "vitrine", "dossier")
        return {
            "intent": root / "registrations" / self.transaction_id / "intent.json",
            "receipt": root / "receipts" / (_digest(self.request_id) + ".json"),
            "original": root / "objects" / self.custody_token / "original",
            "stage": root / "staging" / self.transaction_id / "original",
            "hold": root / "quarantine" / self.transaction_id / "hold.json",
        }

    def encode(self) -> bytes:
        return canonical_json_bytes(
            {"schema_version": "2", "kind": "registration_intent", **asdict(self)}
        )

    @classmethod
    def decode(cls, raw: bytes) -> RegistrationIntent:
        if not isinstance(raw, bytes) or len(raw) > 16384:
            raise VitrineStorageValidationError("Invalid intent envelope.")
        try:
            fields = json.loads(raw.decode("utf-8"))
            if not isinstance(fields, dict):
                raise ValueError
            fields.pop("schema_version")
            fields.pop("kind")
            result = cls(**fields)
            if result.encode() != raw:
                raise ValueError
            return result
        except (KeyError, ValueError, TypeError, RecursionError) as exc:
            raise VitrineStorageValidationError(
                "Invalid canonical registration intent."
            ) from exc


class Recovery(Enum):
    CONFLICT = "conflict"
    QUARANTINE = "quarantine"
    REPAIR = "repair"
    RECONCILE = "reconcile"
    VERIFIED = "verified"
    REVALIDATE = "revalidate"


def inspect_registration(
    intent: RegistrationIntent,
    *,
    current_state: tuple[int, str],
    reachable: RegistrationIntent | None,
    receipt: RegistrationIntent | None,
    observed: tuple[int, str] | None,
) -> Recovery:
    """Classify verified observations under lock. Missing means proven absent.

    Callers must propagate inspection errors. No result authorizes a write or read.
    """
    for pair in (current_state, observed):
        if pair is not None:
            _positive(pair[0])
            if not isinstance(pair[1], str) or not re.fullmatch(
                "[a-f0-9]{64}", pair[1]
            ):
                raise VitrineStorageValidationError("Invalid observation.")
    if reachable is not None:
        if reachable != intent or current_state[0] <= intent.expected_state_revision:
            return Recovery.CONFLICT
        if observed != (intent.byte_length, intent.sha256):
            return Recovery.REPAIR
        if receipt is None:
            return Recovery.RECONCILE
        return Recovery.VERIFIED if receipt == intent else Recovery.CONFLICT
    if observed is not None:
        return Recovery.QUARANTINE
    if receipt is not None or current_state != (
        intent.expected_state_revision,
        intent.expected_state_sha256,
    ):
        return Recovery.CONFLICT
    return Recovery.REVALIDATE
