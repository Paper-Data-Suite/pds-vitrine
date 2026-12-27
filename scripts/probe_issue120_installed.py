"""Installed-only synthetic acceptance probe, invoked by the guarded lab wrapper."""
from __future__ import annotations

import hashlib
import importlib.metadata as metadata
import json
import os
import platform
import sys
from pathlib import Path


def inventory(root: Path) -> tuple[tuple[str, str | None], ...]:
    return tuple(sorted(
        (p.relative_to(root).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest()
         if p.is_file() else None)
        for p in root.rglob("*")
    ))


def main() -> None:
    root = Path(sys.argv[1])
    assert root.is_absolute() and root.is_dir()
    assert root == Path(os.environ["PDS_WORKSPACE_ROOT"])
    assert not tuple(root.iterdir())
    assert sys.prefix != sys.base_prefix and sys.flags.isolated and sys.flags.dont_write_bytecode
    lab_run = root.parent
    assert Path.cwd() == lab_run / "profile"
    assert json.loads((lab_run / ".pds-vitrine-issue120-run.json").read_text(
        encoding="utf-8"
    )) == {"schema": 1, "fixture_family": "pds-synthetic-lab-v1", "synthetic_only": True}
    assert Path(sys.prefix).resolve() == lab_run / "venv"
    # The guarded launcher supplies only authenticated fixture-support files.
    from pds_core.module_operations import (
        ModuleOperationsRequest,
        invoke_module_attention,
        invoke_module_readiness,
    )
    from pds_core.workspace import resolve_workspace_root

    from scripts.curation_fixture_support import build_curation_fixture_workspace
    from scripts.improvement_portfolio_fixture_support import (
        PORTFOLIO_ID,
        TEACHER,
        ImprovementPortfolioFixture,
        build_improvement_portfolio_fixture,
        fixed_clock,
    )
    from scripts.validate_improvement_portfolio import _start_pipeline
    from scripts.validate_snapshot_workflows import (
        _FixtureAuthorityGate,
        _provider_registry,
        _ReflectionFixtureRenderer,
    )
    from vitrine.attention import (
        evaluate_vitrine_attention,
        evaluate_vitrine_attention_v2,
    )
    from vitrine.snapshot_distribution import create_snapshot_directory_export
    from vitrine.snapshot_materialization import SnapshotRendererRegistry
    from vitrine.snapshot_services import (
        execute_snapshot_build_attempt,
        seal_snapshot_build_attempt,
    )
    assert resolve_workspace_root() == root
    entry = tuple(metadata.entry_points(group="paper_data_suite.module_operations", name="vitrine"))
    assert len(entry) == 1
    profile = entry[0].load()()
    cases: list[str] = []

    def report(workspace: Path):
        before = inventory(workspace)
        result = invoke_module_attention(profile, ModuleOperationsRequest(workspace_root=workspace))
        assert result.report is not None
        assert inventory(workspace) == before
        assert all(x.class_id is None and x.work_ref is None for x in result.report.summaries)
        return result.report

    first = root / "curation"
    first.mkdir()
    setup = build_curation_fixture_workspace(first)
    legacy = evaluate_vitrine_attention(setup.workspace)
    native = evaluate_vitrine_attention_v2(setup.workspace)
    shared = report(setup.workspace)
    assert {x.code: x.count for x in legacy.summaries}["vitrine_candidate_review_pending"] == 6
    assert {x.code: x.count for x in shared.summaries}["vitrine_candidate_review_pending"] == 2
    assert shared.evaluation == "evaluated" and shared.notices == ()
    assert {x.code: x.count for x in shared.summaries} == {
        x.code: x.count for x in native.summaries if x.requirement_level == "required"
    }
    assert report(setup.workspace) == shared
    cases.append("required_only_multi_portfolio_replay")

    for kwargs in ({"class_id": "fictional-class"}, {"active_school_year": "2026-2027"}):
        before = inventory(setup.workspace)
        response = invoke_module_attention(profile, ModuleOperationsRequest(workspace_root=setup.workspace, **kwargs))
        assert response.report.evaluation == "unavailable" and not response.report.summaries
        assert response.report.notices[0].code.endswith("scope_unsupported")
        assert inventory(setup.workspace) == before
    cases.append("class_and_year_scope_refusal")

    blank = root / "blank"
    blank.mkdir()
    assert report(blank).evaluation == "unavailable"
    assert invoke_module_readiness(profile, ModuleOperationsRequest(workspace_root=blank)).report.ready
    assert not tuple(blank.iterdir())
    cases.append("empty_namespace_ready_not_attention_clear")

    second = root / "completed"
    second.mkdir()
    completed = build_improvement_portfolio_fixture(second)
    assert isinstance(completed, ImprovementPortfolioFixture)
    ready = evaluate_vitrine_attention_v2(completed.workspace)
    assert any(x.code == "vitrine_portfolio_ready_to_build" for x in ready.summaries)
    assert not any(x.code == "vitrine_portfolio_ready_to_build" for x in report(completed.workspace).summaries)
    cases.append("ready_status_not_required")
    series, _, plan, attempt = _start_pipeline(completed)
    assert {x.code: x.count for x in report(completed.workspace).summaries}[
        "vitrine_snapshot_recovery_required"
    ] == 1
    cases.append("actual_recovery_required")
    execution = execute_snapshot_build_attempt(
        completed.workspace,
        snapshot_build_attempt_id=attempt.snapshot_build_attempt_id,
        expected_state_revision=completed.state_revision,
        authority_gate=_FixtureAuthorityGate(),
        source_providers=_provider_registry(plan.entry_plans, completed.source_root),
        renderers=SnapshotRendererRegistry((_ReflectionFixtureRenderer(reflection=completed.reflection),)),
        clock=fixed_clock, id_factory=completed.ids,
    )
    sealed = seal_snapshot_build_attempt(
        completed.workspace, execution=execution,
        expected_state_revision=completed.state_revision, sealed_by=TEACHER,
        clock=fixed_clock, id_factory=completed.ids,
    )
    assert {x.code: x.count for x in report(completed.workspace).summaries}[
        "vitrine_export_pending_after_seal"
    ] == 1
    cases.append("actual_pending_export")
    export = create_snapshot_directory_export(
        completed.workspace, snapshot_series_id=series.snapshot_series_id,
        edition_number=sealed.edition.edition_number,
        export_plan_id=plan.export_plans[0].export_plan_id,
        expected_state_revision=completed.state_revision,
        generated_at=fixed_clock(), artifact_id="export-issue120-native",
    )
    native = evaluate_vitrine_attention_v2(completed.workspace)
    assert any(x.code == "vitrine_portfolio_complete" and x.portfolio_id == PORTFOLIO_ID
               for x in native.summaries)
    assert any(x.code == "vitrine_student_presentation_missing" for x in native.summaries)
    shared = report(completed.workspace)
    assert not shared.notices
    assert {x.code: x.count for x in shared.summaries} == {
        x.code: x.count for x in native.summaries
        if x.requirement_level == "required" and not x.code.startswith("vitrine_omission_")
    }
    cases.append("sealed_export_optional_presentation")
    target = next(path for path in export.export_path.rglob("*") if path.is_file())
    target.write_bytes(target.read_bytes() + b"fictional-corruption")
    assert {x.code: x.count for x in report(completed.workspace).summaries}[
        "vitrine_export_verification_problem"
    ] == 1
    cases.append("actual_integrity_required")
    # #123 is a major-release gate; keep receipt groups distinct.
    from scripts.issue123_teacher_journey import exercise as exercise_teacher_menus
    teacher_cases = exercise_teacher_menus(root / "teacher-experience")
    print(json.dumps({
        "status": "VITRINE_ISSUE120_INSTALLED_SYNTHETIC_PASS",
        "core": metadata.version("pds-core"), "vitrine": metadata.version("pds-vitrine"),
        "platform": platform.system(), "machine": platform.machine(),
        "python": platform.python_version(), "cases": cases,
        "teacher_experience_cases": teacher_cases,
        "teacher_experience_status": "VITRINE_ISSUE123_INSTALLED_SYNTHETIC_PASS",
        "production_modified": False, "managed_admission": False,
        "fixture_producer_test_doubles": True,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
