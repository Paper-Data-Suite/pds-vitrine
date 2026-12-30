"""Teacher menu for Build and Export Current Portfolio."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TextIO, TypeVar

from pds_core.menu_navigation import NavigationChoice, parse_navigation_choice

from vitrine import teacher_handoff
from vitrine.current_portfolio_build import (
    CurrentPortfolioBuildPreparation,
    prepare_current_portfolio_build,
)
from vitrine.current_portfolio_execution import (
    CurrentPortfolioBuildExportResult,
    CurrentPortfolioExecutionError,
    execute_prepared_current_portfolio_build,
)
from vitrine.current_portfolio_surface import (
    print_current_portfolio_technical_details,
    print_teacher_current_portfolio_preparation,
)
from vitrine.menu_interactions import confirm_exact_phrase, resolve_required_choice
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import ActorAttribution
from vitrine.portfolio_output_opening import (
    PortfolioOutputOpenError,
    open_printable_student_portfolio,
    open_student_portfolio_folder,
    open_student_portfolio_html,
)
from vitrine.teacher_presentation import teacher_term
from vitrine.workflow_context import (
    VitrineWorkflowDependencies,
    snapshot_gate_available,
)
from vitrine.working_composition import prepare_working_composition

T = TypeVar("T")


def _read(input_fn: InputFunction, prompt: str) -> str:
    try:
        return input_fn(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return "B"


def _write(output: TextIO, *lines: str) -> None:
    for line in lines:
        print(line, file=output)


def _pause(input_fn: InputFunction) -> None:
    try:
        input_fn("Press Enter to continue...")
    except (EOFError, KeyboardInterrupt):
        return


def _navigation(value: str) -> NavigationChoice | None:
    return parse_navigation_choice(
        value,
        allow_back=True,
        allow_main_menu=True,
        allow_quit=True,
    )


def _choose(
    values: tuple[T, ...],
    *,
    input_fn: InputFunction,
    output: TextIO,
    label: str,
    render: Callable[[T], str],
) -> T | None:
    resolution = resolve_required_choice(values)
    if resolution.disposition == "unavailable":
        return None
    if resolution.disposition == "carried_forward":
        selected = resolution.selected
        assert selected is not None
        _write(
            output,
            f"Using the only available {label}: {render(selected)}",
        )
        return selected

    for index, value in enumerate(resolution.choices, 1):
        _write(output, f"{index}. {render(value)}")
    raw = _read(input_fn, f"{label} number (B to cancel): ")
    navigation = _navigation(raw)
    if navigation is NavigationChoice.BACK:
        return None
    if not raw.isdecimal():
        _write(output, f"That {label} number is not available.")
        return None
    index = int(raw)
    if index < 1 or index > len(resolution.choices):
        _write(output, f"That {label} number is not available.")
        return None
    return resolution.choices[index - 1]


def _actor(input_fn: InputFunction) -> ActorAttribution | None:
    actor_id = _read(input_fn, "Teacher/actor ID (B to cancel): ")
    navigation = _navigation(actor_id)
    if navigation is NavigationChoice.BACK or not actor_id:
        return None
    return ActorAttribution(
        actor_kind="authorized_adult",
        actor_id=actor_id,
        owning_system="local",
        role_snapshot="teacher",
    )


def _prepare(
    *,
    root: Path,
    portfolio_id: str,
    audience_rule_id: str,
    audience_context_id: str | None,
    snapshot_series_id: str | None,
    acknowledged_obligation_codes: tuple[str, ...],
    dependencies: VitrineWorkflowDependencies,
) -> CurrentPortfolioBuildPreparation:
    return prepare_current_portfolio_build(
        root,
        portfolio_id,
        audience_rule_id=audience_rule_id,
        audience_context_id=audience_context_id,
        snapshot_series_id=snapshot_series_id,
        acknowledged_obligation_codes=acknowledged_obligation_codes,
        source_providers=dependencies.snapshot_source_providers,
    )


def _resolve_exact_choices(
    preparation: CurrentPortfolioBuildPreparation,
    *,
    root: Path,
    portfolio_id: str,
    audience_rule_id: str,
    input_fn: InputFunction,
    output: TextIO,
    dependencies: VitrineWorkflowDependencies,
) -> CurrentPortfolioBuildPreparation | None:
    audience_context_id = preparation.audience_context.selected_audience_context_id
    snapshot_series_id = preparation.snapshot_series.selected_snapshot_series_id

    if preparation.audience_context.disposition == "requires_choice":
        _write(
            output,
            "",
            "More than one exact Audience Context matches. Choose one explicitly.",
        )
        selected = _choose(
            preparation.audience_context.matching_audience_context_ids,
            input_fn=input_fn,
            output=output,
            label="Audience Context",
            render=lambda value: value,
        )
        if selected is None:
            return None
        audience_context_id = selected
        preparation = _prepare(
            root=root,
            portfolio_id=portfolio_id,
            audience_rule_id=audience_rule_id,
            audience_context_id=audience_context_id,
            snapshot_series_id=None,
            acknowledged_obligation_codes=(),
            dependencies=dependencies,
        )

    if preparation.snapshot_series.disposition == "requires_choice":
        _write(
            output,
            "",
            "More than one exact Snapshot Series matches. Choose one explicitly.",
        )
        selected_series = _choose(
            preparation.snapshot_series.matching_snapshot_series_ids,
            input_fn=input_fn,
            output=output,
            label="Snapshot Series",
            render=lambda value: value,
        )
        if selected_series is None:
            return None
        snapshot_series_id = selected_series
        preparation = _prepare(
            root=root,
            portfolio_id=portfolio_id,
            audience_rule_id=audience_rule_id,
            audience_context_id=audience_context_id,
            snapshot_series_id=snapshot_series_id,
            acknowledged_obligation_codes=(),
            dependencies=dependencies,
        )
    return preparation


def _acknowledge_obligations(
    preparation: CurrentPortfolioBuildPreparation,
    *,
    root: Path,
    portfolio_id: str,
    audience_rule_id: str,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
) -> CurrentPortfolioBuildPreparation | None:
    unresolved = preparation.unresolved_obligation_codes
    if not unresolved:
        return preparation
    def render_acknowledgement() -> None:
        _write(output, "Unresolved Composition obligations", "")
        for code in unresolved:
            _write(output, f"- {teacher_term(code)}")
        _write(
            output,
            "",
            "Acknowledging them allows the Snapshot Plan to preserve that state.",
            "It does not satisfy, clear, approve, or authorize disclosure.",
        )

    if not confirm_exact_phrase(
        expected_phrase="ACKNOWLEDGE OBLIGATIONS",
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=render_acknowledgement,
    ):
        _write(output, "Obligations were not acknowledged. Nothing was written.")
        return None
    return _prepare(
        root=root,
        portfolio_id=portfolio_id,
        audience_rule_id=audience_rule_id,
        audience_context_id=preparation.audience_context.selected_audience_context_id,
        snapshot_series_id=preparation.snapshot_series.selected_snapshot_series_id,
        acknowledged_obligation_codes=unresolved,
        dependencies=dependencies,
    )


def _print_result(result: CurrentPortfolioBuildExportResult, output: TextIO) -> None:
    presentation_disposition = getattr(
        result,
        "presentation_disposition",
        "unsupported",
    )
    presentation_available = presentation_disposition in {
        "created",
        "existing",
        "recovered",
    }
    presentation_lines: tuple[str, ...]
    if presentation_available:
        presentation_lines = (
            "Student Portfolio:",
            "  Digital Portfolio: available",
            "  Printable Portfolio: available",
            "  Student files: available",
        )
    else:
        presentation_lines = (
            "Student Portfolio:",
            "  Presentation: not generated for this audience presentation class",
        )
    _write(
        output,
        "",
        "Build and Export Current Portfolio completed.",
        f"Portfolio Edition: {result.edition_number}",
        "Edition is sealed and verified.",
        *presentation_lines,
        "Technical custody package:",
        "  preserved and verified",
        f"Export: {teacher_term(result.export_disposition)}",
        f"Export location: {result.export_path}",
        "Current Edition pointer advanced: no",
        "The Portfolio has not been delivered or sent.",
        "Presentation creation is not disclosure permission or delivery.",
    )


def _print_result_technical_details(
    result: CurrentPortfolioBuildExportResult,
    output: TextIO,
) -> None:
    lines = [
        "",
        "Build Result Technical Details / Provenance",
        "",
        f"Snapshot Series ID: {result.snapshot_series_id}",
        f"Snapshot Edition: {result.edition_number}",
        f"Snapshot Export Artifact ID: {result.snapshot_export_artifact_id}",
        f"Export disposition: {result.export_disposition}",
        f"Export path: {result.export_path}",
    ]
    presentation_disposition = getattr(
        result,
        "presentation_disposition",
        "unsupported",
    )
    lines.append(f"Presentation disposition: {presentation_disposition}")
    presentation_id = getattr(result, "presentation_artifact_id", None)
    if presentation_id is not None:
        lines.extend(
            (
                f"Presentation Artifact ID: {presentation_id}",
                f"Presentation path: {getattr(result, 'presentation_relative_path')}",
                f"Portfolio HTML: {getattr(result, 'presentation_html_relative_path')}",
                f"Printable PDF: {getattr(result, 'presentation_pdf_relative_path')}",
            )
        )
    lines.extend(
        (
            "Current Edition pointer advanced: no",
            "Presentation creation is not disclosure permission or delivery.",
        )
    )
    _write(output, *lines)


def _presentation_available(result: CurrentPortfolioBuildExportResult) -> bool:
    return (
        result.presentation_disposition in {"created", "existing", "recovered"}
        and result.presentation_verified
        and result.presentation_artifact_id is not None
    )


def _render_post_build_problem(
    output: TextIO,
    error: PortfolioOutputOpenError,
) -> None:
    if error.code == "portfolio_output.verification_failed":
        headline = "This Portfolio no longer matches its verified saved state."
    else:
        headline = "The saved Portfolio could not be opened safely."
    _write(
        output,
        "",
        headline,
        "Nothing was changed automatically.",
        "Use completed Portfolio Technical Details / Provenance for diagnostics.",
    )


def _run_post_build_continuation(
    *,
    root: Path,
    result: CurrentPortfolioBuildExportResult,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
    while True:
        teacher_handoff.begin_screen(output, clear_fn, 'Portfolio Build Result')
        _print_result(result, output)
        available = _presentation_available(result)
        _write(output, "")
        if available:
            _write(
                output,
                "1. View Student Portfolio",
                "2. Print Portfolio",
                "3. Open Portfolio Folder",
            )
        _write(
            output,
            "T. Technical details / provenance",
            "B. Return to Portfolio",
        )
        raw = _read(input_fn, "Next action (Enter to return): ")
        if not raw:
            return
        navigation = _navigation(raw)
        if navigation is NavigationChoice.BACK:
            return
        if raw.casefold() == "t":
            teacher_handoff.begin_screen(output, clear_fn, 'Portfolio Build Result')
            _print_result_technical_details(result, output)
            _pause(input_fn)
            continue
        if not available or raw not in {"1", "2", "3"}:
            _write(output, "Please choose a listed action, T, B, M, or Q.")
            _pause(input_fn)
            continue

        presentation_id = result.presentation_artifact_id
        assert presentation_id is not None
        message: tuple[str, ...]
        try:
            if raw == "1":
                open_student_portfolio_html(
                    root,
                    presentation_artifact_id=presentation_id,
                )
                message = (
                    "Student Portfolio opened.",
                    "This is a local view; no delivery or sharing is recorded.",
                )
            elif raw == "2":
                open_printable_student_portfolio(
                    root,
                    presentation_artifact_id=presentation_id,
                )
                message = (
                    "Printable Portfolio opened.",
                    "",
                    "Use your PDF application's Print command to print the "
                    "binder-ready Portfolio.",
                    "Opening the PDF does not mean physical printing occurred.",
                )
            else:
                open_student_portfolio_folder(
                    root,
                    presentation_artifact_id=presentation_id,
                )
                message = (
                    "Portfolio folder opened.",
                    "This is local file access; no delivery or sharing is recorded.",
                )
        except PortfolioOutputOpenError as error:
            teacher_handoff.begin_screen(output, clear_fn, 'Portfolio Build Result')
            _render_post_build_problem(output, error)
            _pause(input_fn)
            continue
        teacher_handoff.begin_screen(output, clear_fn, 'Portfolio Build Result')
        _write(output, *message)
        _pause(input_fn)


def _print_execution_error(
    error: CurrentPortfolioExecutionError, output: TextIO
) -> None:
    _write(
        output,
        "",
        f"Build/export stopped: {error.code}",
        f"Stage: {error.stage}",
    )
    if error.underlying_code is not None:
        _write(output, f"Underlying code: {error.underlying_code}")
    if error.underlying_stage is not None:
        _write(output, f"Underlying stage: {error.underlying_stage}")
    if error.snapshot_build_attempt_id is not None:
        _write(output, f"Durable Attempt: {error.snapshot_build_attempt_id}")
    if error.edition_number is not None:
        _write(output, f"Durable Edition number: {error.edition_number}")
    if error.snapshot_export_artifact_id is not None:
        _write(output, f"Durable Export Artifact: {error.snapshot_export_artifact_id}")
    if error.next_safe_action is not None:
        _write(output, f"Next safe action: {error.next_safe_action}")
    _write(output, "No successor source or current Edition was inferred.")


def run_current_portfolio_build_export_menu(
    *,
    root: Path,
    portfolio_id: str,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution | None = None,
) -> None:
    """Prepare, explicitly confirm, and execute the first-party Current Portfolio."""

    try:
        teacher_handoff.begin_screen(output, clear_fn, 'Build and Export Current Portfolio')
        working = prepare_working_composition(root, portfolio_id)
        if working.disposition != "reuse_exact_current":
            _write(
                output,
                "Build and Export Current Portfolio",
                "",
                "The exact current Working Composition is not ready for building.",
                f"Working Composition disposition: {working.disposition}",
                "Return to Working Composition, freeze the exact current curation,",
                "then prepare this build again. Nothing was written.",
            )
            return
        if working.unplaced_selection_ids:
            _write(
                output,
                "Build and Export Current Portfolio",
                "",
                "Active Selections remain unplaced:",
                *tuple(f"- {item}" for item in working.unplaced_selection_ids),
                "Place, replace, or withdraw them and freeze Working Composition.",
                "Nothing was written.",
            )
            return
        if not working.audience_rules:
            _write(output, "No Audience Rules are available in the bound Profile.")
            return

        _write(
            output,
            "Build and Export Current Portfolio",
            "",
            "Choose one exact Audience Rule from the bound Profile Revision.",
            "The Audience Rule constrains content; it does not identify a recipient.",
        )
        rule_label_counts: dict[tuple[str, str], int] = {}
        for audience_rule in working.audience_rules:
            key = (audience_rule.audience_class, audience_rule.purpose)
            rule_label_counts[key] = rule_label_counts.get(key, 0) + 1

        def render_rule(value: object) -> str:
            audience_class = str(getattr(value, "audience_class"))
            purpose = str(getattr(value, "purpose"))
            label = f"{teacher_term(audience_class)} — {teacher_term(purpose)}"
            if rule_label_counts[(audience_class, purpose)] > 1:
                return f"{label} — {getattr(value, 'audience_rule_id')}"
            return label

        rule = _choose(
            working.audience_rules,
            input_fn=input_fn,
            output=output,
            label="Audience Rule",
            render=render_rule,
        )
        if rule is None:
            return

        preparation = _prepare(
            root=root,
            portfolio_id=portfolio_id,
            audience_rule_id=rule.audience_rule_id,
            audience_context_id=None,
            snapshot_series_id=None,
            acknowledged_obligation_codes=(),
            dependencies=dependencies,
        )
        resolved_preparation = _resolve_exact_choices(
            preparation,
            root=root,
            portfolio_id=portfolio_id,
            audience_rule_id=rule.audience_rule_id,
            input_fn=input_fn,
            output=output,
            dependencies=dependencies,
        )
        if resolved_preparation is None:
            return
        acknowledged_preparation = _acknowledge_obligations(
            resolved_preparation,
            root=root,
            portfolio_id=portfolio_id,
            audience_rule_id=rule.audience_rule_id,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            dependencies=dependencies,
        )
        if acknowledged_preparation is None:
            return
        preparation = acknowledged_preparation

        if not preparation.ready_for_plan_execution:
            teacher_handoff.begin_screen(output, clear_fn, 'Build and Export Current Portfolio')
            print_teacher_current_portfolio_preparation(preparation, output=output)
            _write(
                output,
                "",
                "This preparation is blocked. Nothing was written.",
                "Correct Working Composition, Review, source, or Reflection state",
                "shown above, then prepare again.",
                "T. Technical details / provenance",
            )
            if (
                _read(
                    input_fn,
                    "T for technical details or Enter to finish: ",
                ).casefold()
                == "t"
            ):
                _write(output, "")
                print_current_portfolio_technical_details(
                    preparation,
                    output=output,
                )
            return

        if not snapshot_gate_available(dependencies.snapshot_build_authority_gate):
            _write(output, "Build permissions are unavailable. Nothing was written.")
            _pause(input_fn)
            return

        def render_final_confirmation() -> None:
            print_teacher_current_portfolio_preparation(
                preparation,
                output=output,
            )
            _write(
                output,
                "",
                "Final confirmation",
                "This will create/reuse canonical Snapshot workflow records, acquire",
                "only authorized planned bytes, seal an immutable Edition, verify it,",
                "and create/verify a local directory Export.",
                "When the exact audience policy is student_portfolio, it will then",
                "build and verify the digital and printable Student Portfolio.",
                "It will not advance the current Edition pointer or deliver the Portfolio.",
                "",
                "T. Technical details / provenance",
            )

        def handle_confirmation_action(value: str) -> bool:
            if value.casefold() != "t":
                return False
            teacher_handoff.begin_screen(output, clear_fn, 'Technical Details')
            print_current_portfolio_technical_details(
                preparation,
                output=output,
            )
            _pause(input_fn)
            return True

        if not confirm_exact_phrase(
            expected_phrase="BUILD AND EXPORT CURRENT PORTFOLIO",
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            render_review=render_final_confirmation,
            handle_review_action=handle_confirmation_action,
        ):
            _write(output, "Build/export cancelled. Nothing was written.")
            return
        mutation_actor = actor or _actor(input_fn)
        if mutation_actor is None:
            _write(output, "Build/export cancelled. No actor was supplied.")
            return

        result = execute_prepared_current_portfolio_build(
            root,
            preparation,
            actor=mutation_actor,
            authority_gate=dependencies.snapshot_build_authority_gate,
            source_providers=dependencies.snapshot_source_providers,
        )
        _run_post_build_continuation(
            root=root,
            result=result,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
        )
    except CurrentPortfolioExecutionError as error:
        _print_execution_error(error, output)
    except RuntimeError as error:
        code = getattr(error, "code", error.__class__.__name__)
        _write(output, f"Build/export preparation stopped: {code}", str(error))


__all__ = ["run_current_portfolio_build_export_menu"]
