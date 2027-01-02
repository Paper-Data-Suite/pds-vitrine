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
from copy import deepcopy
from dataclasses import dataclass, field, replace
from pathlib import Path

from vitrine.models import (
    SnapshotEdition,
    SnapshotEntry,
    SnapshotExportArtifact,
    VitrineRecord,
)
from vitrine.snapshot_custody import snapshot_edition_root
from vitrine.snapshot_distribution import (
    inspect_snapshot_custody,
    verify_snapshot_export,
)

from . import store
from .dossier import RegistrationIntent
from .dossier_records import (
    Body,
    Change,
    Entry,
    History,
    Projection,
    identity,
    project,
    registrations,
    verify_student,
)
from .local_custody import SyntheticCustody, _exclusive, _identity, _parent, _read
from .local_evidence import EvidenceContext, decode_evidence, registration_id
from .paths import write_lock_path
from .registration import Registration, receipt_bytes
from .serialization import canonical_json_bytes as encode


def _check(ok: bool) -> None:
    if not ok:
        raise ValueError("Unverified transition or divergent history.")


Policy = Callable[[str, bytes], bool]
Grant = Callable[[EvidenceContext, RegistrationIntent, str], bool]


def _advance(
    heads: dict[str, Entry], ctx: EvidenceContext, i: RegistrationIntent
) -> None:
    previous = heads.get(i.evidence_id)
    if previous is None:
        _check(i.revision == 1 and ctx.disposition == "active")
    else:
        old, prior = previous
        _check(
            old.disposition == "active"
            and old.scope() == ctx.scope()
            and i.revision == prior.revision + 1
            and ctx.recorded_at >= old.recorded_at
        )
        if ctx.disposition == "withdrawn":
            _check(
                (ctx.origin_kind, i.media_type, i.byte_length, i.sha256)
                == (old.origin_kind, prior.media_type, prior.byte_length, prior.sha256)
            )
    heads[i.evidence_id] = (ctx, i)


def _allow(
    grant: Grant, ctx: EvidenceContext, i: RegistrationIntent, phase: str
) -> None:
    if grant(ctx, i, phase) is not True:
        raise PermissionError("Evidence operation denied.")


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


def _inventory(root: Path, directories: set[str] | None = None) -> dict[str, bytes]:
    _check(not root.is_symlink())
    result = {}
    for base, dirs, files in os.walk(root, followlinks=False, onerror=_fail):
        for name in dirs + files:
            path = Path(base) / name
            rel = Path(*path.parts[len(root.parts) :])
            _check(not path.is_symlink() and rel.parts[0] in ("state", "snapshots"))
            if name in dirs:
                if directories is not None:
                    directories.add(rel.as_posix())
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


_REPLAY_LIMIT = 8 * 1024 * 1024


@dataclass(frozen=True)
class _Replay:
    current: tuple[int, str]
    history: History
    revisions: tuple[bytes, ...]
    projection: Projection


@dataclass
class _Session:
    # Never retain grants or original bytes. Only return copies of replay data.
    replay: _Replay | None = None
    files: dict[str, bytes] | None = None
    directories: set[str] = field(default_factory=set)
    records: tuple[VitrineRecord, ...] = ()
    revision: int = 0
    digest: str = ""
    originals: dict[Path, tuple[str, tuple[int, ...]]] = field(default_factory=dict)


