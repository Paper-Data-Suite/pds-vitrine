"""Portfolio-level queues for trusted, synthetic desktop preparation sessions."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from typing import TextIO

from vitrine.class_reflections import select
from vitrine.dossier_export import run_packets
from vitrine.dossier_intake import Destination, distribute
from vitrine.dossier_preparation import Preparation, Work, _label, _line, edit_selected
from vitrine.dossier_responses import collect
from vitrine.dossier_review import ReviewTools, audience_matches, guided, shared_gaps
from vitrine.dossier_setup import allowed, setup
from vitrine.models import ClassQualifiedStudentRef
from vitrine.storage.dossier_records import (
    REQUIRED,
    Body,
    Change,
    Draft,
    check,
    identity,
    link,
    text,
)
from vitrine.storage.errors import VitrineStorageError
from vitrine.storage.serialization import canonical_json_bytes as encode
from vitrine.subject_services import resolve_roster_student

SLOTS = {
    "student_response": "student work",
    "assessment_prompt": "prompt",
    "rubric": "rubric",
    "scoring_context": "scoring information",
}
QUEUES = {
    "N": "Needs attention",
    "U": "Review again · Sharing rules changed",
    "W": "Missing work",
    "P": "Missing prompt",
    "R": "Missing rubric",
    "D": "Missing details",
    "S": "Missing scoring information",
    "C": "Review changes",
    "V": "Ready for review",
    "X": "Exceptions",
    "A": "All",
}
State = tuple[int, str]


@dataclass(frozen=True)
class PortfolioRow:
    key: str
    course: str
    name: str
    status: str
    notes: tuple[str, ...]
    queues: frozenset[str]
    responses: tuple[Work, ...]
    supporting: tuple[Work, ...]
    destination: Destination | None = None

    def signature(self) -> tuple[object, ...]:
        return (
            self.key,
            self.course,
            self.name,
            self.status,
            self.notes,
            self.queues,
            tuple(w.item for w in self.responses + self.supporting),
        )


def _row(
    session: Preparation,
    expected: State,
    draft: Draft,
    ident: Body,
    tools: ReviewTools | None,
) -> PortfolioRow | None:
    scope = draft.scope
    lab = session.lab
    state = draft.state
    request = dict(
        workspace=lab.transaction,
        scope=scope,
        actor=asdict(session.actor),
        authority_id=session.authority_id,
        authority_revision=session.authority_revision,
        purpose="institutional_evidence",
        state_revision=expected[0],
        state_sha256=expected[1],
    )
    if session.policy("inspect_dashboard", encode(request)) is not True:
        return None
    key = scope["profile_binding_id"]
    ref = ClassQualifiedStudentRef(
        class_id=ident["class_link"]["id"],
        school_year=ident["year"]["id"],
        student_id=ident["student"]["id"],
    )
    course = _line(text(f"{ref.class_id} · {ref.school_year}"))
    name = "Student unavailable"

    def blocked(reason: str) -> PortfolioRow:
        return PortfolioRow(
            key, course, name, reason, (), frozenset(("X", "N")), (), ()
        )

    try:
        check(identity(state.records, scope) == ident)
        resolved = resolve_roster_student(lab.root, ref)
        student = resolved.student
        if (
            resolved.status != "resolvable"
            or student is None
            or student.class_id != ref.class_id
        ):
            raise ValueError
        name = _line(
            text(f"{student.first_name} {student.last_name} ({student.student_id})")
        )
    except (KeyError, ValueError):
        return blocked("Check roster")
    items = state.included(scope)
    responses = []
    supporting = []
    contexts = {c["item_ref"]["id"]: c for c in state.rows("assessment_context", scope)}
    missing_details = []
    try:
        for item_id, item in items.items():
            context = contexts.get(item_id)
            if (
                session.policy(
                    "inspect_assessment",
                    encode(
                        dict(
                            **request,
                            item=link(item),
                            context=link(context) if context else None,
                        )
                    ),
                )
                is not True
            ):
                return blocked("Check permissions")
            state.resolve(item)
            if context:
                state.context(context, context)
            response = item["role"] == "student_response"
            if not context or (response and context["task"]["state"] != "known"):
                missing_details.append(SLOTS.get(item["role"], "supporting document"))
            work = Work(draft, course, name, item_id, context, "")
            if response:
                responses.append(work)
            elif not context:
                supporting.append(work)
    except (KeyError, ValueError):
        return blocked("Check original or linked evidence")
    if (
        len(items) > 100
        or sum(state.resolve(item)["byte_length"] for item in items.values())
        > 256 * 1024 * 1024
    ):
        return blocked("Review portfolio size")
    reviews = state.rows("preparation_review", scope)
    changed = False
    current = False
    if reviews:
        review = reviews[0]
        try:
            lab._authorize_record(
                session.policy, "check_review", Change(encode(review)), expected
            )
            current = state.is_current(scope, review["review_input_sha256"])
            if current:
                lab._authorize_items(session.policy, review, expected)
        except PermissionError:
            return blocked("Check permissions")
        if current and tools:
            try:
                changed = not audience_matches(
                    session, tools, draft, expected, review, contexts
                )
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                AttributeError,
                RuntimeError,
            ):
                return blocked("Check sharing permissions")
            current = not changed
    gaps = [
        role for role in REQUIRED if not any(i["role"] == role for i in items.values())
    ]
    notes = []
    queues = set()
    if gaps:
        notes.append(
            ("Acknowledged gaps" if current else "Missing")
            + " · "
            + ", ".join(SLOTS[r] for r in gaps)
        )
    if current:
        status = "Reviewed"
    else:
        queues.add("N")
        for code, role in (
            ("W", "student_response"),
            ("P", "assessment_prompt"),
            ("R", "rubric"),
            ("S", "scoring_context"),
        ):
            if role in gaps:
                queues.add(code)
        if missing_details:
            queues.add("D")
            notes.append("Add details for " + ", ".join(dict.fromkeys(missing_details)))
        if reviews:
            queues.add("C")
            status = (
                "Review changes"
                if reviews[0]["decision"] == "prepare"
                else "Revision requested"
            )
            if changed:
                queues.add("U")
                status = "Review again · Sharing rules changed"
        elif gaps or missing_details:
            status = "Incomplete"
        else:
            status = "Ready for review"
        if not gaps and not missing_details:
            queues.add("V")
    return PortfolioRow(
        key,
        course,
        name,
        status,
        tuple(notes),
        frozenset(queues),
        tuple(responses),
        tuple(supporting),
        Destination(draft, course, name),
    )


def _dashboard(
    session: Preparation, tools: ReviewTools | None = None, key: str | None = None
) -> tuple[State, tuple[PortfolioRow, ...]]:
    lab = (
        session.lab.dashboard_session() if session.lab._session is None else session.lab
    )
    with lab.locked():
        _, expected, state = lab._verified_view(focus=frozenset([key]) if key else None)
        result = []
        for (kind, _), binding in state.heads.items():
            if kind != "institutional_binding" or (
                key and binding["scope"]["profile_binding_id"] != key
            ):
                continue
            draft = Draft(
                state,
                binding["scope"],
                session.actor,
                session.now,
                session.authority_id,
                session.authority_revision,
            )
            row = _row(session, expected, draft, binding["identity"], tools)
            if row:
                result.append(row)
        return expected, tuple(sorted(result, key=lambda r: (r.course, r.name, r.key)))


def run_dashboard(
    session: Preparation,
    *,
    read: Callable[[str], str],
    output: TextIO,
    review: ReviewTools | None = None,
) -> None:
    """Filter once across classes. Reload after each edit without silently expanding scope."""

    session = replace(session, lab=session.lab.dashboard_session())

    def say(line: str) -> None:
        print(line, file=output)

    try:
        pending: set[str] = set()
        chosen: tuple[str, ...] = ()
        while True:
            expected, rows = _dashboard(session, review)
            for row in rows:
                if (
                    row.key in pending
                    and row.course in chosen
                    and row.status != "Reviewed"
                ):
                    say(f"Pending · {row.course} · {row.name} · {row.status}")
            pending.clear()
            courses = tuple(sorted({r.course for r in rows}))
            say("Portfolio readiness")
            can_create = allowed(session, expected, "inspect_setup")
            if can_create:
                say("M. Create missing portfolios from class rosters")
            if not courses:
                say("No accessible portfolios.")
                if (
                    can_create
                    and read("M to set up portfolios, Enter to return: ")
                    .strip()
                    .upper()
                    == "M"
                ):
                    setup(session, expected, read, say)
                    continue
                return
            if not chosen:
                chosen = courses
                if len(courses) > 1:
                    for n, course in enumerate(courses, 1):
                        say(f"{n}. {course}")
                    answer = read("Classes (1,3 or ALL, Enter to return): ")
                    if can_create and answer.strip().upper() == "M":
                        setup(session, expected, read, say)
                        chosen = ()
                        continue
                    chosen = select(answer, courses)
                    if not chosen:
                        return
            group = tuple(r for r in rows if r.course in chosen)
            if not group:
                return
            say(
                f"{len(group)} {'portfolio' if len(group) == 1 else 'portfolios'} · {sum(r.status == 'Reviewed' for r in group)} reviewed"
            )
            for code, title in QUEUES.items():
                count = sum(code in r.queues for r in group)
                if code == "A" or count:
                    say(f"{code}. {title} ({len(group) if code == 'A' else count})")
            packets = tuple(
                r.destination for r in group if r.status == "Reviewed" and r.destination
            )
            if review and packets:
                say(f"E. Preview and export reviewed portfolios ({len(packets)})")
            if session.intake and session.intake.assessments:
                say("I. Add student work by assessment")
            choice = read("Choose a list, or Enter to return: ").strip().upper()
            if choice == "I" and session.intake and session.intake.assessments:
                collect(
                    session,
                    session.intake,
                    group,
                    expected,
                    lambda: _dashboard(session, review),
                    read,
                    say,
                )
                continue
            if choice == "M" and can_create:
                setup(session, expected, read, say)
                chosen = ()
                continue
            if choice == "U" and review:
                changed_rows = tuple(r for r in group if "U" in r.queues)
                if changed_rows:
                    pending = guided(
                        session,
                        review,
                        changed_rows,
                        lambda key: _dashboard(session, review, key),
                        read,
                        say,
                    )
                continue
            if choice == "E" and review and packets:
                try:
                    run_packets(session, review, packets, expected, read, say)
                except (
                    PermissionError,
                    ValueError,
                    KeyError,
                    OSError,
                    VitrineStorageError,
                ):
                    say(
                        "Export stopped. Only locations already marked verified may be used. Check access and review status."
                    )
                    return
                continue
            if not choice:
                return
            shown = tuple(r for r in group if choice == "A" or choice in r.queues)
            if not shown:
                say("No matching portfolios.")
                continue
            for n, r in enumerate(shown, 1):
                say(" · ".join((str(n), r.course, r.name, r.status, *r.notes)))
            can_add = bool(session.intake and session.intake.files) and any(
                r.destination for r in shown
            )
            can_edit = any(r.responses for r in shown)
            can_support = any(r.supporting for r in shown)
            queue = tuple(
                r
                for r in shown
                if r.destination
                and r.status != "Reviewed"
                and r.destination.draft.state.included(r.destination.draft.scope)
            )
            if not (can_edit or can_support or can_add or (review and queue)):
                say("Check the roster, access or original work before editing.")
                continue
            actions = []
            common = shared_gaps(queue) if review else {}
            if review and queue:
                actions.append(f"G. Guided review ({len(queue)})")
            if common:
                actions.append("H. Review with shared explanations")
            if can_edit:
                actions.append("Select portfolios (1,3 or ALL)")
            if can_add:
                actions.append("B. Attach a shared prompt or rubric")
            if can_support:
                actions.append("F. Supporting document details")
            answer = read("   ".join(actions) + "   Enter to return: ").strip()
            if not answer:
                return
            shared = answer.upper() == "H" and bool(common)
            if (answer.upper() == "G" or shared) and review and queue:
                pending = guided(
                    session,
                    review,
                    queue,
                    lambda key: _dashboard(session, review, key),
                    read,
                    say,
                    shared=shared,
                )
                continue
            support = can_support and answer.upper() == "F"
            bulk = can_add and answer.upper() == "B"
            if support or bulk:
                answer = read("Which portfolios? (1,3 or ALL): ")
            selected = select(answer, shown)
            if not selected:
                continue

            def refresh() -> None:
                latest, fresh = _dashboard(session, review)
                check(
                    latest == expected
                    and [r.signature() for r in fresh] == [r.signature() for r in rows]
                )

            if bulk and session.intake:
                targets = tuple(r.destination for r in selected if r.destination)
                if len(targets) < len(selected):
                    say("Portfolios with exceptions are excluded.")
                if targets:
                    distribute(
                        session, session.intake, targets, expected, read, say, refresh
                    )
                continue
            work = tuple(
                w for r in selected for w in (r.supporting if support else r.responses)
            )
            if not work:
                say("No matching documents to edit.")
                continue

            if support:
                if len(work) > 250:
                    say("Select fewer portfolios.")
                    continue
                for w in work:
                    role = w.draft.state.included(w.draft.scope)[w.item]["role"]
                    say(
                        f"{w.course} · {w.name} · {SLOTS.get(role, 'supporting document')}"
                    )
                task = read(
                    "Shared assignment for these documents (Enter to cancel): "
                ).strip()
                if not task or not task.isprintable():
                    continue
                changes = [w.edit({"task": task}) for w in work]
                change = Change.group([c for c in changes if c])
                if read(
                    f"Save {task} on {len(work)} supporting documents? [y/N] "
                ).strip().lower() in ("yes", "y"):
                    refresh()
                    session.lab.commit_dossier(change, expected, session.policy)
                    say(f"Saved {len(work)} supporting documents.")
                continue
            if any(len(r.responses) != 1 for r in selected):
                for i, w in enumerate(work, 1):
                    say(f"{i}. {_label(w)}")
                work = select(read("Choose responses (1,3 or ALL): "), work)
            if not work:
                continue
            if len(work) > 250 or any(
                sum(_label(v) == _label(w) for r in group for v in r.responses) > 1
                for w in work
            ):
                say(
                    "Select up to 250 distinguishable responses. Check duplicate labels first."
                )
                continue
            edit_selected(session, expected, work, read, say, refresh)
    except (ValueError, KeyError, PermissionError):
        say("Check access, roster and evidence. Reopen the dashboard before retrying.")
    except (OSError, VitrineStorageError):
        say("Could not verify saved work. Reopen and check portfolios before retrying.")
