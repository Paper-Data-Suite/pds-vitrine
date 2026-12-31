"""One teacher review, separately verified local student editions."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from pds_core.rosters import StudentRecord

from vitrine.class_batch import ReviewChanged
from vitrine.class_editions import _ERRORS, Edition, _prepare, _same_plan
from vitrine.class_edits import Edit
from vitrine.class_readiness import Readiness
from vitrine.class_reflections import select
from vitrine.current_portfolio_execution import (
    CurrentPortfolioExecutionError,
    execute_prepared_current_portfolio_build,
)
from vitrine.menu_interactions import confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import ActorAttribution, ClassQualifiedStudentRef
from vitrine.portfolio_presentation_pdf import (
    student_portfolio_pdf_renderer_configuration_sha256,
)
from vitrine.workflow_context import VitrineWorkflowDependencies


@dataclass(frozen=True)
class BuildChoice:
    ref: ClassQualifiedStudentRef
    detail: Edit
    edit: Edit
    edition: Edition

    def summary(self) -> str:
        return (
            f"{self.ref.class_id} · {self.ref.school_year} · {self.edition.summary()}"
        )


Permit = Callable[[ClassQualifiedStudentRef, str, Edit], str | None]


def prepare_choice(
    root: Path,
    ref: ClassQualifiedStudentRef,
    row: StudentRecord,
    detail: Edit,
    status: Readiness,
    revision: int,
    dependencies: VitrineWorkflowDependencies,
    permit: Permit,
) -> BuildChoice | None:
    preview = replace(detail, operation="preview_edition", section=status.student_rule)
    if not permit(ref, "preview_edition", preview):
        return None
    edition = _prepare(root, row, status, revision, dependencies)
    if not edition:
        return None
    edit = replace(
        preview,
        operation="build_edition",
        content_sha256=edition.plan.preparation_fingerprint,
    )
    if not permit(ref, "preview_edition", edit):
        return None
    return BuildChoice(ref, detail, edit, edition)


def build_group(
    root: Path,
    available: tuple[BuildChoice, ...],
    revision: int,
    actor: ActorAttribution,
    dependencies: VitrineWorkflowDependencies,
    refresh: Callable[[], None],
    authorize: Callable[[BuildChoice, int, bool], bool],
    begin: Callable[[], None],
    read: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
    def say(line: str) -> None:
        print(line, file=output)

    if not available:
        say("No new editions are ready. Current copies stay available.")
        return
    try:
        student_portfolio_pdf_renderer_configuration_sha256()
    except _ERRORS:
        say(
            "Printable copies are unavailable. Check the paper tools. Nothing was built."
        )
        return
    for i, choice in enumerate(available, 1):
        say(f"{i}. {choice.summary()}")
    raw = read(
        "ALL ready students, U for updates only, numbers (1,3), or Enter to cancel: "
    ).strip()
    if not raw or raw.casefold() == "b":
        return
    chosen = (
        tuple(c for c in available if c.edition.check.update_ready)
        if raw.casefold() == "u"
        else select(raw, available)
    )
    if not chosen:
        say(
            "No updates ready."
            if raw.casefold() == "u"
            else "Choose each number once. Nothing was built."
        )
        return
    details = False

    def toggle(value: str) -> bool:
        nonlocal details
        if value.strip().lower() != "d":
            return False
        details = not details
        return True

    def review() -> None:
        refresh()
        for course, year in dict.fromkeys(
            (c.ref.class_id, c.ref.school_year) for c in chosen
        ):
            rows = [
                c
                for c in chosen
                if (c.ref.class_id, c.ref.school_year) == (course, year)
            ]
            updates = sum(c.edition.check.update_ready for c in rows)
            say(f"{course} · {year} · New {len(rows) - updates} · Updates {updates}")
            if details:
                for c in rows:
                    say(c.edition.summary())
                    for work in c.edition.plan.planned_items:
                        say(f"  {work.section_label} — {work.display_label}")
                    for reflection in c.edition.plan.generated_reflections:
                        say(f"  {reflection.section_label or 'Portfolio'} — reflection")
        say("D. Hide details" if details else "D. Review students and contents")
        say(
            "Save local digital and printable copies one at a time. Earlier editions stay available. Nothing is sent or made current."
        )

    if not confirm_exact_phrase(
        expected_phrase="BUILD EDITIONS",
        input_fn=read,
        output=output,
        clear_fn=clear_fn,
        render_review=review,
        handle_review_action=toggle,
    ):
        return
    refresh()
    if not all(authorize(c, revision, False) for c in chosen):
        raise ReviewChanged
    saved = 0
    for c in chosen:
        entry = c.edition
        try:
            begin()
            if not authorize(c, revision, True):
                raise ReviewChanged
            fresh = _prepare(root, entry.student, entry.check, revision, dependencies)
            if not fresh or not _same_plan(entry.plan, fresh.plan):
                raise ReviewChanged
            current = replace(
                c,
                edit=replace(c.edit, content_sha256=fresh.plan.preparation_fingerprint),
            )
            if not authorize(current, revision, False):
                raise ReviewChanged
            result = execute_prepared_current_portfolio_build(
                root,
                fresh.plan,
                actor=actor,
                authority_gate=dependencies.snapshot_build_authority_gate,
                source_providers=dependencies.snapshot_source_providers,
            )
            if not result.presentation_verified:
                say("Check the saved edition before retrying.")
                break
            revision = result.state_revision
        except CurrentPortfolioExecutionError as error:
            if error.stage == "presentation" and error.edition_number is not None:
                say(
                    f"Edition {error.edition_number} saved. Finish the student copy from that edition."
                )
            else:
                say("Build stopped. Check saved work before retrying.")
            break
        except ReviewChanged:
            say("Access, class or work changed. Review remaining students.")
            break
        except (*_ERRORS, KeyboardInterrupt):
            say("Stopped. Check saved work before retrying.")
            break
        saved += 1
        say(
            f"{c.ref.class_id} · {entry.label} — edition {result.edition_number} verified"
        )
    say(
        f"{saved} verified · {len(chosen) - saved} still to check. Choose 5 for next steps."
    )
