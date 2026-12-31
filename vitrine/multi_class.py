"""Prepare and revise a reviewed group of classes in one guarded save."""

from collections import Counter
from dataclasses import replace
from hashlib import sha256
from typing import TextIO

from vitrine.class_batch import (
    ReviewChanged,
    interrupted_message,
    prepare_class,
    same_roster,
)
from vitrine.class_edits import Edit, _Gate
from vitrine.class_reflections import select
from vitrine.curation_services import (
    CurationWorkflowError,
    _authority,
    _clock,
    _id,
    _portfolio_context,
    _validate_targets,
    _validated_projections,
)
from vitrine.group_evidence import review_group
from vitrine.identity_state import project_identity_state
from vitrine.menu_interactions import confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import (
    ActorAttribution,
    ClassQualifiedStudentRef,
    CurationAnnotation,
    CurationTargetRef,
    VitrineRecord,
)
from vitrine.portfolio_setup import (
    CreatePortfolioForStudentRequest,
    PortfolioSetupPlan,
    PortfolioSetupProfileChoice,
    _choices,
)
from vitrine.storage import (
    VitrineStorageError,
    VitrineStoragePartialSuccessError,
    load_current_records_with_state,
)
from vitrine.subject_services import list_roster_students
from vitrine.teacher_session import TeacherSession
from vitrine.workflow_context import VitrineWorkflowDependencies

Group = tuple[tuple[str, str], ...]


