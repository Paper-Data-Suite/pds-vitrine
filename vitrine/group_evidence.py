"""Shared evidence choices and read-only next steps for authenticated classes."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import TextIO

from vitrine.class_batch import Batch, ReviewChanged, same_roster
from vitrine.class_edits import Edit, _Gate
from vitrine.class_readiness import describe_context
from vitrine.class_reflections import select
from vitrine.curation_services import (
    CurationWorkflowError,
    _Context,
    _direct_selection_records,
    _portfolio_context,
    _require_current_source,
    _require_fresh_selection_intent,
    _validated_projections,
)
from vitrine.identity_state import collect_identity_state_issues, project_identity_state
from vitrine.menu_interactions import confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import (
    ActorAttribution,
    ClassQualifiedStudentRef,
    PortfolioCandidate,
    VitrineRecord,
)
from vitrine.portfolio_setup import PortfolioSetupProfileChoice, _choices
from vitrine.storage import VitrineStorageError, load_current_records_with_state
from vitrine.subject_services import list_roster_students
from vitrine.teacher_session import TeacherSession


@dataclass(frozen=True)
class Option:
    ref: ClassQualifiedStudentRef
    context: _Context
    candidate: PortfolioCandidate
    edit: Edit
    label: str
    single: bool


def review_group(
    session: TeacherSession,
    group: tuple[tuple[str, str], ...],
    profile: PortfolioSetupProfileChoice,
    *,
    readiness: bool,
    read: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
    def say(line: str) -> None:
        print(line, file=output)

    root = session._root
    login = session._login
    if login is None:
        raise ReviewChanged
    actor = ActorAttribution(
        actor_kind="authorized_adult",
        actor_id=login.principal,
        owning_system="local",
        role_snapshot="teacher",
    )
    section = ""
    heading = "Portfolio readiness"
    if not readiness:
        sections = tuple(s for s in profile.sections if s.obligation != "prohibited")
        for i, s in enumerate(sections, 1):
            say(f"{i}. {s.label}")
        picked = select(read("Choose a section or press Enter to cancel: "), sections)
        if len(picked) != 1:
            return
        section = picked[0].section_id
        heading = "Select evidence · " + picked[0].label
    state, records = load_current_records_with_state(root)
    revision = state.state_revision
    profiles, curation = _validated_projections(records)
    if profile not in _choices(profiles):
        raise ReviewChanged
    identity = project_identity_state(records)
    if collect_identity_state_issues(identity):
        raise ReviewChanged
    rosters = {
        (c, y): list_roster_students(root, class_id=c, school_year=y) for c, y in group
    }
    window: list[tuple[int, int]] = []
    batch = session._batch(window)

    def unchanged() -> bool:
        return all(same_roster(root, c, y, rows) for (c, y), rows in rosters.items())

    def scope() -> bool:
        for (c, y), rows in rosters.items():
            if not session._decision(c, y, "list_class", revision, window=window):
                return False
            if not session._decision(
                c, y, "list_setup", revision, profile=profile, window=window
            ):
                return False
            if not session._decision(
                c,
                y,
                "review_readiness" if readiness else "review_select_evidence",
                revision,
                tuple(r.student_id for r in rows),
                profile=profile,
                window=window,
            ):
                return False
        return True

    def permit(ref: ClassQualifiedStudentRef, action: str, edit: Edit) -> str | None:
        return session._decision(
            ref.class_id,
            ref.school_year,
            action,
            revision,
            (ref.student_id,),
            edit=edit,
            profile=profile,
            window=window,
        )

    if not scope():
        raise ReviewChanged
    visible: list[tuple[ClassQualifiedStudentRef, str, Edit]] = []
    options: list[Option] = []
    report = []
    active = {a.candidate_id for a in curation.active_selections()}
    for (course, year), rows in rosters.items():
        reasons: dict[str, list[str]] = defaultdict(list)
        counts = Counter(r.student_id for r in rows)
        for row in rows:
            sid = row.student_id
            ref = ClassQualifiedStudentRef(
                class_id=course, school_year=year, student_id=sid
            )
            name = f"{row.first_name} {row.last_name} ({sid})"
            subject = identity.current_subject_for_reference(ref)
            if (
                row.class_id != course
                or counts[sid] != 1
                or not subject
                or len(identity.current_links(subject)) != 1
            ):
                reasons["Check student links"].append(name)
                continue
            owned = [
                p for p in profiles.portfolios if p.portfolio_subject_id == subject
            ]
            matches = [
                (p, b)
                for p in owned
                if (b := profiles.active_binding(p.portfolio_id))
                and b.profile_revision == profile.reference
            ]
            if len(matches) != 1:
                reasons[
                    "Check portfolio setup" if owned else "Create portfolio"
                ].append(name)
                continue
            p, b = matches[0]
            pid = p.portfolio_id
            ctx = _portfolio_context(records, revision, profiles, curation, pid)
            if readiness:
                detail = Edit(
                    "portfolio_readiness",
                    sid,
                    subject,
                    pid,
                    b.profile_binding_id,
                    "",
                    None,
                    None,
                    None,
                    None,
                )
                if not permit(ref, "portfolio_readiness", detail):
                    reasons["Access unavailable"].append("")
                    continue
                visible.append((ref, "portfolio_readiness", detail))
                try:
                    status = describe_context(root, ctx)
                    reasons[status.action].append(name)
                except (ValueError, RuntimeError, OSError, VitrineStorageError):
                    reasons["Check portfolio individually"].append(name)
                continue
            items = [
                item
                for item in curation.candidates
                if item.portfolio_id == pid
                and item.portfolio_subject_id == subject
                and item.profile_binding_id == b.profile_binding_id
                and item.profile_revision == profile.reference
                and section in item.eligible_section_ids
            ]
            if not items:
                reasons["No matching work"].append(name)
                continue
            choices = []
            for item in items:
                edit = Edit(
                    "select_evidence",
                    sid,
                    subject,
                    pid,
                    b.profile_binding_id,
                    section,
                    item.candidate_id,
                    None,
                    None,
                    None,
                )
                if not permit(ref, "preview_select_evidence", edit):
                    break
                choices.append(
                    Option(
                        ref,
                        ctx,
                        item,
                        edit,
                        f"{course} · {year} · {name} — {item.display_snapshot}",
                        len(items) == 1,
                    )
                )
            if len(choices) != len(items):
                reasons["Access unavailable"].append("")
                continue
            visible.extend(
                (ref, "preview_select_evidence", opt.edit) for opt in choices
            )
            if any(item.candidate_id in active for item in items):
                reasons["Already selected"].append(name)
                continue
            if any(
                item.condition_state != "ready_for_consideration" for item in items
            ) or len(
                {item.display_snapshot.strip().casefold() for item in items}
            ) != len(items):
                reasons["Review individually"].append(name)
                continue
            try:
                for item in items:
                    _require_current_source(root, item)
                    _require_fresh_selection_intent(
                        ctx, item, (section,), (), stage="direct_selection"
                    )
            except CurationWorkflowError:
                reasons["Check source or section"].append(name)
                continue
            options.extend(choices)
            reasons["One match" if len(items) == 1 else "Choose one"].append(name)
        report.append((course, year, reasons))

    def current() -> bool:
        return (
            scope()
            and all(permit(ref, action, edit) for ref, action, edit in visible)
            and unchanged()
            and batch.valid()
        )

    def refresh() -> None:
        batch.begin()
        if load_current_records_with_state(root)[0] != state or not current():
            raise ReviewChanged

    refresh()
    say(heading + " · " + profile.label)
    for c, y, groups in report:
        say(f"{c} · {y}")
        for reason, names in groups.items():
            say(f"  {len(names)} · {reason}")
            if readiness and reason not in (
                "Complete",
                "Ready to build",
                "Ready to update",
                "Access unavailable",
            ):
                say("    " + ", ".join(names))
    if readiness:
        say(
            "Read only. Selected work still needs placement before it can appear in a portfolio."
        )
        return
    if not options:
        say("No new items available for this section.")
        return
    for i, opt in enumerate(options, 1):
        say(f"{i}. {'Single' if opt.single else 'Choose'} · {opt.label}")
    raw = read(
        "ALL for single matches only, or item numbers (1,3). Enter cancels: "
    ).strip()
    chosen = (
        tuple(o for o in options if o.single)
        if raw.casefold() == "all"
        else select(raw, tuple(options))
    )
    if not chosen or len({o.ref for o in chosen}) != len(chosen):
        say("Nothing saved. Choose at most one item per student by number.")
        return

    details = False

    def toggle(response: str) -> bool:
        nonlocal details
        if response.strip().casefold() != "d":
            return False
        details = not details
        return True

    def review() -> None:
        refresh()
        say(f"{heading} · {len(chosen)} items")
        say(profile.label)
        for c, y in group:
            selected = [
                o for o in chosen if (o.ref.class_id, o.ref.school_year) == (c, y)
            ]
            say(
                f"{c} · {y} · {len(selected)} selected of {len(rosters[c, y])} students"
            )
            if details:
                for option in selected:
                    say(option.label)
        say("D. Hide details" if details else "D. Review students and work")
        say("This selects work for review. Nothing is placed or shared.")

    if not confirm_exact_phrase(
        expected_phrase="SELECT EVIDENCE",
        input_fn=read,
        output=output,
        clear_fn=clear_fn,
        render_review=review,
        handle_review_action=toggle,
    ):
        return
    refresh()
    additions: list[VitrineRecord] = []
    for opt in chosen:

        def check(
            action: str,
            rev: int,
            ids: tuple[str, ...],
            item: Edit | None,
            choice: Option = opt,
        ) -> str | None:
            if (
                rev != revision
                or ids != (choice.ref.student_id,)
                or item != choice.edit
            ):
                return None
            return permit(choice.ref, action, choice.edit)

        additions.extend(
            _direct_selection_records(
                root,
                opt.context,
                opt.candidate.candidate_id,
                actor,
                (section,),
                _Gate(opt.edit, actor, revision, check),
            )
        )

    def final_check() -> bool:
        if not scope():
            return False
        for option in chosen:
            if not permit(option.ref, "preview_select_evidence", option.edit):
                return False
        for option in chosen:
            if not permit(option.ref, "select_evidence", option.edit):
                return False
        for option in chosen:
            _require_current_source(root, option.candidate)
        return True

    # Preserve the validity windows for the authority references in the prepared records.
    Batch(lambda: None, batch.valid).save(
        root, state, tuple(additions), final_check, unchanged
    )
    say(f"Selected {len(chosen)} items. Check readiness for next steps.")
