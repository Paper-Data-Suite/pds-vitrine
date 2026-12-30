"""Synthetic class editions using the reflection-only profile from issue 102."""

from dataclasses import replace
from datetime import datetime, timezone
from io import StringIO

from tests.subject_helpers import make_subject_workspace, teacher_context
from vitrine.curation_services import (
    CurationAuthorityDecision,
    CurationAuthorityRequest,
)
from vitrine.models import (
    ActorAttribution,
    ClassQualifiedStudentRef,
    CurationTargetRef,
    Portfolio,
    PortfolioProfileBinding,
    PortfolioProfileFamily,
    PortfolioProfileLifecycleEvent,
    PortfolioProfileRequirement,
    PortfolioProfileRevision,
    PortfolioReflection,
    ProfileApplicability,
    ProfileAudienceRule,
    ProfileSectionDefinition,
)
from vitrine.portfolio_setup_menu import run_class_portfolios
from vitrine.snapshot_materialization import (
    SnapshotBuildAuthorityDecision,
    SnapshotBuildAuthorityRequest,
)
from vitrine.storage import (
    commit_record_batch,
    load_current_records,
)
from vitrine.subject_services import (
    create_portfolio_subject,
    observe_state_revision,
)
from vitrine.workflow_context import default_workflow_dependencies
from vitrine.working_composition import (
    freeze_prepared_working_composition,
    prepare_working_composition,
)

NOW = datetime(2026, 10, 6, 20, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 10, 6, 20, 5, tzinfo=timezone.utc)
TEACHER = ActorAttribution(
    actor_kind="authorized_adult",
    actor_id="issue102_teacher",
    owning_system="local",
    role_snapshot="teacher",
)
STUDENT = ActorAttribution(
    actor_kind="external_actor",
    actor_id="issue102_student",
    owning_system="local",
    role_snapshot="student",
)


class CurationGate:
    def authorize(self, request: CurationAuthorityRequest) -> CurationAuthorityDecision:
        assert request.operation == "compose_portfolio"
        return CurationAuthorityDecision(
            outcome="allowed",
            authority_reference="issue102_curation",
            reason_codes=("issue102",),
        )


class SnapshotGate:
    def authorize(
        self, request: SnapshotBuildAuthorityRequest
    ) -> SnapshotBuildAuthorityDecision:
        return SnapshotBuildAuthorityDecision(
            outcome="allowed",
            authority_reference="issue102_snapshot",
            reason_codes=("issue102",),
        )


family = PortfolioProfileFamily(
    profile_family_id="family_issue102",
    label="Issue 102 Wheel Profiles",
    purpose_kind="improvement",
    created_at=NOW,
    created_by=TEACHER,
)
section = ProfileSectionDefinition(
    section_id="reflection",
    label="Reflection",
    purpose="One exact student Reflection.",
    order=1,
    obligation="required",
    minimum_placements=0,
    maximum_placements=0,
    allowed_candidate_kinds=("student_work",),
    required_relationship_kinds=(),
    reflection_requirement="required",
)
profile = PortfolioProfileRevision(
    portfolio_profile_id="profile_issue102",
    profile_revision=1,
    profile_family_id=family.profile_family_id,
    predecessor_revision=None,
    label="Completed Portfolio Wheel Profile",
    purpose_kind="improvement",
    applicability=ProfileApplicability(school_years=("2026-2027",)),
    sections=(section,),
    audience_rules=(
        ProfileAudienceRule(
            audience_rule_id="student_review",
            audience_class="student",
            purpose="Student Review",
            allowed_content_classes=("portfolio_index", "reflection"),
            prohibited_content_classes=("private_teacher_note",),
            required_review_classes=(),
            presentation_class="student_portfolio",
        ),
    ),
    created_at=NOW,
    created_by=TEACHER,
    source_authority_references=("issue102_policy",),
)
requirement = PortfolioProfileRequirement(
    portfolio_profile_id=profile.portfolio_profile_id,
    profile_revision=profile.profile_revision,
    requirement_id="reflection_required",
    requirement_kind="reflection",
    obligation="required",
    title="Reflection required",
    statement="One exact section Reflection is required.",
    scope_kind="section",
    satisfaction_class="reflection_presence",
    scope_reference=section.section_id,
    authority_references=("issue102_policy",),
)
lifecycle = PortfolioProfileLifecycleEvent(
    profile_lifecycle_event_id="profile_event_issue102",
    profile_revision=profile.reference,
    event_kind="activated",
    event_at=NOW,
    effective_at=NOW,
    actor=TEACHER,
    reason="Activate Issue #102 wheel Profile.",
    authority_reference="issue102_policy",
)

COURSE = "english10_p2"
YEAR = "2026-2027"


