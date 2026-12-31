"""Private B5 writer participant. No operational custody adapter is installed."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .dossier import RegistrationIntent
from .errors import VitrineStorageConflictError, VitrineStorageIntegrityError
from .serialization import canonical_json_bytes


class Custody(Protocol):
    """Trusted adapter for one workspace and a previously inspected source.

    Implementations must bind the open source handle, media checks, live grants
    and scope to the exact registration. All writes are exclusive and durable.
    An intent without a reachable commit quarantines any published bytes.
    """

    def authorize(self, root: Path, intent: RegistrationIntent, phase: str) -> None: ...
    def persist_intent(self, raw: bytes) -> None: ...
    def publish_staged_no_replace(self) -> None: ...
    def read_original(self, limit: int) -> bytes: ...
    def persist_receipt(self, raw: bytes) -> None: ...


@dataclass(frozen=True, slots=True)
class Registration:
    intent: RegistrationIntent
    custody: Custody
    desktop: bool

    def prepare(
        self, root: Path, revision: int, digest: str | None, bodies: list[object]
    ) -> None:
        i = self.intent
        if (revision, digest) != (i.expected_state_revision, i.expected_state_sha256):
            raise VitrineStorageConflictError("Registration state changed.")
        if (
            hashlib.sha256(canonical_json_bytes(bodies)).hexdigest()
            != i.registration_sha256
        ):
            raise VitrineStorageConflictError("Registration batch differs from intent.")
        self.custody.authorize(root, i, "prepare")
        self.custody.persist_intent(i.encode())

    def publish(
        self, root: Path, *, before_publish: Callable[[], None] | None = None
    ) -> None:
        self.custody.authorize(root, self.intent, "publish")
        if before_publish is not None:
            before_publish()
        self.custody.publish_staged_no_replace()
        self.verify()

    def verify(self) -> None:
        payload = self.custody.read_original(self.intent.byte_length + 1)
        if (
            len(payload) != self.intent.byte_length
            or hashlib.sha256(payload).hexdigest() != self.intent.sha256
        ):
            raise VitrineStorageIntegrityError("Owned original differs from intent.")

    def finish(self, revision: int, digest: str) -> None:
        self.verify()
        self.custody.persist_receipt(receipt_bytes(self.intent, revision, digest))


def receipt_bytes(intent: RegistrationIntent, revision: int, digest: str) -> bytes:
    return canonical_json_bytes(
        {
            "schema_version": "2",
            "kind": "registration_receipt",
            "request_id": intent.request_id,
            "intent_sha256": hashlib.sha256(intent.encode()).hexdigest(),
            "observed_revision": intent.expected_state_revision,
            "state_revision": revision,
            "state_sha256": digest,
        }
    )
