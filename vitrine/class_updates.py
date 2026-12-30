"""Reviewed creation and additive section guidance for a visible class."""

from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from pds_core.rosters import StudentRecord

from vitrine.class_batch import (
    Batch,
    ReviewChanged,
    interrupted_message,
    prepare_class,
    same_roster,
)
from vitrine.class_reflections import select
from vitrine.curation_services import (
    CurationAuthorityGate,
    CurationWorkflowError,
    create_annotation,
)
from vitrine.identity_state import project_identity_state
from vitrine.menu_interactions import confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import (
    ActorAttribution,
    ClassQualifiedStudentRef,
    CurationAnnotation,
    CurationTargetRef,
    Portfolio,
)
from vitrine.portfolio_setup import (
    CreatePortfolioForStudentRequest,
    PortfolioSetupPlan,
    PortfolioSetupProfileChoice,
    create_portfolio_for_student,
    list_portfolio_setup_profiles,
    plan_create_portfolio_for_student,
)
from vitrine.profile_services import ProfileBindingContext
from vitrine.profile_state import project_profile_state
from vitrine.storage import (
    VitrineStorageError,
    VitrineStoragePartialSuccessError,
    load_current_records_with_state,
)
from vitrine.subject_services import list_linkable_classes, list_roster_students


def update_class(
    root: Path,
    course: str,
    year: str,
    rows: tuple[StudentRecord, ...],
    *,
    setup: tuple[PortfolioSetupProfileChoice, str],
    actor: ActorAttribution,
    gate: CurationAuthorityGate | None,
    context: ProfileBindingContext | None,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    done: dict[tuple[str, str, str], str],
    previous: str,
    batch: Batch | None = None,
    visible: Callable[[int | None], bool] | None = None,
    authorize: Callable[[PortfolioSetupPlan], bool] | None = None,
) -> str:
    def say(line: str) -> None:
        print(line, file=output)

    def read(question: str) -> str:
        try:
            return input_fn(question).strip()
        except (EOFError, KeyboardInterrupt):
            return ""

    profile, title = setup
    targets: tuple[CurationTargetRef, ...] = ()
    content = ""
    action = "CREATE PORTFOLIOS"
    detail = f"Create {title or 'Untitled'} · {profile.label}"
    if context is None:
        if gate is None:
            return previous
        sections = [s for s in profile.sections if s.obligation != "prohibited"]
        for i, s in enumerate(sections, 1):
            say(f"{i}. {s.label}")
        section = select(
            read("Choose one section for the guidance, or Enter to cancel: "),
            tuple(sections),
        )
        if len(section) != 1:
            return previous
        targets = (
            CurationTargetRef(target_kind="section", target_id=section[0].section_id),
        )
        say(
            "Use general instructions only. Leave out names, grades and personal feedback."
        )
        if previous:
            say(f"Last guidance (/reuse): {previous}")
        content = read("Instructions or checklist (Enter cancels): ")
        if content.casefold() == "/reuse":
            content = previous
        if not content:
            return previous
        if len(content) > 1200 or not content.isprintable():
            say("Use one line of up to 1,200 characters.")
            return previous
        action = "ADD GUIDANCE"
        detail = f"Add to {profile.label} · {section[0].label}\n{content}"
    if profile not in list_portfolio_setup_profiles(
        root, purpose_kind=profile.purpose_kind
    ):
        say("This setup changed. Press S to choose it again.")
        return previous
    state, records = load_current_records_with_state(root)
    revision = state.state_revision
    if visible is not None and not visible(revision):
        say("Access could not be confirmed. Reopen your class to try again.")
        return previous
    identity = project_identity_state(records)
    profiles = project_profile_state(records)
    counts = Counter(r.student_id for r in rows)
    roster = list_roster_students(root, class_id=course, school_year=year)
    available = []
    say(f"{course} · {year} · {detail}")
    for row in rows:
        ref = ClassQualifiedStudentRef(
            class_id=course, school_year=year, student_id=row.student_id
        )
        label = f"{row.first_name} {row.last_name} (ID {row.student_id})"
        subjects = identity.current_subjects_for_reference(ref)
        if (
            row.class_id != course
            or counts[row.student_id] != 1
            or [r for r in roster if r.student_id == row.student_id] != [row]
        ):
            say(f"{label} — check the class list.")
            continue
        if len(subjects) != 1 or len(identity.current_links(subjects[0])) != 1:
            say(f"{label} — open individually to check student links.")
            continue
        portfolios = [
            p
            for p in records
            if isinstance(p, Portfolio) and p.portfolio_subject_id == subjects[0]
        ]
        pid = ""
        if context is not None:
            if portfolios:
                say(f"{label} — already has a portfolio.")
                continue
        else:
            if len(portfolios) != 1:
                say(f"{label} — open individually to check portfolios.")
                continue
            p = portfolios[0]
            pid = p.portfolio_id
            binding = profiles.active_binding(pid)
            if not binding or binding.profile_revision != profile.reference:
                say(f"{label} — different setup.")
                continue
            if any(
                isinstance(a, CurationAnnotation)
                and a.portfolio_id == pid
                and a.target_references == targets
                and a.content == content
                for a in records
            ):
                say(f"{label} — guidance previously added.")
                continue
            label += f" · {p.title_snapshot or 'Untitled'}"
        available.append((row, ref, subjects[0], pid, label))
        say(f"{len(available)}. {label}")
    if not available:
        say("No matching students need this change.")
        return previous
    chosen = select(
        read("Numbers (1,3), ALL numbered students, or Enter to cancel: "),
        tuple(available),
    )
    if not chosen:
        say("No changes. Choose each listed number once.")
        return previous

    class AccessChanged(Exception):
        pass

    def review() -> None:
        if visible is not None and not visible(revision):
            raise AccessChanged
        if batch is not None:
            say("These changes will be saved together for the selected students.")
        say(f"{course} · {year} · {len(chosen)} students")
        say(detail)
        if context is not None:
            say(
                "Sections — "
                + ", ".join(
                    s.label for s in profile.sections if s.obligation != "prohibited"
                )
            )
            say(
                "Audience — "
                + ", ".join(a.replace("_", " ") for a in profile.audience_classes)
            )
            for note in profile.known_limitations:
                say(note)
        for item in chosen:
            say(item[-1])
        say("Existing work and individual edits stay in place. Nothing will be sent.")

    try:
        if not confirm_exact_phrase(
            expected_phrase=action,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            render_review=review,
        ):
            return previous
    except AccessChanged:
        say("Access changed. Reopen your class to try again.")
        return previous
    if (
        batch is not None
        and context is not None
        and authorize is not None
        and visible is not None
    ):
        try:
            plans, additions = prepare_class(
                root,
                state,
                records,
                actor,
                tuple(
                    (
                        row,
                        subject,
                        CreatePortfolioForStudentRequest(
                            student_reference=ref,
                            purpose_kind=profile.purpose_kind,
                            profile_revision=profile.reference,
                            profile_context=context,
                            title_snapshot=title or None,
                        ),
                    )
                    for row, ref, subject, _, _ in chosen
                ),
            )

            def allowed() -> bool:
                return visible(revision) and all(
                    plan.selected_profile == profile and authorize(plan)
                    for plan in plans
                )

            batch.save(
                root,
                state,
                additions,
                allowed,
                lambda: same_roster(root, course, year, rows),
            )
        except ReviewChanged:
            say(
                "Nothing saved for this class. Check access and the class list, then review again."
            )
        except VitrineStoragePartialSuccessError as error:
            say(interrupted_message(error))
        except (ValueError, RuntimeError, OSError, VitrineStorageError):
            say("Save could not be verified. Check this class before retrying.")
        else:
            for plan in plans:
                done[course, year, plan.request.student_reference.student_id] = (
                    plan.proposed_ids.portfolio_id
                )
            say(f"{len(plans)} saved · 0 still to check")
        return previous
    saved = 0
    for row, ref, subject, pid, label in chosen:
        try:
            if visible is not None and not visible(revision):
                say("Access changed. Reopen your class to continue.")
                break
            if (course, year) not in list_linkable_classes(root) or [
                r
                for r in list_roster_students(root, class_id=course, school_year=year)
                if r.student_id == row.student_id
            ] != [row]:
                say(f"{label} — class changed. Review remaining students again.")
                break
            if context is not None:
                plan = plan_create_portfolio_for_student(
                    root,
                    CreatePortfolioForStudentRequest(
                        student_reference=ref,
                        purpose_kind=profile.purpose_kind,
                        profile_revision=profile.reference,
                        profile_context=context,
                        title_snapshot=title or None,
                    ),
                )
                if (
                    plan.observed_state_revision != revision
                    or plan.portfolio_subject_id != subject
                    or plan.existing_portfolios
                    or plan.selected_profile != profile
                ):
                    say("Portfolios changed. Review the remaining students again.")
                    break
                if not plan.ready:
                    say(f"{label} — check this setup individually.")
                    continue
                if authorize is not None and not authorize(plan):
                    say("Access could not be confirmed. Reopen the class to continue.")
                    break
                result = create_portfolio_for_student(root, plan, actor=actor)
                revision = result.state_revision
                done[course, year, row.student_id] = result.portfolio_id
            elif gate is not None:
                revision = create_annotation(
                    root,
                    portfolio_id=pid,
                    purpose="curator_context",
                    target_scope="section",
                    target_references=targets,
                    author=actor,
                    content=content,
                    expected_state_revision=revision,
                    authority_gate=gate,
                ).state_revision
            else:
                break
        except CurationWorkflowError as error:
            if error.code in (
                "curation.authority_denied",
                "curation.authority_unresolved",
            ):
                say(f"{label} — skipped. Permission could not be confirmed.")
                continue
            say(f"{label} — check the portfolio before retrying.")
            break
        except (OSError, RuntimeError, ValueError, VitrineStorageError):
            say(f"{label} — saving uncertain. Check the portfolio before retrying.")
            break
        saved += 1
        say(f"{label} — saved")
    say(f"{saved} saved · {len(chosen) - saved} still to check")
    return content if saved and content else previous
