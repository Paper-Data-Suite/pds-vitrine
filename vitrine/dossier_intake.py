"""Common teacher originals in the isolated synthetic desktop lab."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from .models import ClassQualifiedStudentRef
from .storage.dossier import RegistrationIntent
from .storage.dossier_records import (
    PROFILE,
    Change,
    Draft,
    check,
    digest,
    identity,
    owner,
    project,
    response_id,
)
from .storage.local_custody import SyntheticCustody, _read
from .storage.local_evidence import EvidenceContext
from .storage.serialization import canonical_json_bytes as encode
from .storage.store import load_current_records

if TYPE_CHECKING:
    from .dossier_preparation import Preparation, Work

ROLES = {"assessment_prompt": "Prompt", "rubric": "Rubric"}
MEDIA = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


@dataclass(frozen=True)
class Destination:
    draft: Draft
    course: str
    name: str


@dataclass(frozen=True)
class Submission:
    student: ClassQualifiedStudentRef
    path: Path
    sha256: str
    label: str


@dataclass(frozen=True)
class Assessment:
    title: str
    submissions: tuple[Submission, ...]
    assessment_id: str | None = None


@dataclass(frozen=True)
class Intake:
    # Supplied by the trusted lab. Never enumerate workspace files.
    files: tuple[Path, ...]
    inspect: Callable[[bytes, str], bool]
    assessments: tuple[Assessment, ...] = ()


@dataclass(frozen=True)
class Original:
    role: str
    path: Path
    media: str
    sha: str
    stamp: tuple[int, ...]
    assessment: str | None = None
    assessment_id: str | None = None

    def verify(self) -> None:
        data, stamp = _read(self.path, self.stamp[2] + 1)
        check(stamp == self.stamp and sha256(data).hexdigest() == self.sha)


@dataclass(frozen=True)
class Copy:
    work: Work | Destination
    original: Original
    key: str
    registered: bool

    def authorize(
        self, session: Preparation, phase: str, expected: tuple[int, str]
    ) -> bool:
        d = self.work.draft
        request = encode(
            dict(
                workspace=session.lab.transaction,
                state=expected,
                scope=d.scope,
                actor=asdict(d.actor),
                authority_id=d.authority_id,
                authority_revision=d.authority_revision,
                purpose="institutional_evidence",
                phase=phase,
                role=self.original.role,
                sha256=self.original.sha,
                media_type=self.original.media,
                evidence_id=self.key,
                **(
                    {"assessment_id": self.original.assessment_id}
                    if self.original.assessment_id
                    else {}
                ),
                **(
                    {"assessment": self.original.assessment}
                    if self.original.assessment
                    else {}
                ),
            )
        )
        action = (
            "add_student_work"
            if self.original.role == "student_response"
            else "distribute_original"
        )
        if session.policy(action, request) is not True:
            return False
        return bool(
            identity(d.state.records, d.scope, session.lab.root)
            == d.state.binding(d.scope)["identity"]
        )

    def register(
        self, session: Preparation, intake: Intake, expected: tuple[int, str]
    ) -> tuple[int, str]:
        if self.registered:
            return expected
        d = self.work.draft
        lab = session.lab
        f = self.original
        ctx = EvidenceContext(
            portfolio_id=d.scope["portfolio_id"],
            portfolio_subject_id=d.scope["portfolio_subject_id"],
            profile_binding_id=d.scope["profile_binding_id"],
            profile_revision=PROFILE,
            actor=d.actor,
            authority_id=d.authority_id,
            authority_revision=d.authority_revision,
            recorded_at=d.recorded_at,
            origin_kind="supplied_document",
        )
        intent = ctx.bind(
            RegistrationIntent(
                transaction_id=self.key[-32:],
                request_id=self.key,
                evidence_id=self.key,
                revision=1,
                expected_state_revision=expected[0],
                expected_state_sha256=expected[1],
                registration_sha256="0" * 64,
                media_type=f.media,
                byte_length=f.stamp[2],
                sha256=f.sha,
            )
        )

        def grant(i: RegistrationIntent, phase: str) -> bool:
            f.verify()
            return i == intent and self.authorize(session, phase, expected)

        adapter = SyntheticCustody(
            lab.root, f.path, intent, ctx, grant, intake.inspect, desktop=True
        )
        lab.append(None, ctx, adapter)
        return expected[0] + 1, sha256(lab._successor(ctx, intent)).hexdigest()


class _DifferentOriginal(Exception):
    """Exactly one active original exists, but its contents differ."""


def _plan(
    session: Preparation, w: Work | Destination, f: Original, expected: tuple[int, str]
) -> Copy | None:
    d = w.draft
    key = "common_" + digest([session.lab.transaction, d.scope, f.role, f.sha])[:32]
    if f.role == "student_response":
        key = response_id(d.scope, f.assessment or "", f.sha, f.assessment_id)
        check(
            d.state.assessment_conflict(d.scope, f.assessment or "", f.assessment_id)
            is None
        )
    prior = d.state.evidence.get(key)
    job = Copy(w, f, key, prior is not None)
    if not job.authorize(session, "preview", expected):
        raise PermissionError
    included = d.state.included(d.scope)
    check(
        not any(
            a["role"] != f.role and a["evidence_sha256"] == f.sha
            for a in included.values()
        )
    )
    items = [a for a in included.values() if a["role"] == f.role]
    if items and f.role != "student_response":
        check(len(items) == 1)
        if d.state.resolve(items[0])["sha256"] != f.sha:
            raise _DifferentOriginal
        return None
    check(("local_association", key) not in d.state.heads)
    if prior:
        check(
            prior["scope"] == d.scope
            and prior["disposition"] == "active"
            and prior["revision"] == 1
            and prior["sha256"] == f.sha
            and prior["media_type"] == f.media
            and prior["origin_kind"] == "supplied_document"
            and owner(prior["actor"]) == owner(asdict(d.actor))
            and prior["registration_intent_id"] == key[-32:]
        )
        check(
            not any(
                a["evidence_ref"]["id"] == key
                for a in d.state.rows("local_association", d.scope)
            )
        )
    return job


def distribute(
    session: Preparation,
    intake: Intake,
    selected: tuple[Work | Destination, ...],
    expected: tuple[int, str],
    read: Callable[[str], str],
    say: Callable[[str], None],
    refresh: Callable[[], None],
) -> None:
    lab = session.lab
    if not intake.files:
        say("No shared documents available.")
        return
    submissions = tuple(m for a in intake.assessments for m in a.submissions)
    if any(m.path in intake.files for m in submissions):
        say(
            "Student work appears in the shared folder. Check the files before continuing."
        )
        return
    say("Choose blank class materials only. Do not use student work or marked rubrics.")
    for n, path in enumerate(intake.files, 1):
        check(
            path.parent == lab.root.parent / "fictional-inputs"
            and path.name.isprintable()
        )
        say(f"{n}. {path.name}")
    files: list[Original] = []
    for role, title in ROLES.items():
        answer = read(f"{title} number (Enter to skip): ").strip()
        if not answer:
            continue
        if (
            not answer.isdecimal()
            or len(answer) > 6
            or not 1 <= int(answer) <= len(intake.files)
        ):
            say("Choose a listed document. Nothing saved.")
            return
        path = intake.files[int(answer) - 1]
        media = MEDIA.get(path.suffix.lower())
        if not media:
            say("Choose a PDF, PNG or JPEG. Nothing saved.")
            return
        data, stamp = _read(path, 32 * 1024 * 1024 + 1)
        if not data or intake.inspect(data, media) is not True:
            say("Document could not be verified. Nothing saved.")
            return
        sha = sha256(data).hexdigest()
        if any(m.sha256 == sha for m in submissions):
            say("This document matches student work. Nothing shared.")
            return
        if any(f.sha == sha for f in files):
            say("Choose different documents for the prompt and rubric.")
            return
        files.append(Original(role, path, media, sha, stamp))
        say(f"{title} · {path.name}")
    if not files:
        return
    targets = {encode(w.draft.scope): w for w in selected}
    jobs = []
    exceptions = []
    partial: list[Copy] = []
    ready = 0
    for w in targets.values():
        label = (w.course + " · " + w.name).replace("\n", " ")
        pending = []
        keep = []
        for f in files:
            try:
                job = _plan(session, w, f, expected)
            except _DifferentOriginal:
                keep.append(ROLES[f.role])
                continue
            except (ValueError, KeyError, PermissionError):
                exceptions.append(
                    f"{label} · Check {ROLES[f.role].lower()} or permissions"
                )
                break
            if job:
                pending.append(job)
        else:
            if keep:
                message = f"{label} · Different {', '.join(keep)} already included"
                if pending:
                    partial.extend(pending)
                    message += f" · K can add {ROLES[pending[0].original.role]} only"
                exceptions.append(message)
            elif pending:
                jobs.extend(pending)
                say(
                    label
                    + " · Add "
                    + ", ".join(ROLES[j.original.role] for j in pending)
                )
            else:
                ready += 1
    if exceptions:
        say("Needs attention · skipped")
        for message in exceptions:
            say(message)
    say(
        f"Already complete {ready} · Skipped {len(exceptions)} · New documents {len(jobs)}"
    )
    if not jobs and not partial:
        return
    if len(jobs) > 250:
        say("Choose fewer portfolios. Up to 250 new documents per save.")
        return
    prompt = "Add these shared originals to the listed portfolios? [y/N] "
    if partial:
        say(
            "K keeps differing originals and adds only the missing documents listed above."
        )
        prompt = (
            "Y skips exceptions. K includes the indicated additions. [y/k/N] "
            if jobs
            else "Add only the missing documents? [k/N] "
        )
    decision = read(prompt).strip().lower()
    if partial and decision == "k":
        jobs.extend(partial)
        if len(jobs) > 250:
            say("Choose fewer portfolios. Up to 250 new documents per save.")
            return
        say(f"Keeping existing originals. Adding {len(jobs)} documents in total.")
    elif decision not in ("y", "yes") or not jobs:
        say("Cancelled. Nothing saved.")
        return
    refresh()
    for f in files:
        f.verify()
    if not all(j.authorize(session, "confirm", expected) for j in jobs):
        raise PermissionError
    for j in jobs:
        expected = j.register(session, intake, expected)
    state = project(load_current_records(lab.root), lab.reconstruct())
    event = Change.group(
        [
            replace(j.work.draft, state=state)
            .include(j.key, j.key, 1, j.original.role)
            .row()
            for j in jobs
        ]
    )

    def authorize(action: str, raw: bytes) -> bool:
        if action == "curate_local":
            import json

            key = json.loads(raw)["record"]["id"]
            job = by_key[key]
            if not job.authorize(session, "include", expected):
                return False
        return session.policy(action, raw)

    by_key = {j.key: j for j in jobs}
    try:
        lab.commit_dossier(event, expected, authorize)
    except PermissionError:
        say(
            "Documents were registered but not added to portfolios. Check access and select the same files to resume."
        )
        return
    say(f"Added {len(jobs)} documents. Review changed portfolios before sharing.")
