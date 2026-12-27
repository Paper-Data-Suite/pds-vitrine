"""Teacher-facing guided Candidate review and Selection menu."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TextIO, TypeVar

from pds_core.menu_navigation import NavigationChoice, parse_navigation_choice

from vitrine import teacher_handoff
from vitrine.candidate_evidence_preview_menu import run_candidate_evidence_preview
from vitrine.candidate_inbox import (
    CandidateInboxError,
    CandidateInboxItem,
    CandidateInboxQuery,
)
from vitrine.candidate_review import (
    CandidateReviewDetail,
    CandidateReviewError,
    CandidateReviewPlacementSummary,
    CandidateReviewProfileRequirementSummary,
    CandidateReviewSectionSummary,
    CandidateReviewSelectionSummary,
    CandidateReviewStudentAuthorChoice,
    execute_annotation_action,
    execute_candidate_decision,
    execute_curation_review,
    execute_selection_placement,
    execute_selection_replacement,
    execute_selection_withdrawal,
    execute_typed_reflection_action,
    get_candidate_review_detail,
    list_candidate_review_entries,
    list_candidate_review_section_guidance,
    list_reflection_student_author_choices,
    plan_annotation_creation,
    plan_annotation_revision,
    plan_candidate_decision,
    plan_curation_review,
    plan_reflection_creation,
    plan_reflection_revision,
    plan_selection_placement,
    plan_selection_replacement,
    plan_selection_withdrawal,
)
from vitrine.curation_services import CurationWorkflowError
from vitrine.menu_interactions import confirm_exact_phrase, resolve_required_choice
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import ActorAttribution, CurationTargetRef
from vitrine.teacher_presentation import (
    build_teacher_candidate_detail,
    teacher_term,
)
from vitrine.workflow_context import VitrineWorkflowDependencies

_ChoiceValue = TypeVar("_ChoiceValue")

_ANNOTATION_PURPOSES = (
    "curator_context",
    "source_context",
    "comparison_note",
    "standards_context",
    "caption",
    "accessibility_description",
)
_REVIEW_DECISIONS = (
    "approved",
    "rejected",
    "changes_requested",
    "acknowledged",
    "waived",
)


def _write(output: TextIO, *lines: str) -> None:
    for line in lines:
        print(line, file=output)


def _read(input_fn: InputFunction, prompt: str) -> str:
    try:
        return input_fn(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return "Q"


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


def _numbered_choice(
    value: str,
    choices: Sequence[_ChoiceValue],
) -> _ChoiceValue | NavigationChoice | None:
    navigation = _navigation(value)
    if navigation is not None:
        return navigation
    if not value.isdecimal():
        return None
    index = int(value)
    if index < 1 or index > len(choices):
        return None
    return choices[index - 1]


def _numbered_many(
    value: str,
    choices: Sequence[_ChoiceValue],
) -> tuple[_ChoiceValue, ...] | NavigationChoice | None:
    navigation = _navigation(value)
    if navigation is not None:
        return navigation
    values = tuple(item.strip() for item in value.split(",") if item.strip())
    if not values or any(not item.isdecimal() for item in values):
        return None
    indexes = tuple(int(item) for item in values)
    if len(set(indexes)) != len(indexes):
        return None
    if any(index < 1 or index > len(choices) for index in indexes):
        return None
    return tuple(choices[index - 1] for index in indexes)


def _mutation_actor(
    actor: ActorAttribution | None,
    input_fn: InputFunction,
) -> ActorAttribution | None:
    if actor is not None:
        return actor
    actor_id = _read(input_fn, "Teacher/actor ID (B to cancel): ")
    if _navigation(actor_id) is NavigationChoice.BACK or not actor_id:
        return None
    return ActorAttribution(
        actor_kind="authorized_adult",
        actor_id=actor_id,
        owning_system="local",
        role_snapshot="teacher",
    )


def _teacher_currentness(value: str | None) -> str:
    if value == "current":
        return "Current"
    if value == "stale":
        return "Stale — governing context changed"
    if value == "unresolved":
        return "Currentness needs review"
    return "Unavailable"


def _teacher_selection(value: str) -> str:
    if value == "selected":
        return "Selected"
    if value == "historical_only":
        return "Previously selected"
    return "Not selected"


def _item_line(
    item: CandidateInboxItem,
    *,
    detail: CandidateReviewDetail | None = None,
) -> str:
    evidence_label = (
        item.source_display_label
        if detail is None
        else build_teacher_candidate_detail(detail.inbox_detail).evidence_label
    )
    outcome = teacher_term(item.evaluation_outcome)
    condition = (
        teacher_term(item.candidate_condition)
        if item.candidate_condition is not None
        else "Evaluation only"
    )
    attention = " — NEEDS ATTENTION" if item.attention_needed else ""
    return (
        f"{evidence_label} — {outcome}; {condition}; "
        f"{_teacher_currentness(item.stale_state)}; "
        f"{_teacher_selection(item.selected_state)}{attention}"
    )


def _query_for_category(portfolio_id: str, category: str) -> CandidateInboxQuery:
    if category == "1":
        return CandidateInboxQuery(
            portfolio_id=portfolio_id,
            attention_only=True,
            limit=100,
        )
    if category == "2":
        return CandidateInboxQuery(
            portfolio_id=portfolio_id,
            candidate_conditions=("ready_for_consideration",),
            selected_state="unselected",
            limit=100,
        )
    if category in {"3", "6"}:
        return CandidateInboxQuery(
            portfolio_id=portfolio_id,
            selected_state="selected",
            limit=100,
        )
    if category == "4":
        return CandidateInboxQuery(
            portfolio_id=portfolio_id,
            evaluation_outcomes=("ineligible", "unresolved"),
            limit=100,
        )
    return CandidateInboxQuery(portfolio_id=portfolio_id, limit=100)


def _history_entries(
    root: Path,
    portfolio_id: str,
) -> tuple[CandidateInboxItem, ...]:
    result = list_candidate_review_entries(
        root,
        CandidateInboxQuery(portfolio_id=portfolio_id, limit=100),
    )
    values: list[CandidateInboxItem] = []
    for item in result.items:
        if item.candidate_id is None:
            continue
        detail = get_candidate_review_detail(root, item.entry_id)
        if any(selection.lifecycle_state != "activated" for selection in detail.selections):
            values.append(item)
    return tuple(values)


def _section_capacity(section: CandidateReviewSectionSummary) -> str:
    count = section.active_placement_count
    placed = f"{count} placed"
    if section.maximum_placements is None:
        return f"{placed}; no maximum"
    return f"{placed}; limit {section.maximum_placements}"


def _section_is_actionable(section: CandidateReviewSectionSummary) -> bool:
    return bool(getattr(section, "current_actionable", True))


def _actionable_sections(
    sections: Sequence[CandidateReviewSectionSummary],
) -> tuple[CandidateReviewSectionSummary, ...]:
    return tuple(section for section in sections if _section_is_actionable(section))


def _section_availability(section: CandidateReviewSectionSummary) -> str:
    if _section_is_actionable(section):
        return "Available now"
    reasons = tuple(getattr(section, "unavailability_reason_codes", ()))
    labels = {
        "candidate_not_semantically_eligible": "Candidate fit is not current",
        "section_prohibited": "section is prohibited",
        "section_not_placement_bearing": "not a Placement target",
        "section_full": "at Placement capacity",
        "arrangement_pointer_conflict": "Arrangement needs resolution",
        "selection_already_placed_in_section": "Selection already placed here",
    }
    detail = ", ".join(labels.get(reason, reason) for reason in reasons)
    return f"Not available now — {detail or 'current curation state'}"


def _requirements_for_sections(
    detail: CandidateReviewDetail,
    section_ids: Sequence[str],
) -> tuple[CandidateReviewProfileRequirementSummary, ...]:
    selected = set(section_ids)
    relevant_ids = {
        requirement_id
        for section in detail.sections
        if section.section_id in selected
        for requirement_id in section.relevant_profile_requirement_ids
    }
    return tuple(
        requirement
        for requirement in detail.profile_requirements
        if requirement.requirement_id in relevant_ids
    )


def _section_labels(
    detail: CandidateReviewDetail,
    section_ids: Sequence[str],
) -> str:
    labels = {section.section_id: section.label for section in detail.sections}
    return ", ".join(labels.get(section_id, section_id) for section_id in section_ids)


def _render_detail(output: TextIO, detail: CandidateReviewDetail) -> None:
    view = build_teacher_candidate_detail(detail.inbox_detail)
    status = (
        teacher_term(view.candidate_condition)
        if view.candidate_condition is not None
        else "Evaluation only"
    )
    attention = (
        "Needs attention"
        if view.attention_needed
        else "No current attention signal"
    )
    profile_matches = (
        ", ".join(
            section.label or section.section_id
            for section in view.eligible_sections
        )
        or "No Profile section matches listed"
    )
    _write(
        output,
        "Candidate Review",
        "",
        view.evidence_label,
        "",
        f"Student: {view.subject_label}",
        f"Portfolio: {view.portfolio_label}",
        f"Profile: {view.profile_label} — revision {view.profile_revision}",
        f"Portfolio purpose: {teacher_term(view.profile_purpose)}",
        "",
        "Review status",
        f"Eligibility: {teacher_term(view.evaluation_outcome)}",
        f"Status: {status}",
        f"Currentness: {_teacher_currentness(view.currentness)}",
        f"Attention: {attention}",
        f"Selection: {_teacher_selection(view.selected_state)}",
        "",
    )
    if detail.current_evaluation_differs_from_curation_provenance:
        _write(
            output,
            "Evaluation note: this evidence has a newer review evaluation than",
            "the evaluation attached to existing curation. Existing curation",
            "remains tied to its original evaluation.",
            "",
        )
    if detail.sections:
        _write(
            output,
            "Portfolio fit",
            f"Matches: {profile_matches}",
            "A Profile match is eligibility context; it does not by itself",
            "guarantee current Placement validity.",
            "",
            "Matched Profile section context",
        )
        for index, section in enumerate(detail.sections, 1):
            _write(
                output,
                f"{index}. {section.label} — "
                f"{teacher_term(section.obligation)}; "
                f"{_section_capacity(section)}; "
                f"{_section_availability(section)}",
            )
        _write(output, "")
    if detail.proposals:
        pending = sum(1 for proposal in detail.proposals if proposal.undecided)
        _write(
            output,
            f"Selection proposals: {len(detail.proposals)} total; "
            f"{pending} awaiting decision",
        )
    if detail.selections:
        active = sum(
            1 for selection in detail.selections
            if selection.lifecycle_state == "activated"
        )
        _write(
            output,
            f"Selection history: {len(detail.selections)} record(s); "
            f"{active} active",
        )
    if detail.placements:
        active_placements = sum(
            1 for placement in detail.placements
            if placement.lifecycle_state == "activated"
        )
        _write(output, f"Active placements: {active_placements}")
    if detail.proposals or detail.selections or detail.placements:
        _write(output, "")
    if not detail.selectable:
        _write(
            output,
            "This is an Evaluation-only inbox entry. It is reviewable but not selectable.",
            "No Candidate or rejected Selection Decision will be fabricated.",
        )


def _render_technical_detail(
    output: TextIO,
    detail: CandidateReviewDetail,
) -> None:
    item = detail.inbox_detail.item
    source = detail.source
    _write(
        output,
        "Candidate Review Technical Details / Provenance",
        "",
        f"Source: {item.source_display_label}",
        f"Entry ID: {item.entry_id}",
        f"Candidate ID: {item.candidate_id or '(evaluation only)'}",
        f"Portfolio: {item.portfolio_label or item.portfolio_id}",
        f"Subject: {item.subject_label or item.portfolio_subject_id}",
        f"Profile: {item.profile_label} — {item.profile_purpose}",
        f"Profile Binding: {item.profile_binding_id}",
        f"Profile Revision: {item.portfolio_profile_id}:{item.profile_revision}",
        f"Evaluation outcome: {item.evaluation_outcome or '(none)'}",
        f"Candidate condition: {item.candidate_condition or '(none)'}",
        f"Currentness: {item.stale_state or '(none)'}",
        f"Stale reasons: {', '.join(item.stale_reason_codes) or '(none)'}",
        f"Attention reasons: {', '.join(item.attention_reason_codes) or '(none)'}",
        f"Selection state: {item.selected_state}",
        f"Current review Evaluation: {detail.current_review_evaluation_id or '(none)'}",
        "Curation provenance Evaluation: "
        f"{detail.curation_provenance_evaluation_id or '(none)'}",
        "",
    )
    if detail.current_evaluation_differs_from_curation_provenance:
        _write(
            output,
            "Current review Evaluation differs from immutable curation provenance.",
            "New curation does not retarget the Candidate or historical Selection history.",
            "",
        )
    if source is not None:
        _write(
            output,
            f"Core Publication: {source.core_publication_id}",
            "Publication state: "
            f"{source.observed_series_state} / {source.observed_withdrawal_state}",
            f"Producer module: {source.producer_module_id}",
            f"Producer source: {source.source_record_kind}:{source.source_record_id}",
            f"Producer native revision: {source.native_revision or '(none)'}",
            f"Artifact: {source.artifact_id or '(none)'}",
            "",
        )
    if detail.sections:
        _write(output, "Eligible sections")
        for index, section in enumerate(detail.sections, 1):
            maximum = (
                "unbounded"
                if section.maximum_placements is None
                else str(section.maximum_placements)
            )
            _write(
                output,
                f"{index}. {section.label} ({section.section_id})",
                "   "
                f"{section.obligation}; active {section.active_placement_count}; "
                f"maximum {maximum}; arrangement pointer "
                f"{section.arrangement_pointer_revision}",
                "   "
                f"actionability {getattr(section, 'actionability_operation', 'unknown')}; "
                f"placement-bearing {getattr(section, 'placement_bearing', True)}; "
                f"remaining {getattr(section, 'remaining_capacity', None)}; "
                "pointer state "
                f"{getattr(section, 'arrangement_pointer_state', 'unknown')}; "
                "reasons "
                f"{', '.join(getattr(section, 'unavailability_reason_codes', ())) or '(none)'}",
            )
        _write(output, "")
    if detail.proposals:
        _write(output, "Selection Proposals")
        for proposal in detail.proposals:
            status = "undecided" if proposal.undecided else ", ".join(
                decision.decision for decision in proposal.decisions
            )
            _write(
                output,
                f"- {proposal.selection_proposal_id} — {status}",
                f"  sections: {', '.join(proposal.proposed_section_ids)}",
            )
        _write(output, "")
    if detail.selections:
        _write(output, "Selection history")
        for selection in detail.selections:
            _write(
                output,
                f"- {selection.selection_id} — {selection.lifecycle_state}",
                f"  Evaluation: {selection.candidate_evaluation_id}",
                "  active Placements: "
                f"{', '.join(selection.active_placement_ids) or '(none)'}",
            )
        _write(output, "")
    if not detail.selectable:
        _write(
            output,
            "This is an Evaluation-only inbox entry. It is reviewable but not selectable.",
            "No Candidate or rejected Selection Decision will be fabricated.",
        )


def _choose_sections(
    input_fn: InputFunction,
    output: TextIO,
    sections: Sequence[CandidateReviewSectionSummary],
    *,
    prompt: str,
) -> tuple[str, ...] | None:
    if not sections:
        _write(output, "No currently actionable sections are available.")
        return None
    for index, section in enumerate(sections, 1):
        _write(
            output,
            f"{index}. {section.label} — "
            f"{_section_capacity(section)}",
        )
    raw = _read(input_fn, prompt)
    chosen = _numbered_many(raw, sections)
    if isinstance(chosen, NavigationChoice):
        return None
    if chosen is None:
        _write(output, "Those section numbers are not available.")
        return None
    return tuple(section.section_id for section in chosen)


def _choose_profile_requirements(
    input_fn: InputFunction,
    output: TextIO,
    requirements: Sequence[CandidateReviewProfileRequirementSummary],
) -> tuple[str, ...] | None:
    if not requirements:
        return ()
    _write(output, "Exact Profile requirements (optional)")
    for index, requirement in enumerate(requirements, 1):
        _write(
            output,
            f"{index}. {requirement.title} — "
            f"{teacher_term(requirement.requirement_kind)}",
        )
    raw = _read(
        input_fn,
        "Requirement numbers, comma-separated (Enter for none): ",
    )
    if not raw:
        return ()
    chosen = _numbered_many(raw, requirements)
    if isinstance(chosen, NavigationChoice):
        return None
    if chosen is None:
        _write(output, "Those Profile requirement numbers are not available.")
        return None
    return tuple(item.requirement_id for item in chosen)


def _render_decision_plan(output: TextIO, plan: object, rationale: str | None) -> None:
    _write(
        output,
        "Final Candidate Decision Review",
        "",
        f"Portfolio: {getattr(plan, 'portfolio_id')}",
        f"Candidate: {getattr(plan, 'candidate_id')}",
        "Current review Evaluation: "
        f"{getattr(plan, 'current_review_evaluation_id') or '(none)'}",
        "Curation provenance Evaluation: "
        f"{getattr(plan, 'curation_provenance_evaluation_id')}",
        f"Condition: {getattr(plan, 'candidate_condition')}",
        f"Stale state: {getattr(plan, 'stale_state') or '(none)'}",
        "Stale reasons: "
        f"{', '.join(getattr(plan, 'stale_reason_codes')) or '(none)'}",
        f"Decision: {getattr(plan, 'decision')}",
        f"Proposal: {getattr(plan, 'selection_proposal_id') or '(fresh)'}",
        f"Intended sections: {', '.join(getattr(plan, 'proposed_section_ids'))}",
        "Profile requirements: "
        f"{', '.join(getattr(plan, 'intended_profile_requirement_ids')) or '(none)'}",
        f"Rationale: {rationale or '(none)'}",
        f"Observed Vitrine state revision: {getattr(plan, 'observed_state_revision')}",
        "Placement is a separate explicit action.",
    )


def _decision_flow(
    *,
    root: Path,
    detail: CandidateReviewDetail,
    decision: str,
    selection_proposal_id: str | None,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution | None,
) -> None:
    if selection_proposal_id is None:
        teacher_handoff.begin_screen(output, clear_fn, 'Candidate Decision', legacy='Candidate Decision')
        _write(
            output,
            "",
            "Choose the exact Portfolio section intent for this decision.",
        )
        sections = _choose_sections(
            input_fn,
            output,
            _actionable_sections(detail.sections),
            prompt="Intended section numbers, comma-separated: ",
        )
        if sections is None:
            return
        applicable_requirements = _requirements_for_sections(detail, sections)
        if applicable_requirements:
            teacher_handoff.begin_screen(output, clear_fn, 'Candidate Decision', legacy='Candidate Decision')
            _write(
                output,
                "",
                f"Intended sections: {_section_labels(detail, sections)}",
                "",
            )
        requirements = _choose_profile_requirements(
            input_fn,
            output,
            applicable_requirements,
        )
        if requirements is None:
            return
    else:
        sections = ()
        requirements = ()
    plan = plan_candidate_decision(
        root,
        entry_id=detail.inbox_detail.item.entry_id,
        decision=decision,
        proposed_section_ids=sections,
        intended_profile_requirement_ids=requirements,
        selection_proposal_id=selection_proposal_id,
    )
    if plan.condition_acknowledgement_required:
        _write(
            output,
            "This Candidate has a non-ready condition.",
            "Acknowledging review does not clear the condition or grant authorization.",
        )
        if _read(input_fn, "Type ACKNOWLEDGE to continue reviewing this action: ") != "ACKNOWLEDGE":
            return
    rationale = _read(input_fn, "Rationale (optional): ") or None
    if not confirm_exact_phrase(
        expected_phrase=plan.confirmation_phrase,
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=lambda: _render_decision_plan(output, plan, rationale),
    ):
        return
    mutation_actor = _mutation_actor(actor, input_fn)
    if mutation_actor is None:
        return
    result = execute_candidate_decision(
        root,
        plan,
        actor=mutation_actor,
        authority_gate=dependencies.curation_authority_gate,
        rationale_text=rationale,
    )
    if decision == "select":
        _post_selection_next_action(
            root=root,
            entry_id=detail.inbox_detail.item.entry_id,
            state_revision=result.state_revision,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            dependencies=dependencies,
            actor=mutation_actor,
        )
        return
    teacher_handoff.begin_screen(output, clear_fn, 'Candidate decision recorded.', legacy='Candidate decision recorded.')
    _write(
        output,
        "",
        f"State revision: {result.state_revision}",
    )


def _choose_active_selection(
    input_fn: InputFunction,
    output: TextIO,
    detail: CandidateReviewDetail,
) -> CandidateReviewSelectionSummary | None:
    selections = tuple(
        item for item in detail.selections if item.lifecycle_state == "activated"
    )
    resolution = resolve_required_choice(selections)
    if resolution.disposition == "unavailable":
        _write(output, "No active Selection is available.")
        return None
    if resolution.disposition == "carried_forward":
        selected = resolution.selected
        assert selected is not None
        placement_count = len(selected.active_placement_ids)
        _write(
            output,
            "Using the active Selection for this evidence — "
            f"{placement_count} active placement(s).",
        )
        return selected
    for index, selection in enumerate(resolution.choices, 1):
        placement_count = len(selection.active_placement_ids)
        _write(
            output,
            f"{index}. Active Selection — "
            f"{placement_count} active placement(s)",
        )
    chosen = _numbered_choice(
        _read(input_fn, "Active Selection number: "),
        resolution.choices,
    )
    if chosen is None or isinstance(chosen, NavigationChoice):
        _write(output, "That active Selection number is not available.")
        return None
    return chosen


def _placement_sections_for_selection(
    detail: CandidateReviewDetail,
    selection: CandidateReviewSelectionSummary,
) -> tuple[CandidateReviewSectionSummary, ...]:
    occupied_section_ids = {
        placement.section_id
        for placement in detail.placements
        if placement.selection_id == selection.selection_id
        and placement.lifecycle_state == "activated"
    }
    return tuple(
        section
        for section in _actionable_sections(detail.sections)
        if section.section_id not in occupied_section_ids
    )


def _placement_flow(
    *,
    root: Path,
    detail: CandidateReviewDetail,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution | None,
) -> None:
    teacher_handoff.begin_screen(output, clear_fn, 'Place Selection', legacy='Place Selection')
    _write(output, "")
    selection = _choose_active_selection(input_fn, output, detail)
    if selection is None:
        return
    placement_sections = _placement_sections_for_selection(detail, selection)
    section_resolution = resolve_required_choice(placement_sections)
    if section_resolution.disposition == "unavailable":
        _write(output, "No currently actionable Placement section is available.")
        return
    if section_resolution.disposition == "carried_forward":
        section = section_resolution.selected
        assert section is not None
        _write(
            output,
            f"Placement destination: {section.label} — {_section_capacity(section)}",
        )
    else:
        for index, section_option in enumerate(section_resolution.choices, 1):
            _write(
                output,
                f"{index}. {section_option.label} — "
                f"{_section_capacity(section_option)}",
            )
        chosen_section = _numbered_choice(
            _read(input_fn, "One exact section number for this Placement: "),
            section_resolution.choices,
        )
        if chosen_section is None or isinstance(chosen_section, NavigationChoice):
            _write(output, "That Placement section number is not available.")
            return
        section = chosen_section
    plan = plan_selection_placement(
        root,
        entry_id=detail.inbox_detail.item.entry_id,
        selection_id=selection.selection_id,
        section_id=section.section_id,
    )

    def render_review() -> None:
        _write(
            output,
            "Final Placement Review",
            f"Selection: {plan.selection_id}",
            f"Section: {plan.section_label} ({plan.section_id})",
            f"Current active count: {plan.active_placement_count}",
            "Maximum: "
            f"{plan.maximum_placements if plan.maximum_placements is not None else 'unbounded'}",
            "Observed Arrangement pointer revision: "
            f"{plan.expected_arrangement_pointer_revision}",
            f"Observed Vitrine state revision: {plan.observed_state_revision}",
        )

    if not confirm_exact_phrase(
        expected_phrase=plan.confirmation_phrase,
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=render_review,
    ):
        return
    mutation_actor = _mutation_actor(actor, input_fn)
    if mutation_actor is None:
        return
    result = execute_selection_placement(
        root,
        plan,
        placed_by=mutation_actor,
        authority_gate=dependencies.curation_authority_gate,
    )
    teacher_handoff.begin_screen(output, clear_fn, 'Selection placed.', legacy='Selection placed.')
    _write(
        output,
        "",
        f"Section: {plan.section_label}",
        f"State revision: {result.state_revision}",
    )


def _post_selection_next_action(
    *,
    root: Path,
    entry_id: str,
    state_revision: int,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution,
) -> bool:
    """Offer an explicit Placement continuation from freshly reloaded state."""

    try:
        refreshed = get_candidate_review_detail(root, entry_id)
    except (CandidateInboxError, CandidateReviewError) as error:
        teacher_handoff.begin_screen(output, clear_fn, 'Selection recorded.', legacy='Selection recorded.')
        _write(
            output,
            "",
            f"State revision: {state_revision}",
            "No Placement was created implicitly.",
            "",
            "Current Candidate state could not be refreshed for Placement.",
            "Return to Candidate Review before attempting Placement.",
            f"{error.code}: {error}",
        )
        return True

    active = tuple(
        selection
        for selection in refreshed.selections
        if selection.lifecycle_state == "activated"
    )
    teacher_handoff.begin_screen(output, clear_fn, 'Selection recorded.', legacy='Selection recorded.')
    _write(
        output,
        "",
        f"State revision: {state_revision}",
        "No Placement was created implicitly.",
        "Selection and Placement remain separate explicit actions.",
    )
    if not active:
        _write(
            output,
            "",
            "The refreshed Candidate state has no active Selection available",
            "for Placement. Return to Candidate Review before continuing.",
        )
        return True
    if len(active) != 1:
        _write(
            output,
            "",
            "More than one active Selection requires an explicit choice.",
            "Return to Already selected to choose the Selection to place.",
        )
        return True

    selection = active[0]
    placement_sections = _placement_sections_for_selection(refreshed, selection)
    if not placement_sections:
        _write(
            output,
            "",
            "No currently available Placement destination remains.",
            "The Selection is saved and no Placement was created.",
        )
        return True

    if len(placement_sections) == 1:
        next_action = f"1. Place now in {placement_sections[0].label}"
    else:
        next_action = "1. Place this Selection now"
    _write(
        output,
        "",
        next_action,
        "B. Return to Candidate Review",
    )
    action = _read(input_fn, "Next action (1 or B): ")
    if not action:
        return False
    navigation = _navigation(action)
    if navigation is NavigationChoice.BACK:
        return False
    if action != "1":
        _write(output, "That next action is not available.")
        return True

    _placement_flow(
        root=root,
        detail=refreshed,
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        dependencies=dependencies,
        actor=actor,
    )
    return True


def _withdrawal_flow(
    *,
    root: Path,
    detail: CandidateReviewDetail,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution | None,
) -> None:
    teacher_handoff.begin_screen(output, clear_fn, 'Withdraw Selection', legacy='Withdraw Selection')
    _write(output, "")
    selection = _choose_active_selection(input_fn, output, detail)
    if selection is None:
        return
    reason = _read(input_fn, "Withdrawal reason: ")
    if not reason:
        _write(output, "Withdrawal requires a reason.")
        return
    plan = plan_selection_withdrawal(
        root,
        entry_id=detail.inbox_detail.item.entry_id,
        selection_id=selection.selection_id,
        reason=reason,
    )
    def render_review() -> None:
        _write(
            output,
            "Final Withdrawal Review",
            f"Selection: {plan.selection_id}",
            f"Candidate: {plan.candidate_id}",
            f"Selection Evaluation: {plan.selection_evaluation_id}",
            f"Active Placements: {', '.join(plan.active_placement_ids) or '(none)'}",
            f"Affected sections: {', '.join(plan.affected_section_ids) or '(none)'}",
            f"Reason: {plan.reason}",
            f"Observed Vitrine state revision: {plan.observed_state_revision}",
        )
        for pointer in plan.arrangement_pointers:
            _write(
                output,
                f"- {pointer.section_id}: Arrangement pointer {pointer.pointer_revision}",
            )

    if not confirm_exact_phrase(
        expected_phrase=plan.confirmation_phrase,
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=render_review,
    ):
        return
    mutation_actor = _mutation_actor(actor, input_fn)
    if mutation_actor is None:
        return
    result = execute_selection_withdrawal(
        root,
        plan,
        withdrawn_by=mutation_actor,
        authority_gate=dependencies.curation_authority_gate,
    )
    teacher_handoff.begin_screen(output, clear_fn, 'Selection withdrawn.', legacy='Selection withdrawn.')
    _write(
        output,
        "",
        f"State revision: {result.state_revision}",
    )


def _successor_entries(
    root: Path,
    portfolio_id: str,
    candidate_id: str,
) -> tuple[CandidateInboxItem, ...]:
    result = list_candidate_review_entries(
        root,
        CandidateInboxQuery(portfolio_id=portfolio_id, limit=100),
    )
    return tuple(
        item
        for item in result.items
        if item.candidate_id is not None
        and item.candidate_id != candidate_id
        and item.selected_state != "selected"
    )


def _replacement_dispositions(
    *,
    input_fn: InputFunction,
    output: TextIO,
    placements: Sequence[CandidateReviewPlacementSummary],
    successor_sections: Sequence[CandidateReviewSectionSummary],
) -> dict[str, str | None] | None:
    dispositions: dict[str, str | None] = {}
    for placement in placements:
        _write(
            output,
            f"Placement {placement.placement_id} in {placement.section_label} "
            f"({placement.section_id})",
            "1. Drop this Placement",
        )
        for index, section in enumerate(successor_sections, 2):
            _write(
                output,
                f"{index}. Migrate explicitly to {section.label} ({section.section_id})",
            )
        raw = _read(input_fn, "Disposition number: ")
        if raw == "1":
            dispositions[placement.placement_id] = None
            continue
        if not raw.isdecimal():
            _write(output, "That Placement disposition is not available.")
            return None
        index = int(raw) - 2
        if index < 0 or index >= len(successor_sections):
            _write(output, "That Placement disposition is not available.")
            return None
        dispositions[placement.placement_id] = successor_sections[index].section_id
    return dispositions


def _replacement_flow(
    *,
    root: Path,
    detail: CandidateReviewDetail,
    input_fn: InputFunction,
    output: TextIO,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution | None,
    clear_fn: ClearFunction,
) -> None:
    teacher_handoff.begin_screen(output, clear_fn, 'Replace Selection', legacy='Replace Selection')
    _write(output, "")
    selection = _choose_active_selection(input_fn, output, detail)
    candidate_id = detail.inbox_detail.item.candidate_id
    if selection is None or candidate_id is None:
        return
    successors = _successor_entries(
        root,
        detail.inbox_detail.item.portfolio_id,
        candidate_id,
    )
    if not successors:
        _write(output, "No other unselected positive Candidate is available.")
        return
    successor_details = {
        item.entry_id: get_candidate_review_detail(root, item.entry_id)
        for item in successors
    }
    _write(output, "Choose exact successor Candidate")
    for index, item in enumerate(successors, 1):
        _write(
            output,
            f"{index}. {_item_line(item, detail=successor_details[item.entry_id])}",
        )
    successor_item = _numbered_choice(
        _read(input_fn, "Successor Candidate number: "),
        successors,
    )
    if successor_item is None or isinstance(successor_item, NavigationChoice):
        _write(output, "That successor Candidate number is not available.")
        return
    successor_detail = successor_details[successor_item.entry_id]
    active_placements = tuple(
        item
        for item in detail.placements
        if item.selection_id == selection.selection_id
        and item.lifecycle_state == "activated"
    )
    replacement_sections = _actionable_sections(
        list_candidate_review_section_guidance(
            root,
            successor_item.entry_id,
            operation="replacement",
            selection_id=selection.selection_id,
            releasing_placement_ids=tuple(
                item.placement_id for item in active_placements
            ),
        )
    )
    teacher_handoff.begin_screen(output, clear_fn, 'Replace Selection')
    _render_detail(output, successor_detail)
    proposed_sections = _choose_sections(
        input_fn,
        output,
        replacement_sections,
        prompt="Replacement Proposal section numbers, comma-separated: ",
    )
    if proposed_sections is None:
        return
    dispositions = _replacement_dispositions(
        input_fn=input_fn,
        output=output,
        placements=active_placements,
        successor_sections=replacement_sections,
    )
    if dispositions is None:
        return
    reason = _read(input_fn, "Replacement reason: ")
    if not reason:
        _write(output, "Replacement requires a reason.")
        return
    plan = plan_selection_replacement(
        root,
        entry_id=detail.inbox_detail.item.entry_id,
        selection_id=selection.selection_id,
        successor_entry_id=successor_item.entry_id,
        proposed_section_ids=proposed_sections,
        placement_dispositions=dispositions,
        reason=reason,
    )
    def render_review() -> None:
        _write(
            output,
            "Final Replacement Review",
            f"Old Selection: {plan.selection_id}",
            f"Old Candidate: {plan.candidate_id}",
            f"Successor Candidate: {plan.successor_candidate_id}",
            "Successor current review Evaluation: "
            f"{plan.successor_current_review_evaluation_id or '(none)'}",
            "Successor curation provenance Evaluation: "
            f"{plan.successor_curation_provenance_evaluation_id}",
            f"Successor condition: {plan.successor_candidate_condition}",
            f"Successor stale state: {plan.successor_stale_state or '(none)'}",
            f"Replacement Proposal sections: {', '.join(plan.proposed_section_ids)}",
            f"Reason: {plan.reason}",
            f"Observed Vitrine state revision: {plan.observed_state_revision}",
        )
        for disposition in plan.placement_dispositions:
            _write(
                output,
                f"- {disposition.placement_id}: {disposition.source_section_id} -> "
                f"{disposition.target_section_id or 'DROP'}",
            )
        for pointer in plan.arrangement_pointers:
            _write(
                output,
                f"- {pointer.section_id}: Arrangement pointer {pointer.pointer_revision}",
            )

    if not confirm_exact_phrase(
        expected_phrase=plan.confirmation_phrase,
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=render_review,
    ):
        return
    mutation_actor = _mutation_actor(actor, input_fn)
    if mutation_actor is None:
        return
    result = execute_selection_replacement(
        root,
        plan,
        replaced_by=mutation_actor,
        authority_gate=dependencies.curation_authority_gate,
    )
    teacher_handoff.begin_screen(output, clear_fn, 'Selection replaced.', legacy='Selection replaced.')
    _write(
        output,
        "",
        f"State revision: {result.state_revision}",
    )


def _portfolio_selection_targets(
    root: Path,
    portfolio_id: str,
) -> tuple[tuple[str, CurationTargetRef], ...]:
    rows = list_candidate_review_entries(
        root,
        CandidateInboxQuery(portfolio_id=portfolio_id, limit=100),
    )
    seen: set[str] = set()
    values: list[tuple[str, CurationTargetRef]] = []
    for item in rows.items:
        if item.candidate_id is None:
            continue
        detail = get_candidate_review_detail(root, item.entry_id)
        for selection in detail.selections:
            if selection.selection_id in seen:
                continue
            seen.add(selection.selection_id)
            evidence_label = build_teacher_candidate_detail(
                detail.inbox_detail
            ).evidence_label
            values.append(
                (
                    f"{evidence_label} — {selection.selection_id} — "
                    f"{selection.lifecycle_state}",
                    CurationTargetRef(
                        target_kind="selection",
                        target_id=selection.selection_id,
                    ),
                )
            )
    return tuple(values)


def _choose_target_scope(
    *,
    root: Path,
    detail: CandidateReviewDetail,
    input_fn: InputFunction,
    output: TextIO,
    reflection: bool,
) -> tuple[str, tuple[CurationTargetRef, ...]] | None:
    scopes = ["selection", "placement", "section", "comparison_set"]
    if reflection:
        scopes.append("portfolio")
    for index, scope in enumerate(scopes, 1):
        _write(output, f"{index}. {scope.replace('_', ' ').title()}")
    selected_scope = _numbered_choice(_read(input_fn, "Target scope number: "), scopes)
    if selected_scope is None or isinstance(selected_scope, NavigationChoice):
        _write(output, "That target scope is not available.")
        return None
    if selected_scope == "selection":
        selection_values = detail.selections
        for index, selection_item in enumerate(selection_values, 1):
            _write(
                output,
                f"{index}. {selection_item.selection_id} — "
                f"{selection_item.lifecycle_state}",
            )
        chosen_selection = _numbered_choice(
            _read(input_fn, "Selection number: "),
            selection_values,
        )
        if chosen_selection is None or isinstance(chosen_selection, NavigationChoice):
            return None
        return selected_scope, (
            CurationTargetRef(
                target_kind="selection",
                target_id=chosen_selection.selection_id,
            ),
        )
    if selected_scope == "placement":
        placement_values = detail.placements
        for index, placement_item in enumerate(placement_values, 1):
            _write(
                output,
                f"{index}. {placement_item.placement_id} — "
                f"{placement_item.section_label} — "
                f"{placement_item.lifecycle_state}",
            )
        chosen_placement = _numbered_choice(
            _read(input_fn, "Placement number: "),
            placement_values,
        )
        if chosen_placement is None or isinstance(chosen_placement, NavigationChoice):
            return None
        return selected_scope, (
            CurationTargetRef(
                target_kind="placement",
                target_id=chosen_placement.placement_id,
            ),
        )
    if selected_scope == "section":
        section_values = detail.sections
        for index, section_item in enumerate(section_values, 1):
            _write(
                output,
                f"{index}. {section_item.label} ({section_item.section_id})",
            )
        chosen_section = _numbered_choice(
            _read(input_fn, "Section number: "),
            section_values,
        )
        if chosen_section is None or isinstance(chosen_section, NavigationChoice):
            return None
        return selected_scope, (
            CurationTargetRef(
                target_kind="section",
                target_id=chosen_section.section_id,
            ),
        )
    if selected_scope == "portfolio":
        return selected_scope, (
            CurationTargetRef(
                target_kind="portfolio",
                target_id=detail.inbox_detail.item.portfolio_id,
            ),
        )
    selections = _portfolio_selection_targets(
        root,
        detail.inbox_detail.item.portfolio_id,
    )
    for index, (label, _) in enumerate(selections, 1):
        _write(output, f"{index}. {label}")
    selected_many = _numbered_many(
        _read(input_fn, "Two or more Selection numbers, comma-separated: "),
        selections,
    )
    if selected_many is None or isinstance(selected_many, NavigationChoice):
        _write(output, "Those comparison Selection numbers are not available.")
        return None
    if len(selected_many) < 2:
        _write(output, "Comparison requires at least two explicit Selections.")
        return None
    targets: list[CurationTargetRef] = []
    for _, target in selected_many:
        if reflection:
            role = _read(
                input_fn,
                f"Semantic role for Selection {target.target_id}: ",
            )
            if not role:
                _write(output, "Comparison Reflection roles must be explicit.")
                return None
            targets.append(
                CurationTargetRef(
                    target_kind="selection",
                    target_id=target.target_id,
                    semantic_role=role,
                )
            )
        else:
            targets.append(target)
    return selected_scope, tuple(targets)


def _render_targets(output: TextIO, targets: Sequence[CurationTargetRef]) -> None:
    for target in targets:
        suffix = (
            ""
            if target.target_revision is None
            else f" revision {target.target_revision}"
        )
        role = "" if target.semantic_role is None else f" role={target.semantic_role}"
        _write(
            output,
            f"- {target.target_kind}:{target.target_id}{suffix}{role}",
        )


def _annotation_flow(
    *,
    root: Path,
    detail: CandidateReviewDetail,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution | None,
) -> None:
    teacher_handoff.begin_screen(output, clear_fn, 'Annotation', legacy='Annotation')
    _write(output, "", "1. Create Annotation", "2. Revise Annotation")
    action = _read(input_fn, "Annotation action: ")
    if action == "1":
        for index, purpose_option in enumerate(_ANNOTATION_PURPOSES, 1):
            _write(output, f"{index}. {purpose_option.replace('_', ' ').title()}")
        chosen_purpose = _numbered_choice(
            _read(input_fn, "Purpose number: "),
            _ANNOTATION_PURPOSES,
        )
        if chosen_purpose is None or isinstance(chosen_purpose, NavigationChoice):
            return
        target = _choose_target_scope(
            root=root,
            detail=detail,
            input_fn=input_fn,
            output=output,
            reflection=False,
        )
        if target is None:
            return
        scope, targets = target
        content = _read(input_fn, "Annotation text: ")
        plan = plan_annotation_creation(
            root,
            entry_id=detail.inbox_detail.item.entry_id,
            purpose=chosen_purpose,
            target_scope=scope,
            target_references=targets,
            content=content,
        )
    elif action == "2":
        if not detail.annotations:
            _write(output, "No Annotation revision is connected to this Candidate.")
            return
        for index, annotation_item in enumerate(detail.annotations, 1):
            _write(
                output,
                f"{index}. {annotation_item.annotation_id} revision "
                f"{annotation_item.annotation_revision} — {annotation_item.purpose}",
            )
        chosen_annotation = _numbered_choice(
            _read(input_fn, "Annotation revision number: "),
            detail.annotations,
        )
        if chosen_annotation is None or isinstance(chosen_annotation, NavigationChoice):
            return
        plan = plan_annotation_revision(
            root,
            entry_id=detail.inbox_detail.item.entry_id,
            annotation_id=chosen_annotation.annotation_id,
            content=_read(input_fn, "Replacement Annotation text: "),
        )
    else:
        return
    def render_review() -> None:
        _write(
            output,
            "Final Annotation Review",
            f"Action: {plan.action}",
            f"Purpose: {plan.purpose}",
            f"Scope: {plan.target_scope}",
            f"Observed Vitrine state revision: {plan.observed_state_revision}",
        )
        _render_targets(output, plan.target_references)

    if not confirm_exact_phrase(
        expected_phrase=plan.confirmation_phrase,
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=render_review,
    ):
        return
    mutation_actor = _mutation_actor(actor, input_fn)
    if mutation_actor is None:
        return
    result = execute_annotation_action(
        root,
        plan,
        author=mutation_actor,
        authority_gate=dependencies.curation_authority_gate,
    )
    teacher_handoff.begin_screen(output, clear_fn, 'Annotation recorded.', legacy='Annotation recorded.')
    _write(
        output,
        "",
        f"State revision: {result.state_revision}",
    )


def _reflection_requirements(
    detail: CandidateReviewDetail,
) -> tuple[CandidateReviewProfileRequirementSummary, ...]:
    return tuple(
        item
        for item in detail.profile_requirements
        if item.requirement_kind == "reflection"
    )


def _choose_reflection_student_author(
    *,
    root: Path,
    detail: CandidateReviewDetail,
    input_fn: InputFunction,
    output: TextIO,
    reflection_id: str | None = None,
) -> CandidateReviewStudentAuthorChoice | None:
    choices = list_reflection_student_author_choices(
        root,
        detail.inbox_detail.item.entry_id,
        reflection_id=reflection_id,
    )
    resolution = resolve_required_choice(choices)
    if resolution.disposition == "unavailable":
        _write(
            output,
            "No exact current class-qualified student link is available.",
        )
        return None
    if resolution.disposition == "carried_forward":
        selected = resolution.selected
        assert isinstance(selected, CandidateReviewStudentAuthorChoice)
        reference = selected.student_reference
        _write(
            output,
            "Using the single current student author link:",
            f"{reference.student_id} — {reference.class_id} — {reference.school_year}",
        )
        return selected

    _write(output, "Choose the exact student author link:")
    for index, choice in enumerate(resolution.choices, 1):
        reference = choice.student_reference
        _write(
            output,
            f"{index}. {reference.student_id} — {reference.class_id} — "
            f"{reference.school_year}",
        )
    chosen = _numbered_choice(
        _read(input_fn, "Student author link number: "),
        resolution.choices,
    )
    if chosen is None or isinstance(chosen, NavigationChoice):
        return None
    return chosen


def _reflection_flow(
    *,
    root: Path,
    detail: CandidateReviewDetail,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution | None,
) -> None:
    teacher_handoff.begin_screen(output, clear_fn, 'Reflection', legacy='Reflection')
    _write(
        output,
        "",
        "Paper Reflection is the primary workflow.",
        "This screen records the typed/manual fallback.",
        "",
        "1. Create typed Reflection",
        "2. Revise typed Reflection",
    )
    action = _read(input_fn, "Reflection action: ")
    if action == "1":
        requirements = _reflection_requirements(detail)
        if not requirements:
            _write(output, "The exact bound Profile has no Reflection requirement.")
            return
        for index, requirement_item in enumerate(requirements, 1):
            _write(
                output,
                f"{index}. {requirement_item.title} "
                f"({requirement_item.requirement_id})",
            )
        chosen_requirement = _numbered_choice(
            _read(input_fn, "Reflection requirement number: "),
            requirements,
        )
        if chosen_requirement is None or isinstance(chosen_requirement, NavigationChoice):
            return
        author_choice = _choose_reflection_student_author(
            root=root,
            detail=detail,
            input_fn=input_fn,
            output=output,
        )
        if author_choice is None:
            return
        target = _choose_target_scope(
            root=root,
            detail=detail,
            input_fn=input_fn,
            output=output,
            reflection=True,
        )
        if target is None:
            return
        scope, targets = target
        plan = plan_reflection_creation(
            root,
            entry_id=detail.inbox_detail.item.entry_id,
            reflection_requirement_id=chosen_requirement.requirement_id,
            prompt_id=_read(input_fn, "Prompt ID: "),
            prompt_version=_read(input_fn, "Prompt version: "),
            prompt_snapshot=_read(input_fn, "Prompt snapshot: "),
            target_scope=scope,
            target_references=targets,
            content=_read(input_fn, "Reflection text: "),
            subject_link_id=author_choice.subject_link_id,
        )
    elif action == "2":
        if not detail.reflections:
            _write(output, "No Reflection revision is connected to this Candidate.")
            return
        for index, reflection_item in enumerate(detail.reflections, 1):
            _write(
                output,
                f"{index}. {reflection_item.reflection_id} revision "
                f"{reflection_item.reflection_revision} — "
                f"{reflection_item.reflection_requirement_id}",
            )
        chosen_reflection = _numbered_choice(
            _read(input_fn, "Reflection revision number: "),
            detail.reflections,
        )
        if chosen_reflection is None or isinstance(chosen_reflection, NavigationChoice):
            return
        author_choice = _choose_reflection_student_author(
            root=root,
            detail=detail,
            input_fn=input_fn,
            output=output,
            reflection_id=chosen_reflection.reflection_id,
        )
        if author_choice is None:
            return
        plan = plan_reflection_revision(
            root,
            entry_id=detail.inbox_detail.item.entry_id,
            reflection_id=chosen_reflection.reflection_id,
            content=_read(input_fn, "Replacement Reflection text: "),
            subject_link_id=author_choice.subject_link_id,
        )
    else:
        return
    def render_review() -> None:
        _write(
            output,
            "Final Reflection Review",
            f"Action: {plan.action}",
            f"Requirement: {plan.reflection_requirement_id}",
            f"Prompt: {plan.prompt_id} / {plan.prompt_version}",
            f"Scope: {plan.target_scope}",
            f"Observed Vitrine state revision: {plan.observed_state_revision}",
            "Student author: "
            f"{plan.student_reference.student_id if plan.student_reference else '(unresolved)'}",
            "The authorized adult recorder is not the Reflection author.",
        )
        _render_targets(output, plan.target_references)

    if not confirm_exact_phrase(
        expected_phrase=plan.confirmation_phrase,
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=render_review,
    ):
        return
    mutation_actor = _mutation_actor(actor, input_fn)
    if mutation_actor is None:
        return
    result = execute_typed_reflection_action(
        root,
        plan,
        recorded_by=mutation_actor,
        authority_gate=dependencies.curation_authority_gate,
    )
    teacher_handoff.begin_screen(output, clear_fn, 'Reflection recorded.', legacy='Reflection recorded.')
    _write(
        output,
        "",
        f"State revision: {result.state_revision}",
    )


def _review_targets(
    detail: CandidateReviewDetail,
) -> tuple[tuple[str, str, CurationTargetRef], ...]:
    values: list[tuple[str, str, CurationTargetRef]] = []
    for annotation in detail.annotations:
        values.append(
            (
                f"Annotation {annotation.annotation_id} revision "
                f"{annotation.annotation_revision}",
                "annotation",
                CurationTargetRef(
                    target_kind="annotation",
                    target_id=annotation.annotation_id,
                    target_revision=annotation.annotation_revision,
                ),
            )
        )
    for reflection in detail.reflections:
        values.append(
            (
                f"Reflection {reflection.reflection_id} revision "
                f"{reflection.reflection_revision}",
                "reflection",
                CurationTargetRef(
                    target_kind="reflection",
                    target_id=reflection.reflection_id,
                    target_revision=reflection.reflection_revision,
                ),
            )
        )
    for selection in detail.selections:
        values.append(
            (
                f"Selection {selection.selection_id} — {selection.lifecycle_state}",
                "selection",
                CurationTargetRef(
                    target_kind="selection",
                    target_id=selection.selection_id,
                ),
            )
        )
    for placement in detail.placements:
        values.append(
            (
                f"Placement {placement.placement_id} — {placement.lifecycle_state}",
                "placement",
                CurationTargetRef(
                    target_kind="placement",
                    target_id=placement.placement_id,
                ),
            )
        )
    return tuple(values)


def _approval_requirements(
    detail: CandidateReviewDetail,
) -> tuple[CandidateReviewProfileRequirementSummary, ...]:
    return tuple(
        item for item in detail.profile_requirements if item.requirement_kind == "approval"
    )


def _review_flow(
    *,
    root: Path,
    detail: CandidateReviewDetail,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution | None,
) -> None:
    teacher_handoff.begin_screen(output, clear_fn, 'Curation Review', legacy='Curation Review')
    _write(output, "")
    targets = _review_targets(detail)
    if not targets:
        _write(output, "No exact curation target is available for Review.")
        return
    _write(output, "Curation Review targets")
    for index, (label, _, _) in enumerate(targets, 1):
        _write(output, f"{index}. {label}")
    chosen = _numbered_choice(_read(input_fn, "Review target number: "), targets)
    if chosen is None or isinstance(chosen, NavigationChoice):
        return
    _, scope, target = chosen
    for index, decision_option in enumerate(_REVIEW_DECISIONS, 1):
        _write(output, f"{index}. {decision_option.replace('_', ' ').title()}")
    chosen_decision = _numbered_choice(
        _read(input_fn, "Review decision number: "),
        _REVIEW_DECISIONS,
    )
    if chosen_decision is None or isinstance(chosen_decision, NavigationChoice):
        return
    approvals = _approval_requirements(detail)
    approval_requirement_id: str | None = None
    if approvals:
        _write(output, "0. Do not claim an approval requirement")
        for index, requirement in enumerate(approvals, 1):
            _write(
                output,
                f"{index}. {requirement.title} ({requirement.requirement_id})",
            )
        raw_approval = _read(input_fn, "Approval requirement number: ")
        if raw_approval != "0":
            approval = _numbered_choice(raw_approval, approvals)
            if approval is None or isinstance(approval, NavigationChoice):
                return
            approval_requirement_id = approval.requirement_id
    predecessor_review_decision_id: str | None = None
    if detail.reviews:
        _write(output, "0. No predecessor Review")
        for index, review in enumerate(detail.reviews, 1):
            _write(
                output,
                f"{index}. {review.curation_review_decision_id} — {review.decision}",
            )
        raw_predecessor = _read(input_fn, "Predecessor Review number: ")
        if raw_predecessor != "0":
            predecessor = _numbered_choice(raw_predecessor, detail.reviews)
            if predecessor is None or isinstance(predecessor, NavigationChoice):
                return
            predecessor_review_decision_id = predecessor.curation_review_decision_id
    follow_ups = tuple(
        item.strip()
        for item in _read(input_fn, "Required follow-up codes (comma-separated, optional): ").split(",")
        if item.strip()
    )
    reason = _read(input_fn, "Review reason: ")
    plan = plan_curation_review(
        root,
        entry_id=detail.inbox_detail.item.entry_id,
        target_scope=scope,
        target_references=(target,),
        decision=chosen_decision,
        reason=reason,
        approval_requirement_id=approval_requirement_id,
        required_follow_up_codes=follow_ups,
        predecessor_review_decision_id=predecessor_review_decision_id,
    )
    def render_review() -> None:
        _write(
            output,
            "Final Curation Review",
            f"Decision: {plan.decision}",
            f"Approval requirement: {plan.approval_requirement_id or '(none)'}",
            f"Reason: {plan.reason}",
            f"Observed Vitrine state revision: {plan.observed_state_revision}",
            "Curation approval is not disclosure authorization.",
        )
        _render_targets(output, plan.target_references)

    if not confirm_exact_phrase(
        expected_phrase=plan.confirmation_phrase,
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=render_review,
    ):
        return
    mutation_actor = _mutation_actor(actor, input_fn)
    if mutation_actor is None:
        return
    result = execute_curation_review(
        root,
        plan,
        reviewed_by=mutation_actor,
        authority_gate=dependencies.curation_authority_gate,
    )
    teacher_handoff.begin_screen(output, clear_fn, 'Curation Review recorded.', legacy='Curation Review recorded.')
    _write(
        output,
        "",
        f"State revision: {result.state_revision}",
    )


def _render_history(output: TextIO, detail: CandidateReviewDetail) -> None:
    _write(output, "Complete Candidate Curation History", "")
    for proposal in detail.proposals:
        _write(output, f"Proposal {proposal.selection_proposal_id}")
        for decision in proposal.decisions:
            _write(
                output,
                f"  Decision {decision.selection_decision_id}: {decision.decision}",
            )
    for selection in detail.selections:
        _write(output, f"Selection {selection.selection_id}: {selection.lifecycle_state}")
    for placement in detail.placements:
        _write(output, f"Placement {placement.placement_id}: {placement.lifecycle_state}")
    for annotation in detail.annotations:
        _write(
            output,
            f"Annotation {annotation.annotation_id} revision {annotation.annotation_revision}",
        )
    for reflection in detail.reflections:
        _write(
            output,
            f"Reflection {reflection.reflection_id} revision {reflection.reflection_revision}",
        )
    for review in detail.reviews:
        _write(
            output,
            f"Review {review.curation_review_decision_id}: {review.decision}",
        )


def _review_entry(
    *,
    root: Path,
    entry_id: str,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    actor: ActorAttribution | None,
) -> None:
    detail = get_candidate_review_detail(root, entry_id)
    teacher_handoff.begin_screen(output, clear_fn, 'Review Candidate')
    _render_detail(output, detail)
    if not detail.selectable:
        _write(
            output,
            "",
            "V. View evidence",
            "T. Technical details / provenance",
            "B. Back",
        )
        action = _read(
            input_fn,
            "V to view evidence, T for technical details, or Enter/B to return: ",
        )
        if action.casefold() == "v":
            run_candidate_evidence_preview(
                workspace_root=root,
                detail=detail.inbox_detail,
                dependencies=dependencies,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                actor=actor,
            )
            return _review_entry(
                root=root,
                entry_id=entry_id,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                dependencies=dependencies,
                actor=actor,
            )
        if action.casefold() == "t":
            teacher_handoff.begin_screen(output, clear_fn, 'Review Candidate')
            _render_technical_detail(output, detail)
        return
    active = tuple(
        item for item in detail.selections if item.lifecycle_state == "activated"
    )
    if active:
        has_active_placements = any(
            selection.active_placement_ids for selection in active
        )
        placement_action = (
            "1. Place in another currently available section"
            if has_active_placements
            else "1. Place in a currently available section"
        )
        _write(
            output,
            placement_action,
            "2. Add / revise Annotation",
            "3. Add / revise Reflection",
            "4. Record curation Review",
            "5. Withdraw Selection",
            "6. Replace Selection",
            "7. View complete history",
            "V. View evidence",
            "T. Technical details / provenance",
            "B. Back",
        )
        action = _read(input_fn, "Action: ")
        if _navigation(action) is not None:
            return
        if action == "1":
            _placement_flow(
                root=root,
                detail=detail,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                dependencies=dependencies,
                actor=actor,
            )
        elif action == "2":
            _annotation_flow(
                root=root,
                detail=detail,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                dependencies=dependencies,
                actor=actor,
            )
        elif action == "3":
            _reflection_flow(
                root=root,
                detail=detail,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                dependencies=dependencies,
                actor=actor,
            )
        elif action == "4":
            _review_flow(
                root=root,
                detail=detail,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                dependencies=dependencies,
                actor=actor,
            )
        elif action == "5":
            _withdrawal_flow(
                root=root,
                detail=detail,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                dependencies=dependencies,
                actor=actor,
            )
        elif action == "6":
            _replacement_flow(
                root=root,
                detail=detail,
                input_fn=input_fn,
                output=output,
                dependencies=dependencies,
                actor=actor,
                clear_fn=clear_fn,
            )
        elif action == "7":
            _render_history(output, detail)
        elif action.casefold() == "v":
            run_candidate_evidence_preview(
                workspace_root=root,
                detail=detail.inbox_detail,
                dependencies=dependencies,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                actor=actor,
            )
            return _review_entry(
                root=root,
                entry_id=entry_id,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                dependencies=dependencies,
                actor=actor,
            )
        elif action.casefold() == "t":
            teacher_handoff.begin_screen(output, clear_fn, 'Review Candidate')
            _render_technical_detail(output, detail)
        return

    pending = tuple(proposal for proposal in detail.proposals if proposal.undecided)
    _write(
        output,
        "1. Select for this Portfolio",
        "2. Decline this proposed use",
        "3. Decide an existing Proposal",
        "4. View complete history",
        "V. View evidence",
        "T. Technical details / provenance",
        "B. Not now",
    )
    action = _read(input_fn, "Action: ")
    if _navigation(action) is not None:
        return
    if action == "1":
        _decision_flow(
            root=root,
            detail=detail,
            decision="select",
            selection_proposal_id=None,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            dependencies=dependencies,
            actor=actor,
        )
    elif action == "2":
        _decision_flow(
            root=root,
            detail=detail,
            decision="decline",
            selection_proposal_id=None,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            dependencies=dependencies,
            actor=actor,
        )
    elif action == "3":
        if not pending:
            _write(output, "No undecided Selection Proposal is available.")
            return
        for index, proposal_item in enumerate(pending, 1):
            _write(
                output,
                f"{index}. {teacher_term(proposal_item.proposal_origin)} proposal — "
                f"{_section_labels(detail, proposal_item.proposed_section_ids)}",
            )
        chosen_proposal = _numbered_choice(
            _read(input_fn, "Proposal number: "),
            pending,
        )
        if chosen_proposal is None or isinstance(chosen_proposal, NavigationChoice):
            return
        _write(output, "1. Accept", "2. Decline")
        decision_choice = _read(input_fn, "Decision: ")
        if decision_choice not in {"1", "2"}:
            return
        _decision_flow(
            root=root,
            detail=detail,
            decision="select" if decision_choice == "1" else "decline",
            selection_proposal_id=chosen_proposal.selection_proposal_id,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            dependencies=dependencies,
            actor=actor,
        )
    elif action == "4":
        _render_history(output, detail)
    elif action.casefold() == "v":
        run_candidate_evidence_preview(
            workspace_root=root,
            detail=detail.inbox_detail,
            dependencies=dependencies,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            actor=actor,
        )
        return _review_entry(
            root=root,
            entry_id=entry_id,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            dependencies=dependencies,
            actor=actor,
        )
    elif action.casefold() == "t":
        teacher_handoff.begin_screen(output, clear_fn, 'Review Candidate')
        _render_technical_detail(output, detail)


def run_candidate_review_menu(
    *,
    portfolio_id: str,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    dependencies: VitrineWorkflowDependencies,
    workspace_root: str | Path,
    actor: ActorAttribution | None = None,
) -> None:
    """Run the Portfolio-scoped guided Candidate review and Selection workflow."""

    root = Path(workspace_root)
    while True:
        teacher_handoff.begin_screen(output, clear_fn, 'Review Candidates / Selections', legacy='Review Candidates / Selections')
        _write(
            output,
            "",
            "1. Needs attention",
            "2. Ready to consider",
            "3. Already selected",
            "4. Negative / unresolved",
            "5. All persisted Candidate state",
            "6. Active Selections",
            "7. Selection history",
            "H. Help",
            "B. Back",
            "M. Main Menu",
            "Q. Quit",
        )
        teacher_handoff.notes_hint(output)
        category = _read(input_fn, "Choice: ")
        teacher_handoff.notes_from_safe_menu(category, input_fn=input_fn, output=output, workspace_root=root)
        if category.casefold() == "h":
            teacher_handoff.begin_screen(output, clear_fn, 'Candidate Review Help', legacy='Candidate Review Help')
            _write(
                output,
                "",
                "Review uses persisted Candidate Inbox state and does not run discovery.",
                "Candidate eligibility is not automatic Selection.",
                "Selection is not Placement.",
                "Acknowledging a Candidate condition does not clear it.",
                "Curation approval is not disclosure authorization.",
            )
            _pause(input_fn)
            continue
        if _navigation(category) is not None:
            return
        if category not in {"1", "2", "3", "4", "5", "6", "7"}:
            _write(output, "That review category is not available.")
            _pause(input_fn)
            continue
        try:
            if category == "7":
                items = _history_entries(root, portfolio_id)
            else:
                items = list_candidate_review_entries(
                    root,
                    _query_for_category(portfolio_id, category),
                ).items
            teacher_handoff.begin_screen(output, clear_fn, 'Candidate Review Entries', legacy='Candidate Review Entries')
            _write(output, "")
            if not items:
                _write(output, "No matching persisted Candidate review entries.")
                _pause(input_fn)
                continue
            row_details = {
                item.entry_id: get_candidate_review_detail(root, item.entry_id)
                for item in items
            }
            for index, item in enumerate(items, 1):
                _write(
                    output,
                    f"{index}. {_item_line(item, detail=row_details[item.entry_id])}",
                )
            selected = _numbered_choice(
                _read(input_fn, "Entry number (B to go back): "),
                items,
            )
            if isinstance(selected, NavigationChoice):
                continue
            if selected is None:
                _write(output, "That Candidate review entry number is not available.")
                _pause(input_fn)
                continue
            _review_entry(
                root=root,
                entry_id=selected.entry_id,
                input_fn=input_fn,
                output=output,
                clear_fn=clear_fn,
                dependencies=dependencies,
                actor=actor,
            )
            _pause(input_fn)
        except (CandidateInboxError, CandidateReviewError, CurationWorkflowError) as error:
            code = getattr(error, "code", "candidate_review.problem")
            _write(output, f"{code}: {error}")
            _pause(input_fn)


__all__ = ["run_candidate_review_menu"]
