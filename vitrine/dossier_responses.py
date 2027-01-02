"""Teacher-confirmed responses from trusted fictional assessment manifests."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
from typing import TYPE_CHECKING

from .dossier_intake import MEDIA, Copy, Intake, Original, Submission, _plan
from .dossier_preparation import Preparation, Work
from .dossier_setup import allowed
from .models import ClassQualifiedStudentRef
from .storage.dossier_records import Change, check, identifier, task_name, text
from .storage.local_custody import _read

if TYPE_CHECKING:
    from .dossier_dashboard import PortfolioRow

State = tuple[int, str]


def _ref(row: PortfolioRow) -> ClassQualifiedStudentRef:
    if not row.destination:
        raise ValueError
    draft = row.destination.draft
    ident = draft.state.binding(draft.scope)["identity"]
    return ClassQualifiedStudentRef(
        class_id=ident["class_link"]["id"],
        school_year=ident["year"]["id"],
        student_id=ident["student"]["id"],
    )


def _choose(
    matches: list[Submission], read: Callable[[str], str], say: Callable[[str], None]
) -> Submission | None:
    labels = [text(m.label) for m in matches]
    check(all(label.isprintable() and label == label.strip() for label in labels))
    if len(matches) == 1:
        return matches[0]
    if len(set(labels)) != len(labels):
        return None
    for i, label in enumerate(labels, 1):
        say(f"{i}. {label}")
    answer = read("Which submission belongs in this portfolio? Enter to skip: ").strip()
    return next((m for i, m in enumerate(matches, 1) if str(i) == answer), None)


def _job(
    s: Preparation,
    intake: Intake,
    row: PortfolioRow,
    source: Submission,
    title: str,
    assessment_id: str | None,
    expected: State,
) -> Copy:
    path = source.path
    check(
        path.parent == s.lab.root.parent / "fictional-inputs"
        and path not in intake.files
    )
    media = MEDIA[path.suffix.lower()]
    if not row.destination or _ref(row) != source.student:
        raise ValueError
    d = row.destination.draft
    included = d.state.included(d.scope)
    check(len(included) < 100)
    data, stamp = _read(path, 32 * 1024 * 1024 + 1)
    check(
        bool(data)
        and sha256(data).hexdigest() == source.sha256
        and intake.inspect(data, media) is True
    )
    check(
        len(data) + sum(d.state.resolve(a)["byte_length"] for a in included.values())
        <= 256 * 1024 * 1024
    )
    f = Original(
        "student_response", path, media, source.sha256, stamp, title, assessment_id
    )
    job = _plan(s, row.destination, f, expected)
    if job is None:
        raise ValueError
    check(
        not any(
            e["sha256"] == source.sha256 and k != job.key
            for k, e in d.state.evidence.items()
        )
    )
    return job


def _save(
    s: Preparation, intake: Intake, expected: State, jobs: list[Copy], title: str
) -> None:
    for job in jobs:
        job.original.verify()
        check(job.authorize(s, "confirm", expected))
    for job in jobs:
        expected = job.register(s, intake, expected)
    with s.lab.locked():
        _, current, state = s.lab._verified_view()
        check(current == expected)
    records = []
    by_key = {j.key: j for j in jobs}
    for job in jobs:
        draft = replace(job.work.draft, state=state)
        change = draft.include(job.key, job.key, 1, "student_response")
        state.apply(change)
        work = Work(draft, job.work.course, job.work.name, job.key, None, "")
        context = work.edit({"task": title})
        if context is None:
            raise ValueError
        item = change.row()
        if job.original.assessment_id is not None:
            item["assessment_id"] = job.original.assessment_id
        records.extend([item, context])

    def authorize(action: str, raw: bytes) -> bool:
        if action == "curate_local":
            job = by_key[json.loads(raw)["record"]["id"]]
            job.original.verify()
            if not job.authorize(s, "include", expected):
                return False
        return s.policy(action, raw)

    s.lab.commit_dossier(Change.group(records), expected, authorize)


def collect(
    s: Preparation,
    intake: Intake,
    group: tuple[PortfolioRow, ...],
    expected: State,
    reload_rows: Callable[[], tuple[State, tuple[PortfolioRow, ...]]],
    read: Callable[[str], str],
    say: Callable[[str], None],
) -> None:
    visible = {_ref(r) for r in group if r.destination}
    choices = [
        a
        for a in intake.assessments
        if any(m.student in visible for m in a.submissions)
        and allowed(
            s,
            expected,
            "inspect_assessment_list",
            title=a.title,
            assessment_id=a.assessment_id,
        )
    ]
    if not choices:
        say("No assessments match these portfolios.")
        return
    ids = [identifier(a.assessment_id) for a in choices if a.assessment_id is not None]
    if len(set(ids)) != len(ids):
        say("An assignment appears twice. Check the assessment list before importing.")
        return
    if len({task_name(a.title) for a in choices}) != len(choices):
        say(
            "Two assessments have the same name. Give each a distinct title before importing."
        )
        return
    for n, a in enumerate(choices, 1):
        check(
            text(a.title).isprintable()
            and a.title.strip() == a.title
            and len(a.title) <= 120
        )
        say(f"{n}. {a.title}")
    answer = read("Assessment number, or Enter to cancel: ").strip()
    chosen = next((a for n, a in enumerate(choices, 1) if answer == str(n)), None)
    if chosen is None:
        return
    say(f"{chosen.title} · Add new work only. Earlier work and scores stay unchanged.")
    jobs = []
    unmatched = sum(m.student not in visible for m in chosen.submissions)
    if unmatched:
        say(f"Outside this selection or unavailable · {unmatched} skipped")
    for row in group:
        label = f"{row.course} · {row.name}"
        if not row.destination:
            say(f"{label} · Check portfolio access or roster")
            continue
        if not allowed(
            s,
            expected,
            "inspect_submissions",
            scope=row.destination.draft.scope,
            title=chosen.title,
            assessment_id=chosen.assessment_id,
        ):
            say(f"{label} · Check permissions")
            continue
        matches = [m for m in chosen.submissions if m.student == _ref(row)]
        if not matches:
            say(f"{label} · No submission")
            continue
        draft = row.destination.draft
        conflict = draft.state.assessment_conflict(
            draft.scope, chosen.title, chosen.assessment_id
        )
        if conflict:
            if conflict == "recorded":
                prior = next(
                    r
                    for r in draft.state.rows("local_association", draft.scope)
                    if r.get("assessment_id") == chosen.assessment_id
                )
                conflict = (
                    "Already added"
                    if prior["decision"] == "include"
                    and all(m.sha256 == prior["evidence_sha256"] for m in matches)
                    else "Earlier attempt kept. No replacement made"
                )
                if prior["decision"] == "remove":
                    conflict = "Previously removed. No work restored"
            else:
                conflict = {
                    "missing_id": "Check assignment details before adding more work",
                    "untitled": "Add the earlier assignment title first",
                    "same_title": "Check matching assignment titles",
                }[conflict]
            say(f"{label} · {conflict}")
            continue
        say(label)
        try:
            source = _choose(matches, read, say)
            if not source:
                say("Skipped · Check submission labels or choose one later")
                continue
            if any(
                m.student != source.student
                and (m.sha256 == source.sha256 or m.path == source.path)
                for a in intake.assessments
                for m in a.submissions
            ):
                say("Skipped · Same document assigned to different students")
                continue
            jobs.append(
                _job(
                    s, intake, row, source, chosen.title, chosen.assessment_id, expected
                )
            )
            say(f"Add · {source.label}")
            if row.responses:
                say(f"Earlier submissions kept · {len(row.responses)}")
            if row.status == "Reviewed":
                say("Review again after adding work. Earlier packets stay unchanged.")
        except (KeyError, ValueError, OSError):
            say("Skipped · Check the document and permissions")
    if not jobs:
        say("No new work to add.")
        return
    if len(jobs) > 125:
        say("Select fewer classes. Up to 125 responses at once.")
        return
    if read(
        f"Add {len(jobs)} submissions for {chosen.title}? [y/N] "
    ).strip().lower() not in ("y", "yes"):
        say("Cancelled. Nothing saved.")
        return
    current, rows = reload_rows()
    selected = {r.key for r in group}
    check(
        current == expected
        and [r.signature() for r in rows if r.key in selected]
        == [r.signature() for r in group]
    )
    check(
        allowed(
            s,
            expected,
            "inspect_assessment_list",
            title=chosen.title,
            assessment_id=chosen.assessment_id,
        )
    )
    check(
        all(
            allowed(
                s,
                expected,
                "inspect_submissions",
                scope=j.work.draft.scope,
                title=chosen.title,
                assessment_id=chosen.assessment_id,
            )
            for j in jobs
        )
    )
    try:
        _save(s, intake, expected, jobs, chosen.title)
    except (ValueError, KeyError, OSError):
        say(
            "Save interrupted. Reopen to check portfolios. Retained originals can be reused with the same assessment."
        )
        return
    say(f"Added student work to {len(jobs)} portfolios. Review before sharing.")