@dataclass(frozen=True)
class DesktopLab:
    root: Path
    transaction: str
    backup: dict[str, bytes]
    authorize: Callable[[str], bool]

    _session: _Session | None = field(default=None, repr=False, compare=False)

    def dashboard_session(self) -> DesktopLab:
        return replace(self, _session=_Session())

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
        directories: set[str] = set()
        files = _inventory(self.root / "vitrine", directories)
        _check(files == self.backup)
        session = self._session
        if session is not None and session.files is not None:
            _check(files == session.files and directories == session.directories)
            revision, digest = session.revision, session.digest
        else:
            pointer = store._load_current_pointer(self.root)
            state, digest, records, _, history = store._load_validated_state(
                self.root, pointer.state_revision
            )
            _check(digest == pointer.state_sha256)
            store._validate_canonical_write_history(
                self.root, state, state_history=history, current_records=records
            )
            revision = state.state_revision
            if session is not None:
                session.records = records
                session.revision, session.digest = revision, digest
                session.directories = directories
                session.files = files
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
        return revision, digest, intent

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

    def _verify(self, history: History) -> tuple[int, str]:
        return self._verify_projection(history)[0]

    def _verified_view(
        self, *, focus: frozenset[str] | None = None
    ) -> tuple[History, tuple[int, str], Projection]:
        """One locked read. Never reuse the result across a prompt or grant."""
        _check(not list(self.root.glob("vitrine-v2-stage-*")))
        boundary = self.boundary(self.target)
        first, _, active = boundary
        _exact(self.control / "active.json", active)
        session = self._session
        prior = session.replay if session else None
        if prior is not None and self._same_chain(prior, first):
            self._audit(prior.history)
            for ctx, intent in registrations(prior.history):
                _exact(
                    self.root / intent.paths(desktop=True)["intent"], intent.encode()
                )
                self._verify_original(ctx, intent, focus)
            end, digest = prior.current
            _exact(
                self.target / "state/current.json",
                encode(
                    dict(schema_version="2", state_revision=end, state_sha256=digest)
                ),
            )
            return deepcopy(prior.history), prior.current, deepcopy(prior.projection)
        history = self._history(first)
        self._audit(history)
        current, state = self._verify_projection(history, focus, boundary)
        return history, current, state

    def _same_chain(self, prior: _Replay, first: int) -> bool:
        end, digest = prior.current
        pointer = encode(
            dict(schema_version="2", state_revision=end, state_sha256=digest)
        )
        if _read(self.target / "state/current.json", 4097)[0] != pointer:
            return False
        revisions = self.target / "state/revisions"
        _check(end == first + len(prior.revisions))
        _check(
            {p.name for p in revisions.iterdir()}
            == {f"{n}.json" for n in range(1, end + 1)}
        )
        for n, raw in enumerate(prior.revisions, first + 1):
            _exact(revisions / f"{n}.json", raw)
        return True

    def _verify_projection(
        self,
        history: History,
        focus: frozenset[str] | None = None,
        boundary: tuple[int, str, bytes] | None = None,
    ) -> tuple[tuple[int, str], Projection]:
        rev, digest, active = boundary or self.boundary(self.target)
        _exact(self.control / "active.json", active)
        revisions: list[bytes] = []
        budget = (
            _REPLAY_LIMIT if self._session is not None and boundary is not None else -1
        )

        def remember(raw: bytes) -> None:
            nonlocal budget
            if budget < 0:
                return
            budget -= len(raw)
            if budget >= 0:
                revisions.append(raw)
            else:
                revisions.clear()

        heads: dict[str, Entry] = {}
        session = self._session
        records = (
            store.load_current_records(self.root)
            if session is None
            else deepcopy(session.records)
        )
        projection = project(records, history)
        for event in history:
            if isinstance(event, Change):
                body = event.successor(rev, digest)
                remember(body)
                rev += 1
                digest = _hash(body)
                _exact(self.target / f"state/revisions/{rev}.json", body)
                continue
            ctx, i = event
            _check(
                ctx.bind(i) == i
                and (rev, digest)
                == (i.expected_state_revision, i.expected_state_sha256)
            )
            _advance(heads, ctx, i)
            paths = i.paths(desktop=True)
            _exact(self.root / paths["intent"], i.encode())
            self._verify_original(ctx, i, focus)
            body = self._successor(ctx, i)
            remember(body)
            rev += 1
            digest = _hash(body)
            _exact(self.target / f"state/revisions/{rev}.json", body)
        _exact(
            self.target / "state/current.json",
            encode(dict(schema_version="2", state_revision=rev, state_sha256=digest)),
        )
        if session is not None and boundary is not None:
            # Bound the additional encoded history retained per dashboard.
            session.replay = (
                _Replay(
                    (rev, digest),
                    deepcopy(history),
                    tuple(revisions),
                    deepcopy(projection),
                )
                if budget >= 0
                else None
            )
        return (rev, digest), projection

    def _verify_original(
        self, ctx: EvidenceContext, i: RegistrationIntent, focus: frozenset[str] | None
    ) -> None:
        session = self._session
        path = self.root / ctx.original(i).paths(desktop=True)["original"]
        # Only intermediate, read-only previews may defer hashing unrelated
        # bytes. Every effect and whole dashboard still checks all originals.
        unrelated = focus is not None and ctx.profile_binding_id not in focus
        if unrelated and session is not None and path in session.originals:
            with _parent(path) as fd:
                stamp = _identity(os.stat(path.name, dir_fd=fd, follow_symlinks=False))
            _check(session.originals[path] == (i.sha256, stamp))
        else:
            data, stamp = _read(path, i.byte_length + 1)
            _check(len(data) == i.byte_length and _hash(data) == i.sha256)
            if session is not None:
                session.originals[path] = (i.sha256, stamp)

    def _history(self, first: int | None = None) -> History:
        if first is None:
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
        history: list[Entry | Change] = []
        requests = set()
        transactions = set()
        for n in range(first + 1, end + 1):
            raw = _read(revisions / f"{n}.json", 1048577)[0]
            added = json.loads(raw)["added_records"]
            _check(isinstance(added, list) and 1 <= len(added) <= 250)
            body = added[0]
            _check(isinstance(body, dict))
            if body.get("record_type") != "local_evidence":
                history.append(Change.group(added))
                continue
            _check(len(added) == 1)
            transaction = registration_id(body)
            path = self.target / "dossier/registrations" / transaction / "intent.json"
            intent = RegistrationIntent.decode(_read(path, 16385)[0])
            _check(
                intent.transaction_id == transaction
                and transaction not in transactions
                and intent.request_id not in requests
            )
            transactions.add(transaction)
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
    ) -> History:
        _check(not list(self.root.glob("vitrine-v2-stage-*")))
        history = self._history()
        self._verify(history)
        return history

    def recover_receipt(self, intent: RegistrationIntent) -> bool:
        """Recover only an already committed registration. Never append or adopt bytes."""
        with self.locked():
            _check(self.authorize("recover") is True)
            history = self._verified_history()
            matches = [ctx for ctx, i in registrations(history) if i == intent]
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

    def reconstruct(self) -> History:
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
        history: History | None = None,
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
        history: History | None,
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
            _check(ctx.disposition == "active")
            actual = self._verified_history()
            _check(history is None or history == actual)
            rev, digest = self._new_entry(actual, ctx, i)
            reg = Registration(i, adapter, True)
            reg.prepare(self.root, rev, digest, [ctx.body(i)])

            def still_current() -> None:
                _check(self._verify(actual) == (rev, digest))
                _check(
                    not os.path.lexists(self.target / f"state/revisions/{rev + 1}.json")
                )

            reg.publish(self.root, before_publish=still_current)

            def confirm() -> None:
                try:
                    adapter.authorize(self.root, i, "commit")
                except PermissionError:
                    self._hold(i)
                    raise

            reg.finish(*self._commit_entry(actual, ctx, i, confirm))

    def _hold(self, i: RegistrationIntent) -> None:
        paths = i.paths(desktop=True)
        data, identity = _read(self.root / paths["original"], i.byte_length + 1)
        _check(len(data) == i.byte_length and _hash(data) == i.sha256)
        _exact(self.root / paths["intent"], i.encode())
        _exclusive(
            self.root / paths["hold"],
            encode(
                dict(
                    schema_version="2",
                    kind="registration_hold",
                    intent_sha256=_hash(i.encode()),
                    custody_token=i.custody_token,
                    identity=list(identity),
                    sha256=i.sha256,
                    stage="commit_denied",
                )
            ),
        )

    def _audit(self, history: History) -> None:
        """Reject unaccounted custody entries. Never promote an orphan to a record."""
        base = self.target / "dossier"
        allowed: set[Path] = set()
        for ctx, i in registrations(history):
            paths = i.paths(desktop=True)
            allowed.update(self.root / paths[key] for key in ("intent", "receipt"))
            if ctx.disposition == "active":
                allowed.add(self.root / paths["original"])
                allowed.add((self.root / paths["stage"]).parent)
            self._receipt(ctx, i)
        if not os.path.lexists(base):
            _check(not registrations(history))
            return
        _check(base.is_dir() and not base.is_symlink())
        for path in tuple(allowed):
            for parent in path.relative_to(base).parents:
                allowed.add(base / parent)
        for folder, dirs, files in os.walk(base, followlinks=False, onerror=_fail):
            for name in dirs + files:
                child = Path(folder) / name
                _check(child in allowed and not child.is_symlink())
                if name in files:
                    _check(child.is_file() and child.parent.parent.name != "staging")

    def audit(self) -> None:
        with self.locked():
            self._audit(self._verified_history())

    def _new_entry(
        self, history: History, ctx: EvidenceContext, i: RegistrationIntent
    ) -> tuple[int, str]:
        self._audit(history)
        _check(len(history) < 10000 and ctx.bind(i) == i)
        _check(
            all(
                old.request_id != i.request_id
                and old.transaction_id != i.transaction_id
                for _, old in registrations(history)
            )
        )
        _advance(
            {old.evidence_id: (c, old) for c, old in registrations(history)}, ctx, i
        )
        current = self._verify(history)
        _check(current == (i.expected_state_revision, i.expected_state_sha256))
        for path in i.paths(desktop=True).values():
            _check(not os.path.lexists(self.root / path))
        return current

    def _commit_entry(
        self,
        history: History,
        ctx: EvidenceContext,
        i: RegistrationIntent,
        confirm: Callable[[], None],
    ) -> tuple[int, str]:
        rev = i.expected_state_revision
        self._verify(history)
        paths = i.paths(desktop=True)
        _exact(self.root / paths["intent"], i.encode())
        original = self.root / ctx.original(i).paths(desktop=True)["original"]
        _check(_hash(_read(original, i.byte_length + 1)[0]) == i.sha256)
        body = self._successor(ctx, i)
        path = self.target / f"state/revisions/{rev + 1}.json"
        temporary = self.target / "state" / ("pending-" + i.transaction_id)
        pointer = encode(
            dict(schema_version="2", state_revision=rev + 1, state_sha256=_hash(body))
        )
        # Keep the immutable revision slot free if final authorization is refused.
        confirm()
        self._verify(history)
        _exact(self.root / paths["intent"], i.encode())
        data = _read(original, i.byte_length + 1)[0]
        _check(len(data) == i.byte_length and _hash(data) == i.sha256)
        return self._publish_revision(history, (ctx, i), path, body, temporary, pointer)

    def _publish_revision(
        self,
        history: History,
        event: Entry | Change,
        path: Path,
        body: bytes,
        temporary: Path,
        pointer: bytes,
    ) -> tuple[int, str]:
        _exclusive(path, body)
        _exclusive(temporary, pointer)
        _exact(path, body)
        _exact(temporary, pointer)
        with _parent(temporary) as parent:
            os.replace(
                temporary.name, "current.json", src_dir_fd=parent, dst_dir_fd=parent
            )
        _sync(self.target / "state")
        return self._verify(history + (event,))

    def withdraw(
        self, ctx: EvidenceContext, i: RegistrationIntent, grant: Grant
    ) -> None:
        """Append a terminal disposition under the same lock without copying bytes."""
        with self.locked():
            _check(ctx.disposition == "withdrawn")
            _allow(grant, ctx, i, "withdraw")
            history = self._verified_history()
            self._new_entry(history, ctx, i)
            paths = i.paths(desktop=True)
            _exclusive(self.root / paths["intent"], i.encode())
            revision, digest = self._commit_entry(
                history, ctx, i, lambda: _allow(grant, ctx, i, "commit_withdrawal")
            )
            _exclusive(self.root / paths["receipt"], receipt_bytes(i, revision, digest))

    def read_current(
        self, ctx: EvidenceContext, i: RegistrationIntent, grant: Grant
    ) -> bytes:
        """Return only the requested active head after a fresh scope-specific decision."""
        with self.locked():
            _allow(grant, ctx, i, "preview")
            history, current, _ = self._verified_view()
            head = next(
                (
                    entry
                    for entry in reversed(registrations(history))
                    if entry[1].evidence_id == i.evidence_id
                ),
                None,
            )
            _check(head == (ctx, i) and ctx.disposition == "active")
            _allow(grant, ctx, i, "read")
            _check(self._verified_view()[1] == current)
            data = _read(
                self.root / i.paths(desktop=True)["original"], i.byte_length + 1
            )[0]
            _check(len(data) == i.byte_length and _hash(data) == i.sha256)
            return data

    def _receipt(self, ctx: EvidenceContext, i: RegistrationIntent) -> bytes:
        receipt = receipt_bytes(
            i, i.expected_state_revision + 1, _hash(self._successor(ctx, i))
        )
        _exact(self.root / i.paths(desktop=True)["receipt"], receipt)
        return receipt

    def retry(self, ctx: EvidenceContext, i: RegistrationIntent, grant: Grant) -> bytes:
        """Confirm a past operation only. Never republish or grant content access."""
        with self.locked():
            _allow(grant, ctx, i, "retry")
            history = self._verified_history()
            _check((ctx, i) in history and ctx.bind(i) == i)
            return self._receipt(ctx, i)

    def _authorize_record(
        self, policy: Policy, action: str, event: Change, expected: tuple[int, str]
    ) -> None:
        request = encode(
            dict(
                workspace=self.transaction,
                baseline=_hash(self.control_bytes()),
                state_revision=expected[0],
                state_sha256=expected[1],
                purpose="institutional_evidence",
                action=action,
                record=event.row(),
            )
        )
        if policy(action, request) is not True:
            raise PermissionError("Dossier operation denied.")

    def _authorize_items(
        self, policy: Policy, row: Body, expected: tuple[int, str]
    ) -> None:
        if row["record_type"] != "preparation_review":
            return
        vector = row["review_input"]
        items = (item for section in vector["sections"] for item in section["items"])
        for item, disclosure in zip(
            items, vector["audience"]["disclosures"], strict=True
        ):
            request = encode(
                dict(
                    workspace=self.transaction,
                    state_revision=expected[0],
                    state_sha256=expected[1],
                    scope=row["scope"],
                    actor=row["actor"],
                    purpose="institutional_evidence",
                    review_input_sha256=row["review_input_sha256"],
                    audience=vector["audience"],
                    item=item,
                    disclosure=disclosure,
                )
            )
            if policy("review_item", request) is not True:
                raise PermissionError("Evidence permission required.")

    def authorize_template_match(
        self,
        policy: Policy,
        expected: tuple[int, str],
        template: Body,
        scope: Body,
        item: Body,
    ) -> None:
        request = encode(
            dict(
                workspace=self.transaction,
                state_revision=expected[0],
                state_sha256=expected[1],
                purpose="institutional_evidence",
                template=template,
                target_scope=scope,
                response=item,
            )
        )
        if policy("match_template", request) is not True:
            raise PermissionError("Template use denied.")

    def control_bytes(self) -> bytes:
        return _read(self.control / "active.json", 4097)[0]

    def commit_dossier(
        self, event: Change, expected: tuple[int, str], policy: Policy
    ) -> tuple[int, str]:
        """Validate the exact proposed record twice under the existing writer."""
        with self.locked():
            _check(
                type(event) is Change
                and type(event.raw) is bytes
                and len(event.raw) <= 1000000
            )
            rows = event.members()
            _check(type(expected[0]) is int)

            def authorize(final: bool) -> None:
                for row in rows:
                    _check(type(row.get("record_type")) is str)
                    if "creation" in row:
                        self._authorize_record(
                            policy, "create_portfolio", Change(encode(row)), expected
                        )
                    action = {
                        "institutional_binding": "activate_profile",
                        "local_association": "curate_local",
                        "assessment_context": "supply_context",
                        "assessment_template": "save_template",
                        "preparation_review": "review_dossier",
                    }.get(row.get("record_type", ""))
                    if action is None:
                        raise ValueError("Unsupported dossier operation.")
                    self._authorize_record(
                        policy, action, Change(encode(row)), expected
                    )
                    if final and "template_ref" in row:
                        template = projection.heads[
                            ("assessment_template", row["template_ref"]["id"])
                        ]
                        self._authorize_record(
                            policy, "use_template", Change(encode(template)), expected
                        )
                        self.authorize_template_match(
                            policy, expected, template, row["scope"], row["item_ref"]
                        )
                        _check(
                            identity(records, template["scope"], self.root)
                            == projection.binding(template["scope"])["identity"]
                        )
                    if final:
                        self._authorize_items(policy, row, expected)

            authorize(False)
            history, current, projection = self._verified_view()
            _check(len(history) < 10000 and current == expected)
            projection.apply(event)
            records = projection.records

            def validate_students() -> None:
                for row in rows:
                    scope = row["scope"]
                    if "creation" in row:
                        verify_student(self.root, row["creation"])
                    _check(
                        identity(records, scope, self.root)
                        == projection.binding(scope)["identity"]
                    )

            validate_students()
            rev, digest = expected
            body = event.successor(rev, digest)
            _check(len(body) <= 1048576)
            path = self.target / f"state/revisions/{rev + 1}.json"
            temporary = self.target / "state" / ("pending-" + _hash(body)[:32])
            pointer = encode(
                dict(
                    schema_version="2", state_revision=rev + 1, state_sha256=_hash(body)
                )
            )
            authorize(True)
            _check(self._verified_view()[1] == expected)
            validate_students()
            return self._publish_revision(
                history, event, path, body, temporary, pointer
            )

    def review_current(self, scope: Body, expected_digest: str, policy: Policy) -> bool:
        """Private freshness check, never an export or freeze grant."""
        with self.locked():
            inquiry = encode(
                dict(
                    workspace=self.transaction,
                    scope=scope,
                    review_input_sha256=expected_digest,
                    purpose="institutional_evidence",
                )
            )
            if policy("inspect_review", inquiry) is not True:
                raise PermissionError("Review access required.")
            history = self._verified_history()
            self._audit(history)
            records = store.load_current_records(self.root)
            state = project(records, history)
            if not state.is_current(scope, expected_digest):
                return False
            review = state.rows("preparation_review", scope)[0]
            expected = self._verify(history)
            self._authorize_record(
                policy, "check_review", Change(encode(review)), expected
            )
            self._authorize_items(policy, review, expected)
            _check(self._verify(history) == expected)
            self._audit(history)
            return bool(
                identity(state.records, scope, self.root)
                == state.binding(scope)["identity"]
            )
