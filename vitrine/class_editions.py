"""Build reviewed local student editions through the individual execution path."""

from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from pds_core.menu_navigation import parse_navigation_choice
from pds_core.rosters import StudentRecord

from vitrine.class_readiness import Readiness, readiness
from vitrine.class_reflections import select
from vitrine.current_portfolio_build import (
    CurrentPortfolioBuildPreparation,
    prepare_current_portfolio_build,
)
from vitrine.current_portfolio_execution import (
    CurrentPortfolioExecutionError,
    execute_prepared_current_portfolio_build,
)
from vitrine.menu_interactions import confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import ActorAttribution
from vitrine.portfolio_presentation_pdf import (
    student_portfolio_pdf_renderer_configuration_sha256,
)
from vitrine.storage import VitrineStorageError
from vitrine.subject_services import list_linkable_classes, list_roster_students
from vitrine.workflow_context import VitrineWorkflowDependencies

_ERRORS = (VitrineStorageError, ValueError, RuntimeError, OSError)


@dataclass(frozen=True)
class Edition:
    student: StudentRecord
    check: Readiness
    plan: CurrentPortfolioBuildPreparation

    @property
    def label(self) -> str:
        row = self.student
        return f"{row.first_name} {row.last_name} (ID {row.student_id}) · {self.check.title}"

    def summary(self) -> str:
        plan = self.plan
        return (
            f"{self.label} · {self.check.action} · {plan.selected_audience_rule.purpose} · "
            f"{len(plan.planned_items)} work items, {len(plan.generated_reflections)} reflections"
        )


def _prepare(
    root: Path,
    student: StudentRecord,
    check: Readiness,
    revision: int,
    deps: VitrineWorkflowDependencies,
) -> Edition | None:
    if not check.student_rule:
        return None
    plan = prepare_current_portfolio_build(
        root,
        check.portfolio_id,
        audience_rule_id=check.student_rule,
        source_providers=deps.snapshot_source_providers,
    )
    rule = plan.selected_audience_rule
    if (
        plan.observed_state_revision != revision
        or plan.portfolio_id != check.portfolio_id
        or rule.audience_rule_id != check.student_rule
        or rule.audience_class != "student"
        or rule.presentation_class != "student_portfolio"
        or not plan.ready_for_plan_execution
        or plan.warnings
        or plan.unresolved_obligation_codes
        or plan.directory_export.excluded_entry_plan_ids
        or not plan.directory_export.included_entry_plan_ids
    ):
        return None
    return Edition(student, check, plan)


def _same_plan(
    reviewed: CurrentPortfolioBuildPreparation, fresh: CurrentPortfolioBuildPreparation
) -> bool:
    # Earlier students' builds advance the shared revision and its two hashes.
    # Compare every other field. Only the untouched fresh plan goes to execution.
    if reviewed.observed_state_revision == fresh.observed_state_revision:
        return reviewed == fresh
    return (
        replace(
            reviewed,
            observed_state_revision=fresh.observed_state_revision,
            working_composition_preparation_fingerprint=fresh.working_composition_preparation_fingerprint,
            preparation_fingerprint=fresh.preparation_fingerprint,
        )
        == fresh
    )


def run_editions(
    root: Path,
    course: str,
    year: str,
    rows: tuple[StudentRecord, ...],
    checks: dict[str, Readiness],
    revision: int,
    *,
    actor: ActorAttribution,
    dependencies: VitrineWorkflowDependencies,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
    def say(text: str) -> None:
        print(text, file=output)

    if not dependencies.snapshot_gate_configured:
        say("Building is unavailable. Check portfolio permissions before trying again.")
        return
    try:
        student_portfolio_pdf_renderer_configuration_sha256()
    except _ERRORS:
        say(
            "Printable copies are unavailable. Check the paper tools. Nothing was built."
        )
        return
    say(f"{course} · {year} · Student editions for this list")
    available = []
    for student in rows:
        check = checks[student.student_id]
        if not check.buildable:
            continue
        try:
            item = _prepare(root, student, check, revision, dependencies)
        except _ERRORS:
            item = None
        if item is None:
            say(
                f"{student.first_name} {student.last_name} (ID {student.student_id}) — open individually to review build options."
            )
            continue
        available.append(item)
        say(f"{len(available)}. {item.summary()}")
    if not available:
        say(
            "No editions are ready for a group build. Check the class list for next steps."
        )
        return
    try:
        raw = input_fn(
            "Numbers (1,3), ALL numbered students, or Enter to cancel: "
        ).strip()
    except (KeyboardInterrupt, EOFError):
        return
    if not raw or parse_navigation_choice(
        raw, allow_back=True, allow_main_menu=True, allow_quit=True
    ):
        return
    chosen = select(raw, tuple(available))
    if not chosen:
        say("Choose each number once. Nothing was built.")
        return

    def review() -> None:
        say(f"{course} · {year} · {len(chosen)} student editions")
        for entry in chosen:
            say(entry.summary())
            for work in entry.plan.planned_items:
                say(f"  {work.section_label} — {work.display_label}")
            for reflection in entry.plan.generated_reflections:
                say(f"  {reflection.section_label or 'Portfolio'} — reflection")
        say(
            "Save local digital and printable copies. Earlier editions stay available. Nothing is sent or made current."
        )

    if not confirm_exact_phrase(
        expected_phrase="BUILD EDITIONS",
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=review,
    ):
        return
    saved = 0
    for entry in chosen:
        try:
            row = entry.student
            roster = tuple(
                list_roster_students(root, class_id=course, school_year=year)
            )
            if (course, year) not in list_linkable_classes(root) or [
                s for s in roster if s.student_id == row.student_id
            ] != [row]:
                say(
                    f"{entry.label} — the class changed. Review the remaining students."
                )
                break
            current, latest = readiness(root, course, year, (row,))
            if current != revision or latest[row.student_id] != entry.check:
                say(
                    f"{entry.label} — the portfolio list changed. Review the remaining students."
                )
                break
            fresh = _prepare(root, row, entry.check, current, dependencies)
            if not fresh or not _same_plan(entry.plan, fresh.plan):
                say(f"{entry.label} — contents changed. Review before building.")
                break
        except _ERRORS:
            say(
                f"{entry.label} — could not refresh this portfolio. Check it individually."
            )
            break
        try:
            result = execute_prepared_current_portfolio_build(
                root,
                fresh.plan,
                actor=actor,
                authority_gate=dependencies.snapshot_build_authority_gate,
                source_providers=dependencies.snapshot_source_providers,
            )
            if not result.presentation_verified:
                say(f"{entry.label} — check the saved edition before retrying.")
                break
            revision = result.state_revision
        except CurrentPortfolioExecutionError as error:
            if error.stage == "presentation" and error.edition_number is not None:
                say(
                    f"{entry.label} — edition {error.edition_number} saved. Finish the student copy from the existing edition."
                )
            else:
                say(
                    f"{entry.label} — check saved work before retrying. Remaining builds stopped."
                )
            break
        except (*_ERRORS, KeyboardInterrupt):
            say(
                f"{entry.label} — stopped. Some work may be saved. Check this portfolio before retrying."
            )
            break
        saved += 1
        say(f"{entry.label} — edition {result.edition_number} verified")
    say(f"{saved} verified · {len(chosen) - saved} still to check")
