"""Issue #120 shared boundary: real owner-created fictional state and faults."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
from pds_core.module_operations import ModuleOperationsRequest, invoke_module_attention

import vitrine.attention as attention
import vitrine.operations_provider as provider
from scripts.curation_fixture_support import build_curation_fixture_workspace
from scripts.snapshot_fixture_support import (
    build_representative_snapshot_fixture_workspace,
)
from vitrine.curation_services import CurationWorkflowError
from vitrine.pds_operations import get_module_operations_profile


def _inventory(root: Path):
    return tuple(sorted(
        (str(p.relative_to(root)), sha256(p.read_bytes()).hexdigest() if p.is_file() else None)
        for p in root.rglob("*")
    ))


def _shared(workspace: Path):
    return provider.evaluate_vitrine_attention_for_core(
        ModuleOperationsRequest(workspace_root=workspace)
    )


def _counts(report):
    return {row.code: row.count for row in report.summaries}


def test_real_multi_portfolio_required_projection(tmp_path: Path):
    setup = build_curation_fixture_workspace(tmp_path)
    before = _inventory(setup.workspace)
    legacy = attention.evaluate_vitrine_attention(setup.workspace)
    v2 = attention.evaluate_vitrine_attention_v2(setup.workspace)
    report = _shared(setup.workspace)
    assert _counts(legacy)["vitrine_candidate_review_pending"] == 6
    assert _counts(v2)["vitrine_candidate_optional_evidence"] == 4
    assert _counts(report)["vitrine_candidate_review_pending"] == 2
    assert "vitrine_candidate_evaluation_unresolved" not in _counts(report)
    assert _counts(report) == {row.code: row.count for row in v2.summaries
                               if row.requirement_level == "required"}
    assert report.notices == ()
    invoked = invoke_module_attention(
        get_module_operations_profile(),
        ModuleOperationsRequest(workspace_root=setup.workspace),
    )
    assert invoked.report == report
    assert all(row.class_id is None and row.work_ref is None for row in report.summaries)
    assert _shared(setup.workspace) == report
    assert _inventory(setup.workspace) == before


def test_real_ready_to_build_is_not_required(tmp_path: Path):
    setup = build_representative_snapshot_fixture_workspace(tmp_path)
    native = attention.evaluate_vitrine_attention_v2(setup.workspace)
    assert "vitrine_portfolio_ready_to_build" in _counts(native)
    report = _shared(setup.workspace)
    assert "vitrine_portfolio_ready_to_build" not in _counts(report)
    assert "vitrine_candidate_review_pending" not in _counts(report)
    assert "vitrine_candidate_evaluation_unresolved" not in _counts(report)


def test_missing_preparation_does_not_promote_legacy_candidate_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    setup = build_curation_fixture_workspace(tmp_path)
    real = attention.prepare_working_composition

    def fail_one(root, portfolio_id):
        if portfolio_id == setup.portfolio_id:
            raise CurationWorkflowError("curation.composition_inconsistent", "PRIVATE_CANARY", stage="preparation")
        return real(root, portfolio_id)

    monkeypatch.setattr(attention, "prepare_working_composition", fail_one)
    before = _inventory(setup.workspace)
    native = attention.evaluate_vitrine_attention_v2(setup.workspace)
    safe = _shared(setup.workspace)
    assert native.notices and safe.notices
    assert _counts(native).get("vitrine_candidate_review_pending", 0) > _counts(safe).get(
        "vitrine_candidate_review_pending", 0
    )
    assert safe.evaluation == "evaluated"
    assert safe.summaries  # independently proven work from second Portfolio
    assert "PRIVATE_CANARY" not in repr(safe)
    assert _inventory(setup.workspace) == before


def test_truncated_inbox_withholds_candidate_counts(tmp_path: Path, monkeypatch):
    setup = build_curation_fixture_workspace(tmp_path)
    real = attention.list_candidate_inbox
    monkeypatch.setattr(attention, "list_candidate_inbox",
                        lambda *a, **k: replace(real(*a, **k), truncated=True))
    report = _shared(setup.workspace)
    assert report.notices and report.summaries
    assert not any(row.code.startswith("vitrine_candidate_") for row in report.summaries)


@pytest.mark.parametrize("kwargs", [
    {"active_school_year": "2026-2027"},
    {"class_id": "fictional-class"},
    {"active_school_year": "2026-2027", "class_id": "fictional-class"},
])
def test_no_scope_widening(tmp_path: Path, monkeypatch, kwargs):
    def forbidden(*a, **k):
        raise AssertionError("unexpected native call")
    monkeypatch.setattr(provider, "evaluate_vitrine_required_attention", forbidden)
    report = provider.evaluate_vitrine_attention_for_core(
        ModuleOperationsRequest(workspace_root=tmp_path, **kwargs)
    )
    assert report.evaluation == "unavailable" and not report.summaries
    assert report.notices[0].code.endswith("scope_unsupported")
    assert not tuple(tmp_path.iterdir())


def test_invalid_scope_unavailable_no_creation(tmp_path: Path):
    root = tmp_path / "not-created"
    assert _shared(root).evaluation == "unavailable"
    assert not root.exists()
    assert _shared(tmp_path).evaluation == "unavailable"
    assert not tuple(tmp_path.iterdir())


def test_no_native_fallback_report_accepted(tmp_path: Path):
    setup = build_curation_fixture_workspace(tmp_path)
    native = attention.evaluate_vitrine_attention_v2(setup.workspace)
    assert provider.project_vitrine_required_attention_to_core(native).evaluation == "unavailable"


def test_reject_unknown_or_inconsistent_required_signatures(tmp_path: Path):
    setup = build_curation_fixture_workspace(tmp_path)
    safe = attention.evaluate_vitrine_required_attention(setup.workspace)
    item = next(row for row in safe.summaries if row.requirement_level == "required")
    for malformed in (
        replace(item, code="private_canary"),
        replace(item, label="PRIVATE_CANARY"),
        replace(item, count_unit="other_unit"),
        replace(item, count=0),
        replace(item, next_action=replace(item.next_action, action_id="private_canary")),
    ):
        projected = provider.project_vitrine_required_attention_to_core(
            replace(safe, summaries=(malformed,))
        )
        assert projected.evaluation == "unavailable"
        assert not projected.summaries
        assert "CANARY" not in repr(projected)


def test_moving_revision_unavailable(tmp_path: Path, monkeypatch):
    setup = build_curation_fixture_workspace(tmp_path)
    real = attention.load_current_state
    monkeypatch.setattr(attention, "load_current_state",
                        lambda root: replace(real(root), state_revision=real(root).state_revision+1))
    report = _shared(setup.workspace)
    assert report.evaluation == "unavailable" and not report.summaries
