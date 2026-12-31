"""Read-only class view. Reuse the same completion rules as individual portfolios."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

from pds_core.rosters import StudentRecord

from vitrine.completed_portfolio import project_completed_portfolio_history
from vitrine.curation_services import (
    _Context,
    _derive_working_composition,
    _portfolio_context,
    _validated_projections,
)
from vitrine.identity_state import collect_identity_state_issues, project_identity_state
from vitrine.models import ClassQualifiedStudentRef, Portfolio
from vitrine.portfolio_completion import (
    PortfolioCompletionProjection,
    project_portfolio_completion,
    project_portfolio_completion_operational_status,
)
from vitrine.storage import VitrineStorageError, load_current_records_with_state
from vitrine.working_composition import (
    WorkingCompositionPreparation,
    _summarize_working,
)


@dataclass(frozen=True)
class Readiness:
    action: str
    portfolio_id: str = ""
    complete: bool = False
    buildable: bool = False
    student_rule: str = ""
    title: str = ""
    update_ready: bool = False


def describe(
    working: WorkingCompositionPreparation, status: PortfolioCompletionProjection
) -> Readiness:
    pid = working.portfolio_id
    if status.state == "recovery_or_integrity_blocked":
        return Readiness("Check saved work before continuing", pid)
    tasks = []
    if any(s.current_use_state != "current" for s in working.source_observations):
        tasks.append("Check source work")
    if working.unplaced_selection_ids:
        tasks.append("Place selected work")
    missing = [
        s.label
        for s in working.sections
        if s.obligation == "required"
        and s.active_placement_count < s.minimum_placements
    ]
    if missing:
        tasks.append("Missing evidence — " + ", ".join(missing))
    for requirement in working.requirements:
        if (
            missing
            and requirement.requirement_kind == "section"
            and requirement.status == "unresolved_missing"
        ):
            continue
        if requirement.status == "unresolved_missing":
            tasks.append(
                {
                    "section": "Missing evidence",
                    "reflection": "Awaiting reflection",
                    "approval": "Needs approval",
                }.get(requirement.requirement_kind, "Check requirements")
            )
        elif requirement.status == "conditional_unresolved" or (
            requirement.status == "not_machine_evaluable"
            and requirement.obligation == "required"
        ):
            tasks.append("Review requirements")
    if any(r.requires_attention for r in working.reviews):
        tasks.append("Follow up on review")
    if tasks:
        return Readiness(" · ".join(dict.fromkeys(tasks)), pid)
    if status.is_complete and status.student_presentation_missing:
        return Readiness("Finish student copy from saved edition", pid)
    if status.is_complete:
        return Readiness("Complete", pid, True)
    if status.can_build_current:
        rules = [
            r.audience_rule_id
            for r in working.audience_rules
            if r.audience_class == "student"
            and r.presentation_class == "student_portfolio"
        ]
        return Readiness(
            "Ready to update" if status.state == "update_ready" else "Ready to build",
            pid,
            buildable=True,
            update_ready=status.state == "update_ready",
            student_rule=rules[0] if len(rules) == 1 else "",
        )
    return Readiness("Review portfolio", pid)


def readiness(
    root: Path, course: str, year: str, roster: tuple[StudentRecord, ...]
) -> tuple[int, dict[str, Readiness]]:
    current, records = load_current_records_with_state(root)
    revision = current.state_revision
    identity = project_identity_state(records)
    if collect_identity_state_issues(identity):
        raise ValueError("Check student links.")
    profiles, curation = _validated_projections(records)
    portfolios: dict[str, list[Portfolio]] = defaultdict(list)
    for p in profiles.portfolios:
        portfolios[p.portfolio_subject_id].append(p)
    counts = Counter(s.student_id for s in roster)
    results = {}
    for student in roster:
        sid = student.student_id
        ref = ClassQualifiedStudentRef(
            class_id=course, school_year=year, student_id=sid
        )
        subjects = identity.current_subjects_for_reference(ref)
        if counts[sid] != 1 or student.class_id != course:
            results[sid] = Readiness("Check class list")
        elif len(subjects) != 1 or len(identity.current_links(subjects[0])) != 1:
            results[sid] = Readiness("Check student link")
        elif not portfolios[subjects[0]]:
            results[sid] = Readiness("Create portfolio")
        elif len(portfolios[subjects[0]]) != 1:
            results[sid] = Readiness("Choose portfolio")
        else:
            pid = portfolios[subjects[0]][0].portfolio_id
            try:
                if not profiles.active_binding_heads(pid):
                    results[sid] = Readiness("Finish setup", pid)
                    continue
                context = _portfolio_context(records, revision, profiles, curation, pid)
                results[sid] = describe_context(root, context)
            except (ValueError, RuntimeError, OSError, VitrineStorageError):
                results[sid] = Readiness("Check portfolio individually", pid)
    return revision, results


def describe_context(root: Path, context: _Context) -> Readiness:
    return inspect_context(root, context)[0]


def inspect_context(root: Path, context: _Context) -> tuple[Readiness, PortfolioCompletionProjection]:
    pid = context.portfolio.portfolio_id
    records = context.records
    curation = context.curation
    working = _summarize_working(
        root, curation, _derive_working_composition(root, context)
    )
    status = project_portfolio_completion(
        working,
        project_completed_portfolio_history(records, portfolio_id=pid),
        operational_status=project_portfolio_completion_operational_status(
            records, portfolio_id=pid
        ),
    )
    return replace(
        describe(working, status),
        title=context.portfolio.title_snapshot or "Untitled",
    ), status