def setup_classroom(root):
    commit_record_batch(
        root, (family, profile, requirement, lifecycle), expected_state_revision=None
    )
    for sid in ("00107", "00421"):
        ref = ClassQualifiedStudentRef(
            class_id=COURSE, school_year=YEAR, student_id=sid
        )
        subject = create_portfolio_subject(
            root,
            ref,
            context=teacher_context(),
            expected_state_revision=observe_state_revision(root),
        )
        portfolio = Portfolio(
            portfolio_id="portfolio_" + sid,
            portfolio_subject_id=subject.subject_ids[0],
            created_at=NOW,
            created_by=TEACHER,
            title_snapshot="Completed Portfolio Acceptance",
        )
        binding = PortfolioProfileBinding(
            profile_binding_id="binding_" + sid,
            portfolio_id=portfolio.portfolio_id,
            profile_revision=profile.reference,
            bound_at=NOW,
            bound_by=TEACHER,
            binding_reason="Issue #102 wheel binding.",
        )
        reflection1 = PortfolioReflection(
            reflection_id="reflection_" + sid,
            reflection_revision=1,
            portfolio_id=portfolio.portfolio_id,
            portfolio_subject_id=subject.subject_ids[0],
            profile_binding_id=binding.profile_binding_id,
            profile_revision=profile.reference,
            reflection_requirement_id=requirement.requirement_id,
            prompt_id="issue102_prompt",
            prompt_version="1",
            prompt_snapshot="Explain what this Portfolio evidence means.",
            author=replace(STUDENT, actor_id="student_" + sid),
            target_scope="section",
            target_references=(
                CurationTargetRef(target_kind="section", target_id=section.section_id),
            ),
            content_mode="inline_text",
            language="en",
            content_format="plain_text",
            content="First completed Portfolio reflection.",
            created_at=NOW,
        )

        commit_record_batch(
            root,
            (portfolio, binding, reflection1),
            expected_state_revision=observe_state_revision(root),
        )
        freeze(root, portfolio.portfolio_id)


def freeze(root, pid):
    freeze_prepared_working_composition(
        root,
        prepare_working_composition(root, pid),
        created_by=TEACHER,
        authority_gate=CurationGate(),
    )


def _class_visit(tmp_path, monkeypatch):
    root = make_subject_workspace(tmp_path)
    setup_classroom(root)
    for mod in ("portfolio_setup_menu", "class_editions"):
        monkeypatch.setattr(
            f"vitrine.{mod}.list_linkable_classes", lambda _: ((COURSE, YEAR),)
        )
    deps = replace(
        default_workflow_dependencies(), snapshot_build_authority_gate=SnapshotGate()
    )

    def visit(*actions, providers=deps):
        out = StringIO()
        answers = iter(["1", "d", "e", *actions, "", "b"])
        run_class_portfolios(
            root,
            input_fn=lambda _: next(answers),
            output=out,
            clear_fn=lambda: None,
            actor=TEACHER,
            open_portfolio=lambda *_: None,
            dependencies=providers,
        )
        assert not list(answers), out.getvalue()[-1100:]
        return out.getvalue()

    return root, visit


def test_batch(tmp_path, monkeypatch):
    root, visit = _class_visit(tmp_path, monkeypatch)
    before = observe_state_revision(root)
    visit("all", "b")
    assert observe_state_revision(root) == before
    log = visit("all", "BUILD EDITIONS")
    assert "2 verified" in log, log[-1300:]
    assert "2 complete" in log
    after = observe_state_revision(root)
    assert "No editions" in visit()
    assert observe_state_revision(root) == after
    original = next(
        a
        for a in load_current_records(root)
        if isinstance(a, PortfolioReflection) and a.portfolio_id == "portfolio_00107"
    )
    commit_record_batch(
        root,
        (
            replace(
                original,
                reflection_revision=2,
                predecessor_reflection_revision=1,
                content="Revised student reflection.",
                created_at=LATER,
            ),
        ),
        expected_state_revision=after,
    )
    freeze(root, original.portfolio_id)
    log = visit("all", "BUILD EDITIONS")
    assert (
        "Ready to update" in log
        and "edition 2 verified" in log
        and "1 verified · 0" in log
    ), log[-1100:]


def test_preflight_and_interruption(tmp_path, monkeypatch):
    from vitrine import class_editions as batch

    root, visit = _class_visit(tmp_path, monkeypatch)
    initial = observe_state_revision(root)
    assert "permissions" in visit(providers=default_workflow_dependencies())

    def missing():
        raise RuntimeError("Missing renderer")

    with monkeypatch.context() as scope:
        scope.setattr(
            batch, "student_portfolio_pdf_renderer_configuration_sha256", missing
        )
        assert "Nothing was built" in visit()
    with monkeypatch.context() as scope:
        scope.setattr(batch, "list_roster_students", lambda *args, **kw: ())
        assert "class changed" in visit("all", "BUILD EDITIONS")
    assert observe_state_revision(root) == initial
    execute = batch.execute_prepared_current_portfolio_build
    calls = []

    def interrupted(path, plan, **kw):
        calls.append(plan.portfolio_id)
        if len(calls) == 2:
            raise OSError("Simulated interruption")
        return execute(path, plan, **kw)

    with monkeypatch.context() as scope:
        scope.setattr(batch, "execute_prepared_current_portfolio_build", interrupted)
        log = visit("all", "BUILD EDITIONS")
        assert "1 verified · 1 still to check" in log and "1 complete" in log
    assert calls == ["portfolio_00107", "portfolio_00421"]
    retry = visit("all", "BUILD EDITIONS")
    assert "1 verified · 0 still to check" in retry and "2 complete" in retry


def test_changed_plan_cannot_follow_another_student():
    from tests.test_current_portfolio_execution import _preparation
    from vitrine.class_editions import _same_plan

    original = _preparation()
    later = replace(
        original,
        observed_state_revision=22,
        preparation_fingerprint="8" * 64,
        working_composition_preparation_fingerprint="9" * 64,
    )
    assert _same_plan(original, later)
    assert not _same_plan(original, replace(later, portfolio_subject_id="other"))
    assert not _same_plan(original, replace(later, generated_reflections=()))
    assert not _same_plan(
        original,
        replace(
            later,
            selected_audience_rule=replace(
                later.selected_audience_rule, purpose="Changed"
            ),
        ),
    )
