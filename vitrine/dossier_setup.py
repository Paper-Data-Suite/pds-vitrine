"""Preview missing class portfolios in the isolated teacher dashboard."""

from collections.abc import Callable
from dataclasses import asdict

from pds_core.class_metadata import ClassMetadataError
from pds_core.rosters import RosterError

from vitrine.class_reflections import select
from vitrine.dossier_preparation import Preparation, _line
from vitrine.identity_state import project_identity_state
from vitrine.models import (
    ClassQualifiedStudentRef,
    Portfolio,
    PortfolioSubjectClassLink,
)
from vitrine.storage.dossier_records import (
    Body,
    Change,
    Draft,
    Projection,
    check,
    encode,
    new_records,
    roster_scope,
    student_digest,
    text,
)
from vitrine.subject_services import list_linkable_classes, list_roster_students

Course = tuple[str, str]


def allowed(
    s: Preparation, expected: tuple[int, str], action: str, **details: object
) -> bool:
    return (
        s.policy(
            action,
            encode(
                dict(
                    workspace=s.lab.transaction,
                    actor=asdict(s.actor),
                    authority_id=s.authority_id,
                    authority_revision=s.authority_revision,
                    purpose="institutional_evidence",
                    state_revision=expected[0],
                    state_sha256=expected[1],
                    **details,
                )
            ),
        )
        is True
    )


def available(s: Preparation, expected: tuple[int, str]) -> tuple[Course, ...]:
    if not allowed(s, expected, "inspect_setup"):
        return ()
    return tuple(
        (course, year)
        for course, year in list_linkable_classes(s.lab.root)
        if allowed(
            s, expected, "inspect_class_roster", class_id=course, school_year=year
        )
    )


def proposal(
    s: Preparation, state: Projection, ref: ClassQualifiedStudentRef, fingerprint: str
) -> Body:
    scope = roster_scope(ref)
    records = state.records + new_records(state.records, ref, s.actor, s.now)
    draft = Draft(
        Projection(records), scope, s.actor, s.now, s.authority_id, s.authority_revision
    )
    row = draft.activate().row()
    row["creation"] = dict(student=asdict(ref), roster_digest=fingerprint)
    return row


def status(state: Projection, ref: ClassQualifiedStudentRef) -> str:
    links = [r for r in state.records if isinstance(r, PortfolioSubjectClassLink)]
    matching = [r for r in links if r.student_reference == ref]
    if not matching:
        return "Create"
    sid = matching[0].portfolio_subject_id
    if (
        len([r for r in links if r.portfolio_subject_id == sid]) == len(matching) == 1
        and len(
            [
                r
                for r in state.records
                if isinstance(r, Portfolio) and r.portfolio_subject_id == sid
            ]
        )
        == 1
        and project_identity_state(state.records).current_links(sid) == tuple(matching)
    ):
        return "Keep"
    return "Check student links"


def setup(
    s: Preparation,
    expected: tuple[int, str],
    read: Callable[[str], str],
    say: Callable[[str], None],
) -> None:
    try:
        courses = available(s, expected)
        if not courses:
            say("No class rosters available. Check class details and permissions.")
            return
        _preview(s, expected, courses, read, say)
    except (RosterError, ClassMetadataError):
        say("Check class details and rosters, then preview again.")


def _preview(
    s: Preparation,
    expected: tuple[int, str],
    courses: tuple[Course, ...],
    read: Callable[[str], str],
    say: Callable[[str], None],
) -> None:
    for n, (course, year) in enumerate(courses, 1):
        say(f"{n}. {_line(text(course))} · {_line(text(year))}")
    chosen = select(read("Set up classes (1,3 or ALL, Enter to cancel): "), courses)
    if not chosen:
        return
    with s.lab.locked():
        _, current, state = s.lab._verified_view()
        check(current == expected)
    rows = []
    snapshots = {}
    say(
        "Preview · Each class gets separate portfolios. Existing portfolios stay unchanged."
    )
    for course, year in chosen:
        say(f"{_line(course)} · {year}")
        check(
            allowed(
                s, expected, "inspect_class_roster", class_id=course, school_year=year
            )
        )
        students = list_roster_students(s.lab.root, class_id=course, school_year=year)
        snapshots[course, year] = students
        for student in students:
            check(student.class_id == course)
            ref = ClassQualifiedStudentRef(
                class_id=course, student_id=student.student_id, school_year=year
            )
            if not allowed(s, expected, "inspect_portfolio_setup", student=asdict(ref)):
                say("Skip · Check access")
                continue
            label = _line(
                text(f"{student.first_name} {student.last_name} ({student.student_id})")
            )
            result = status(state, ref)
            if result == "Create":
                try:
                    row = proposal(s, state, ref, student_digest(student))
                except ValueError:
                    result = "Check student links"
                else:
                    rows.append(row)
            say(f"{result} · {label}")
    if not rows:
        say("No new portfolios to create.")
        return
    if len(rows) > 250 or len(Change.group(rows).raw) > 1000000:
        say("Select fewer classes at a time.")
        return
    noun = "portfolio" if len(rows) == 1 else "portfolios"
    if read(
        f"Create {len(rows)} missing {noun} for these students? [y/N] "
    ).strip().lower() not in ("y", "yes"):
        say("No portfolios created.")
        return
    if not set(chosen).issubset(available(s, expected)) or any(
        students != list_roster_students(s.lab.root, class_id=c, school_year=y)
        for (c, y), students in snapshots.items()
    ):
        say("Classes changed. Preview again.")
        return
    for row in rows:
        check(
            allowed(
                s,
                expected,
                "inspect_portfolio_setup",
                student=row["creation"]["student"],
            )
        )
    s.lab.commit_dossier(Change.group(rows), expected, s.policy)
    say(f"Created {len(rows)} {noun}. Open Missing work to continue.")