def _save(
    session: TeacherSession,
    group: Group,
    profile: PortfolioSetupProfileChoice,
    action: str,
    title: str,
    section: str,
    content: str,
    old: str,
    *,
    read: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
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
    state, records = load_current_records_with_state(root)
    revision = state.state_revision
    identity = project_identity_state(records)
    profiles, curation = _validated_projections(records)
    if profile not in _choices(profiles):
        raise ReviewChanged
    rosters = {
        (c, y): list_roster_students(root, class_id=c, school_year=y) for c, y in group
    }
    window: list[tuple[int, int]] = []
    batch = session._batch(window)
    creating = action == "1"
    operation = "edit_guidance" if old else "add_guidance"
    targets = (
        (CurationTargetRef(target_kind="section", target_id=section),)
        if section
        else ()
    )
    digest = sha256(content.encode()).hexdigest()
    plans: dict[ClassQualifiedStudentRef, PortfolioSetupPlan] = {}
    edits: dict[ClassQualifiedStudentRef, Edit] = {}

    def permit(
        ref: ClassQualifiedStudentRef, name: str, edit: Edit | None = None
    ) -> str | None:
        return session._decision(
            ref.class_id,
            ref.school_year,
            name,
            revision,
            (ref.student_id,),
            plan=plans.get(ref),
            edit=edit,
            profile=profile,
            window=window,
        )

    def scope() -> bool:
        for (course, year), rows in rosters.items():
            ids = tuple(r.student_id for r in rows)
            if not session._decision(
                course, year, "list_class", revision, window=window
            ) or not session._decision(
                course, year, "list_setup", revision, profile=profile, window=window
            ):
                return False
            if creating and not session._decision(
                course, year, "review_class_setup", revision, ids, window=window
            ):
                return False
            if content and not session._decision(
                course,
                year,
                "review_" + operation,
                revision,
                ids,
                profile=profile,
                window=window,
            ):
                return False
        return True

    def unchanged() -> bool:
        return all(same_roster(root, c, y, rows) for (c, y), rows in rosters.items())

    if not scope():
        raise ReviewChanged
    additions: list[VitrineRecord] = []
    summaries = []
    for (course, year), rows in rosters.items():
        skipped = Counter[str]()
        names = []
        counts = Counter(r.student_id for r in rows)
        pending = []
        existing = {}
        for row in rows:
            ref = ClassQualifiedStudentRef(
                class_id=course, school_year=year, student_id=row.student_id
            )
            subject = identity.current_subject_for_reference(ref)
            if (
                not subject
                or len(identity.current_links(subject)) != 1
                or counts[row.student_id] != 1
                or row.class_id != course
            ):
                skipped["check student links"] += 1
                continue
            owned = [
                p for p in profiles.portfolios if p.portfolio_subject_id == subject
            ]
            if creating:
                if owned:
                    skipped["already have portfolios"] += 1
                    continue
                pending.append(
                    (
                        row,
                        subject,
                        CreatePortfolioForStudentRequest(
                            student_reference=ref,
                            purpose_kind=profile.purpose_kind,
                            profile_revision=profile.reference,
                            title_snapshot=title or None,
                        ),
                    )
                )
            else:
                matches = [
                    (p, b)
                    for p in owned
                    if (b := profiles.active_binding(p.portfolio_id))
                    and b.profile_revision == profile.reference
                ]
                if len(matches) != 1:
                    skipped["check portfolio setup"] += 1
                    continue
                p, b = matches[0]
                existing[ref] = (subject, p.portfolio_id, b.profile_binding_id)
        if pending:
            prepared, new = prepare_class(root, state, records, actor, tuple(pending))
            additions.extend(new)
            for plan in prepared:
                if plan.selected_profile != profile or not plan.portfolio_subject_id:
                    raise ReviewChanged
                ref = plan.request.student_reference
                plans[ref] = plan
                existing[ref] = (
                    plan.portfolio_subject_id,
                    plan.proposed_ids.portfolio_id,
                    plan.proposed_ids.profile_binding_id,
                )
        for row in rows:
            ref = ClassQualifiedStudentRef(
                class_id=course, school_year=year, student_id=row.student_id
            )
            if ref not in existing:
                continue
            subject, pid, bid = existing[ref]
            if content:
                notes = [
                    n
                    for n in curation.annotations
                    if n.portfolio_id == pid
                    and n.profile_binding_id == bid
                    and n.target_references == targets
                    and n.target_scope == "section"
                    and n.purpose == "curator_context"
                    and curation.annotation_heads(n.annotation_id) == (n,)
                ]
                if any(n.content == content for n in notes):
                    skipped["already up to date"] += 1
                    continue
                prior = None
                if old:
                    match = [
                        n
                        for n in notes
                        if n.author == actor
                        and n.content == old
                        and n.content_format == "plain_text"
                        and n.intended_presentation_class is None
                    ]
                    if len(match) != 1:
                        skipped["instructions differ or need individual review"] += 1
                        continue
                    prior = match[0]
                edit = Edit(
                    operation,
                    row.student_id,
                    subject,
                    pid,
                    bid,
                    section,
                    None,
                    prior.annotation_id if prior else None,
                    prior.annotation_revision if prior else None,
                    digest,
                )
                if not permit(ref, "preview_" + operation, edit):
                    raise ReviewChanged
                edits[ref] = edit
                additions.append(
                    replace(
                        prior,
                        annotation_revision=prior.annotation_revision + 1,
                        predecessor_annotation_revision=prior.annotation_revision,
                        created_at=_clock(),
                        content=content,
                    )
                    if prior
                    else CurationAnnotation(
                        annotation_id=_id("annotation"),
                        annotation_revision=1,
                        portfolio_id=pid,
                        portfolio_subject_id=subject,
                        profile_binding_id=bid,
                        profile_revision=profile.reference,
                        purpose="curator_context",
                        target_scope="section",
                        target_references=targets,
                        author=actor,
                        created_at=_clock(),
                        language="en",
                        content_format="plain_text",
                        content=content,
                    )
                )
            names.append(f"{row.first_name} {row.last_name} ({row.student_id})")
        summaries.append((course, year, names, skipped))
    combined = (*records, *additions)
    updated, history = _validated_projections(combined)

    def preview() -> bool:
        return scope() and all(
            permit(ref, "preview_" + operation, e) for ref, e in edits.items()
        )

    def authorize() -> bool:
        if not preview() or not all(permit(ref, "create_portfolio") for ref in plans):
            return False
        for ref, e in edits.items():
            context = _portfolio_context(
                combined,
                revision,
                updated,
                history,
                e.portfolio,
            )
            _validate_targets(context, targets)

            def check(
                name: str,
                rev: int,
                ids: tuple[str, ...],
                item: Edit | None,
                student: ClassQualifiedStudentRef = ref,
            ) -> str | None:
                return permit(student, name, item)

            _authority(
                _Gate(e, actor, revision, check),
                context,
                actor,
                "annotate",
                targets=targets,
            )
        return True

    count = len(plans) if creating else len(edits)

    details = False

    def toggle(response: str) -> bool:
        nonlocal details
        if response.strip().casefold() != "d":
            return False
        details = not details
        return True

    def review() -> None:
        batch.begin()
        if (
            not preview()
            or not unchanged()
            or load_current_records_with_state(root)[0] != state
            or not batch.valid()
        ):
            raise ReviewChanged
        print(profile.label, file=output)
        if creating:
            print(
                f"Create {count} missing portfolios · {title or 'Untitled'}",
                file=output,
            )
            print(
                "Sections — "
                + ", ".join(
                    s.label for s in profile.sections if s.obligation != "prohibited"
                ),
                file=output,
            )
            print(
                "Existing portfolios stay unchanged. Audience — "
                + ", ".join(a.replace("_", " ") for a in profile.audience_classes),
                file=output,
            )
            for limitation in profile.known_limitations:
                print(limitation, file=output)
        if content:
            print(
                "Section — "
                + next(s.label for s in profile.sections if s.section_id == section),
                file=output,
            )
            if old:
                print("Replace only — " + old, file=output)
            print("New instructions — " + content, file=output)
        for c, y, students, exceptions in summaries:
            print(f"{c} · {y} · {len(students)} selected", file=output)
            for reason, n in exceptions.items():
                print(f"  Skip {n} · {reason}", file=output)
            if students and details:
                for name in students:
                    print("  " + name, file=output)
        if count:
            print(
                "D. Hide student names" if details else "D. Review selected students",
                file=output,
            )
        print("All listed changes save together. Nothing will be sent.", file=output)

    if not additions:
        review()
        print("No changes needed.", file=output)
        return
    if confirm_exact_phrase(
        expected_phrase="SAVE CLASSES",
        input_fn=read,
        output=output,
        clear_fn=clear_fn,
        render_review=review,
        handle_review_action=toggle,
    ):
        batch.save(root, state, tuple(additions), authorize, unchanged)
        print(
            f"Saved for {count} students across {sum(bool(s[2]) for s in summaries)} classes.",
            file=output,
        )


def run_group(
    session: TeacherSession,
    group: Group,
    *,
    dependencies: VitrineWorkflowDependencies | None = None,
    read: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
    def say(line: str) -> None:
        print(line, file=output)

    def pick(prompt: str) -> str:
        value = read(prompt).strip()
        return "" if value.casefold() == "b" else value

    try:
        choices = session.shared_setups(group)
        if not choices:
            say("No shared setup available. Choose another group.")
            read("Enter for classes: ")
            return
        for i, p in enumerate(choices, 1):
            say(f"{i}. {p.label} · {p.purpose_kind.title()}")
        choice = select(pick("Shared setup number or Enter to cancel: "), choices)
        if len(choice) != 1:
            return
        profile = choice[0]
        while True:
            if profile not in session.shared_setups(group):
                raise ReviewChanged
            say(profile.label + " · " + ", ".join(f"{c} ({y})" for c, y in group))
            say("1. Prepare missing portfolios with optional instructions")
            say("2. Add instructions to existing portfolios")
            say("3. Update matching instructions")
            say("4. Select evidence across classes")
            say("5. Check readiness and next steps")
            say("6. Add selected work to a portfolio section")
            say("7. Build or update student editions")
            say("8. Prepare class print packets")
            action = pick("Choose an action, B for classes or Q to quit: ")
            if not action:
                return
            if action in ("4", "5", "6", "7", "8"):
                review_group(
                    session,
                    group,
                    profile,
                    readiness=action in ("5", "7", "8"),
                    packing=action == "8",
                    building=action == "7",
                    dependencies=dependencies,
                    placing=action == "6",
                    read=read,
                    output=output,
                    clear_fn=clear_fn,
                )
                continue
            if action not in ("1", "2", "3"):
                continue
            title = old = content = section = ""
            if action == "1":
                title = read(
                    "Portfolio title (Enter for untitled, B to cancel): "
                ).strip()
                if title.casefold() == "b":
                    continue
                if not title.isprintable() or len(title) > 120:
                    say("Use one line of up to 120 characters.")
                    continue
            sections = tuple(
                s for s in profile.sections if s.obligation != "prohibited"
            )
            for i, s in enumerate(sections, 1):
                say(f"{i}. {s.label}")
            raw = read(
                "Instructions section (Enter to skip, B to cancel): "
                if action == "1"
                else "Instructions section (Enter cancels): "
            ).strip()
            if raw or action != "1":
                selected = select(raw, sections)
                if len(selected) != 1:
                    continue
                section = selected[0].section_id
                say(
                    "Use general instructions only. Leave out names, grades and personal feedback."
                )
                if action == "3":
                    old = pick("Current instructions to replace exactly: ")
                    if not old or not old.isprintable():
                        continue
                content = pick("New instructions (Enter cancels): ")
                if not content or old == content:
                    continue
                if not content.isprintable() or len(content) > 1200:
                    say("Use one line of up to 1,200 characters.")
                    continue
            _save(
                session,
                group,
                profile,
                action,
                title,
                section,
                content,
                old,
                read=read,
                output=output,
                clear_fn=clear_fn,
            )
    except (ReviewChanged, CurationWorkflowError):
        say("Access or class details changed. No changes saved for this action.")
        read("Enter for classes: ")
    except VitrineStoragePartialSuccessError as error:
        say(interrupted_message(error))
        read("Enter for classes: ")
    except (VitrineStorageError, OSError, ValueError):
        say("Could not verify this group. Check your classes before retrying.")
        read("Enter for classes: ")
