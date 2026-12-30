"""Negative controls for Vitrine-owned request boundaries."""

from dataclasses import replace

import pytest

from scripts.curation_fixture_support import (
    STUDENT_ACTOR,
    build_curation_fixture_workspace,
)
from tests.test_snapshot_materialization import _attempt, _AuthorityGate, _plan
from vitrine.curation_services import CurationWorkflowError, propose_candidate_selection
from vitrine.models.errors import VitrineModelValidationError
from vitrine.reflection_authority import ReflectionScope
from vitrine.snapshot_materialization import SnapshotMaterializationError, _authorize
from vitrine.snapshot_services import _ApprovedAuthorityGate, _external_build_authority
from vitrine.storage import load_current_state


class Unavailable:
    def authorize(self, request):
        raise TimeoutError("private provider details")


def test_provider_outage_preserves_curation_state(tmp_path):
    setup = build_curation_fixture_workspace(tmp_path)
    before = load_current_state(setup.workspace)
    with pytest.raises(CurationWorkflowError) as error:
        propose_candidate_selection(
            setup.workspace,
            portfolio_id=setup.portfolio_id,
            candidate_id=setup.candidate("evidence_selected").candidate_id,
            proposer=STUDENT_ACTOR,
            proposal_origin="student",
            proposed_section_ids=("baseline",),
            expected_state_revision=before.state_revision,
            authority_gate=Unavailable(),
        )
    assert error.value.code == "curation.authority_unresolved"
    assert "private provider details" not in str(error.value)
    assert load_current_state(setup.workspace) == before


def test_materialization_fails_closed_on_provider_outage():
    plan = _plan(b"work")
    with pytest.raises(SnapshotMaterializationError) as failure:
        _authorize(plan, _attempt(plan), Unavailable())
    assert failure.value.code == "snapshot.authority_unresolved"
    assert "private provider details" not in str(failure.value)


def test_approved_build_decision_only_matches_exact_request():
    plan = _plan(b"work")
    attempt = _attempt(plan)
    request, decision = _external_build_authority(
        plan, attempt, _AuthorityGate("allowed")
    )
    gate = _ApprovedAuthorityGate(request, decision)
    assert _authorize(plan, attempt, gate) == decision
    for field in (
        "snapshot_series_id",
        "snapshot_build_request_id",
        "snapshot_build_plan_id",
        "snapshot_build_attempt_id",
        "portfolio_id",
        "portfolio_subject_id",
        "profile_binding_id",
        "actor",
    ):
        other = (
            replace(request.actor, actor_id="another_teacher")
            if field == "actor"
            else "other"
        )
        with pytest.raises(SnapshotMaterializationError) as blocked:
            gate.authorize(replace(request, **{field: other}))
        assert blocked.value.code == "snapshot.authority_denied"


def test_reflection_scope_cannot_mix_actions():
    issue = ReflectionScope(
        action="issue_paper",
        prompt_id="prompt",
        prompt_version="1",
        subject_link_id="link",
        page_count=1,
    )
    for changed in (
        dict(page_count=0),
        dict(subject_link_id=None),
        dict(action="record_typed"),
        dict(action="reflect"),
        dict(confirmation_id="confirmation"),
    ):
        with pytest.raises(VitrineModelValidationError):
            replace(issue, **changed)
    confirm = replace(
        issue,
        action="confirm_authorship",
        page_count=None,
        issuance_id="issue",
        evidence_ids=("sheet1", "sheet2"),
    )
    for changed in (
        dict(action="finalize_paper"),
        dict(issuance_id=None),
        dict(evidence_ids=()),
        dict(evidence_ids=("sheet1", "sheet1")),
    ):
        with pytest.raises(VitrineModelValidationError):
            replace(confirm, **changed)


def test_reflection_request_must_match_operation_and_revision():
    from vitrine.curation_services import CurationAuthorityRequest

    request = CurationAuthorityRequest(
        operation="reflect",
        portfolio_id="portfolio",
        portfolio_subject_id="subject",
        profile_binding_id="binding",
        profile_revision_id="profile",
        profile_revision_number=1,
        actor=STUDENT_ACTOR,
        observed_state_revision=5,
        reflection_scope=ReflectionScope(
            action="create_direct", prompt_id="question", prompt_version="1"
        ),
    )
    for change in (
        {"operation": "annotate"},
        {"reflection_scope": None},
        {"observed_state_revision": None},
        {"observed_state_revision": 0},
    ):
        with pytest.raises(CurationWorkflowError) as error:
            replace(request, **change)
        assert error.value.stage == "authority_request"
