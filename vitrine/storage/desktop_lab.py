"""Linux-only synthetic B5 transition. No application routing or migration command.

Limited to quiescent fixtures in a private disposable workspace.
The caller retains the verified v1 backup for divergence checks.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from vitrine.models import (
    SnapshotEdition,
    SnapshotEntry,
    SnapshotExportArtifact,
)
from vitrine.snapshot_custody import snapshot_edition_root
from vitrine.snapshot_distribution import (
    inspect_snapshot_custody,
    verify_snapshot_export,
)

from . import store
from .dossier import RegistrationIntent
from .local_custody import SyntheticCustody, _exclusive, _parent, _read
from .local_evidence import EvidenceContext, decode_evidence, registration_id
from .paths import write_lock_path
from .registration import Registration, receipt_bytes
from .serialization import canonical_json_bytes as encode


def _check(ok: bool) -> None:
    if not ok:
        raise ValueError("Unverified transition or divergent history.")


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _exact(path: Path, raw: bytes) -> None:
    _check(_read(path, len(raw) + 1)[0] == raw)


def _sync(path: Path) -> None:
    with _parent(path / "entry") as fd:
        os.fsync(fd)


def _rename(source: Path, target: Path) -> None:
    with _parent(source) as fd:
        rename = ctypes.CDLL(None, use_errno=True).renameat2
        if rename(fd, os.fsencode(source.name), fd, os.fsencode(target.name), 1):
            raise OSError(ctypes.get_errno(), "Exclusive publication failed.")
        os.fsync(fd)


def _inventory(root: Path) -> dict[str, bytes]:
    _check(not root.is_symlink())
    result = {}
    for base, dirs, files in os.walk(root, followlinks=False, onerror=_fail):
        for name in dirs + files:
            path = Path(base) / name
            rel = path.relative_to(root)
            _check(not path.is_symlink() and rel.parts[0] in ("state", "snapshots"))
            if name in dirs:
                continue
            if rel.parts[0] == "snapshots":
                result[rel.as_posix()] = _read(path, 33554433)[0]
                continue
            if rel.as_posix() == "state/.locks/write.lock" or rel.parts[:2] == (
                "state",
                "derived",
            ):
                continue
            _check(
                name.endswith(".json")
                and (
                    rel.as_posix() in ("state/current.json", "state/store.json")
                    or rel.parts[1] in ("records", "records-bounded-v1", "revisions")
                )
            )
            result[rel.as_posix()] = _read(path, 16777217)[0]
    return result


def _verified_snapshots(root: Path) -> set[str]:
    records = store.load_current_records(root)
    allowed = set()
    for record in records:
        if isinstance(record, SnapshotEdition):
            folder = snapshot_edition_root(
                root, record.snapshot_series_id, record.edition_number
            ).relative_to(root / "vitrine")
            allowed.add((folder / "internal/manifest.json").as_posix())
            allowed.update(
                (folder / "content" / entry.relative_path).as_posix()
                for entry in records
                if isinstance(entry, SnapshotEntry)
                and entry.snapshot_edition == record.reference
            )
        elif isinstance(record, SnapshotExportArtifact):
            result = verify_snapshot_export(
                root, snapshot_export_artifact_id=record.snapshot_export_artifact_id
            )
            allowed.update(
                (Path(record.relative_path) / item).as_posix()
                for item in result.verified_file_paths
            )
    _check(not inspect_snapshot_custody(root).findings)
    return allowed


def _fail(error: OSError) -> None:
    raise error


@dataclass(frozen=True)
class DesktopLab:
    root: Path
    transaction: str
    backup: dict[str, bytes]
    authorize: Callable[[str], bool]

    @property
    def target(self) -> Path:
        return self.root / "vitrine-v2"

    @property
    def control(self) -> Path:
        return self.root / "vitrine-transition"

    @contextmanager
    def locked(self) -> Iterator[None]:
        _check(
            sys.platform == "linux"
            and self.root.is_absolute()
            and self.root.resolve() == self.root
            and re.fullmatch("[a-f0-9]{32}", self.transaction) is not None
        )
        _exact(self.root / ".synthetic-vitrine", b"fictional-only")
        _check(self.authorize("inspect") is True)
        lock = write_lock_path(self.root)
        _exclusive(lock, store._lock_bytes(None, "canonical_commit"))
        try:
            yield
        finally:
            lock.unlink()
            _sync(lock.parent)

    def baseline(self) -> tuple[int, str, bytes]:
        _check(_inventory(self.root / "vitrine") == self.backup)
        pointer = store.load_current_state(self.root)
        state, digest, _ = store.load_state_revision(self.root, pointer.state_revision)
        store._validate_canonical_write_history(self.root, state)
        intent = encode(
            dict(
                transaction=self.transaction,
                workspace_inode=self.root.stat().st_ino,
                device=self.root.stat().st_dev,
                target=self.target.name,
                source=digest,
                inventory={k: _hash(v) for k, v in self.backup.items()},
            )
        )
        return state.state_revision, digest, intent

    def boundary(self, base: Path, write: bool = False) -> tuple[int, str, bytes]:
        rev, digest, intent = self.baseline()
        _exact(self.control / "intent.json", intent)
        files = self.backup.copy()
        files["state/store.json"] = encode(
            dict(
                schema_version="2",
                runtime_record_schema_version="2",
                intent_sha256=_hash(intent),
            )
        )
        body = encode(
            dict(
                schema_version="2",
                state_revision=rev + 1,
                previous_state_sha256=digest,
                previous_state_revision=rev,
                records=json.loads(self.backup[f"state/revisions/{rev}.json"])[
                    "records"
                ],
            )
        )
        files[f"state/revisions/{rev + 1}.json"] = body
        files["state/current.json"] = encode(
            dict(schema_version="2", state_revision=rev + 1, state_sha256=_hash(body))
        )
        for name, data in files.items():
            if write:
                _exclusive(base / name, data)
            if name != "state/current.json" or write:
                _exact(base / name, data)
        if write or not (self.control / "active.json").exists():
            _check(_inventory(base) == files)
        # Recheck exact membership even after activation, when newer state
        # revisions and evidence custody legitimately extend the store.
        snapshot_root = base / "snapshots"
        _check(not snapshot_root.is_symlink())
        actual = set()
        if snapshot_root.exists():
            _check(snapshot_root.is_dir())
            for directory, dirs, names in os.walk(
                snapshot_root, followlinks=False, onerror=_fail
            ):
                for name in dirs + names:
                    child = Path(directory) / name
                    _check(not child.is_symlink())
                    if name in names:
                        actual.add(child.relative_to(base).as_posix())
        _check(actual == {name for name in files if name.startswith("snapshots/")})
        active = encode(
            dict(
                intent_sha256=_hash(intent),
                target_inode=base.stat().st_ino,
                boundary_sha256=_hash(body),
            )
        )
        return rev + 1, _hash(body), active

    def upgrade(self) -> None:
        with self.locked():
            _, _, intent = self.baseline()
            snapshots = {name for name in self.backup if name.startswith("snapshots/")}
            _check(snapshots == _verified_snapshots(self.root))
            self.baseline()
            stage = self.root / ("vitrine-v2-stage-" + self.transaction)
            _check(
                not list(self.root.glob("vitrine-v2-stage-*"))
                and not self.target.exists()
                and not self.target.is_symlink()
            )
            _check(self.authorize("copy") is True)
            self.control.mkdir(mode=0o700)
            _sync(self.root)
            _exclusive(self.control / "intent.json", intent)
            stage.mkdir(mode=0o700)
            self.boundary(stage, True)
            _check(self.authorize("rename") is True)
            self.baseline()
            _rename(stage, self.target)
            self._activate()

    def _activate(self) -> None:
        rev, digest, active = self.boundary(self.target)
        _exact(
            self.target / "state/current.json",
            encode(dict(schema_version="2", state_revision=rev, state_sha256=digest)),
        )
        _check(self.authorize("activate") is True)
        self.baseline()
        marker = self.control / "active.json"
        if marker.exists() or marker.is_symlink():
            raise FileExistsError("Activation already exists.")
        pending = self.control / "pending.json"
        if pending.exists():
            _exact(pending, active)
        else:
            _exclusive(pending, active)
        _rename(pending, marker)

    def resume_after_rename(self) -> None:
        with self.locked():
            _check(not list(self.root.glob("vitrine-v2-stage-*")))
            self._activate()

    def _verify(
        self, history: tuple[tuple[EvidenceContext, RegistrationIntent], ...]
    ) -> tuple[int, str]:
        rev, digest, active = self.boundary(self.target)
        _exact(self.control / "active.json", active)
        seen = set()
        for ctx, i in history:
            _check(
                ctx.bind(i) == i
                and i.evidence_id not in seen
                and (rev, digest)
                == (i.expected_state_revision, i.expected_state_sha256)
            )
            seen.add(i.evidence_id)
            paths = i.paths(desktop=True)
            _exact(self.root / paths["intent"], i.encode())
            data = _read(self.root / paths["original"], i.byte_length + 1)[0]
            _check(len(data) == i.byte_length and _hash(data) == i.sha256)
            body = self._successor(ctx, i)
            rev += 1
            digest = _hash(body)
            _exact(self.target / f"state/revisions/{rev}.json", body)
        _exact(
            self.target / "state/current.json",
            encode(dict(schema_version="2", state_revision=rev, state_sha256=digest)),
        )
        return rev, digest

    def _history(self) -> tuple[tuple[EvidenceContext, RegistrationIntent], ...]:
        first, _, active = self.boundary(self.target)
        _exact(self.control / "active.json", active)
        current = json.loads(_read(self.target / "state/current.json", 4097)[0])
        end = current["state_revision"]
        _check(type(end) is int and first <= end <= first + 10000)
        revisions = self.target / "state/revisions"
        _check(
            {p.name for p in revisions.iterdir()}
            == {f"{n}.json" for n in range(1, end + 1)}
        )
        history = []
        requests = set()
        for n in range(first + 1, end + 1):
            raw = _read(revisions / f"{n}.json", 65537)[0]
            body = json.loads(raw)["added_records"][0]
            transaction = registration_id(body)
            path = self.target / "dossier/registrations" / transaction / "intent.json"
            intent = RegistrationIntent.decode(_read(path, 16385)[0])
            _check(
                intent.transaction_id == transaction
                and intent.request_id not in requests
            )
            requests.add(intent.request_id)
            ctx = decode_evidence(body, intent)
            history.append((ctx, intent))
        return tuple(history)

    def route(self) -> Path:
        """Resolve a synthetic workspace only after checking transition state."""
        with self.locked():
            names = {p.name for p in self.root.iterdir()}
            if not any(
                n in ("vitrine-transition", "vitrine-v2")
                or n.startswith("vitrine-v2-stage-")
                for n in names
            ):
                self.baseline()
                return self.root / "vitrine"
            _check(not any(n.startswith("vitrine-v2-stage-") for n in names))
            # Never interpret a missing activation as a legacy workspace.
            _read(self.control / "active.json", 4097)
            self._verified_history()
            return self.target

    def _verified_history(
        self,
    ) -> tuple[tuple[EvidenceContext, RegistrationIntent], ...]:
        _check(not list(self.root.glob("vitrine-v2-stage-*")))
        history = self._history()
        self._verify(history)
        return history

    def recover_receipt(self, intent: RegistrationIntent) -> bool:
        """Recover only an already committed registration. Never append or adopt bytes."""
        with self.locked():
            _check(self.authorize("recover") is True)
            history = self._verified_history()
            matches = [ctx for ctx, i in history if i == intent]
            _check(len(matches) == 1)
            body = self._successor(matches[0], intent)
            receipt = receipt_bytes(
                intent, intent.expected_state_revision + 1, _hash(body)
            )
            path = self.root / intent.paths(desktop=True)["receipt"]
            try:
                _exact(path, receipt)
            except FileNotFoundError:
                _check(self.authorize("repair_receipt") is True)
                self.baseline()
                _exclusive(path, receipt)
                return True
            return False

    def reconstruct(self) -> tuple[tuple[EvidenceContext, RegistrationIntent], ...]:
        """Replay the disk chain and verify canonical bytes before returning any record."""
        with self.locked():
            try:
                history = self._verified_history()
            except (
                KeyError,
                TypeError,
                IndexError,
                RecursionError,
                OverflowError,
            ) as error:
                raise ValueError("Malformed evidence history.") from error
            return history

    def reopen(
        self,
        history: tuple[tuple[EvidenceContext, RegistrationIntent], ...] | None = None,
    ) -> tuple[int, str]:
        with self.locked():
            _check(not list(self.root.glob("vitrine-v2-stage-*")))
            actual = self._history()
            _check(history is None or actual == history)
            return self._verify(actual)

    def _successor(self, ctx: EvidenceContext, i: RegistrationIntent) -> bytes:
        return encode(
            dict(
                schema_version="2",
                state_revision=i.expected_state_revision + 1,
                previous_state_revision=i.expected_state_revision,
                previous_state_sha256=i.expected_state_sha256,
                added_records=[ctx.body(i)],
                intent_sha256=_hash(i.encode()),
            )
        )

    def append(
        self,
        history: tuple[tuple[EvidenceContext, RegistrationIntent], ...] | None,
        ctx: EvidenceContext,
        adapter: SyntheticCustody,
    ) -> None:
        with self.locked():
            i = adapter.intent
            _check(
                ctx.bind(i) == i
                and adapter.paths
                == {k: self.root / p for k, p in i.paths(desktop=True).items()}
            )
            _check(not list(self.root.glob("vitrine-v2-stage-*")))
            actual = self._history()
            _check(history is None or history == actual)
            history = actual
            _check(len(history) < 10000)
            _check(
                all(
                    old.evidence_id != i.evidence_id and old.request_id != i.request_id
                    for _, old in history
                )
            )
            rev, digest = self._verify(history)
            _check(not (self.target / f"state/revisions/{rev + 1}.json").exists())
            _check(not adapter.paths["receipt"].exists())
            reg = Registration(i, adapter, True)
            reg.prepare(self.root, rev, digest, [ctx.body(i)])
            reg.publish(self.root)
            body = self._successor(ctx, i)
            path = self.target / f"state/revisions/{rev + 1}.json"
            _exclusive(path, body)
            self._verify(history)
            _exact(path, body)

            temporary = self.target / "state" / ("pending-" + i.transaction_id)
            _exclusive(
                temporary,
                encode(
                    dict(
                        schema_version="2",
                        state_revision=rev + 1,
                        state_sha256=_hash(body),
                    )
                ),
            )
            adapter.authorize(self.root, i, "commit")
            self.baseline()
            with _parent(temporary) as parent:
                os.replace(
                    temporary.name, "current.json", src_dir_fd=parent, dst_dir_fd=parent
                )
            _sync(self.target / "state")
            reg.finish(*self._verify(history + ((ctx, i),)))
