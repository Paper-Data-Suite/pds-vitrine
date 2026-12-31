import shutil
from dataclasses import replace
from unittest.mock import patch

import pytest
from pds_core.registry_services import (
    PublicationWithdrawalRequest,
    withdraw_publication,
)

from scripts import candidate_fixture_support as c
from scripts import curation_fixture_support as f
from tests.benchmark_teacher_workspace import seed
from tests.test_teacher_session import permit
from tests.test_teacher_workspace import visit
from vitrine.curation_state import project_curation_state
from vitrine.storage import commit_record_batch, load_current_records_with_state

START = ("all", "2", "4", "3")
SAVE = (*START, "all", "SELECT EVIDENCE")


@pytest.fixture
def pair(tmp_path, template):
    root, publication = template
    return shutil.copytree(root, tmp_path / "workspace"), publication


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("group")
    setup = f.build_curation_fixture_workspace(tmp_path)
    root = setup.workspace
    course = "english10_p3"
    module = "vitrine_quillan_fixture"
    with patch.object(c, "CLASS_ID", course):
        c._write_class_context(root)
        publication, _ = c._publish_fixture(
            root,
            module_id=module,
            work_id="literary_analysis",
            producer_contract_version="vitrine_fixture_quillan_academic_work_v1",
            manifest_contract_version="vitrine_fixture_quillan_manifest_v1",
            fixture_path=c.ROOT / "fixtures/producer-adapters/quillan/manifest.json",
            source_record=c.ModuleRecordRef(
                module,
                "submission",
                "submission_alpha",
                "vitrine_fixture_quillan_submission_v1",
            ),
            capabilities=(),
            record_set_id="quillan_fixture_results",
        )
    c.rebuild_academic_catalog(root)
    state, records = load_current_records_with_state(root)
    subject = next(x for x in records if isinstance(x, c.PortfolioSubject))
    link = next(x for x in records if isinstance(x, c.PortfolioSubjectClassLink))
    portfolio = next(
        x
        for x in records
        if isinstance(x, c.Portfolio) and x.portfolio_id == setup.portfolio_id
    )
    binding = next(
        x
        for x in records
        if isinstance(x, f.PortfolioProfileBinding)
        and x.portfolio_id == setup.portfolio_id
    )
    sid = "subject_second"
    pid = "portfolio_second"
    commit_record_batch(
        root,
        (
            replace(subject, portfolio_subject_id=sid),
            replace(
                link,
                portfolio_subject_id=sid,
                subject_link_id="link_second",
                student_reference=replace(link.student_reference, class_id=course),
            ),
            replace(portfolio, portfolio_subject_id=sid, portfolio_id=pid),
            replace(binding, portfolio_id=pid, profile_binding_id="binding_second"),
        ),
        expected_state_revision=state.state_revision,
    )
    f.discover_and_evaluate_candidates(
        root,
        f.CandidateDiscoveryRequest(
            portfolio_id=pid,
            requesting_actor=f.ACTOR,
            requested_purpose="improvement",
            catalog_query=f.PublicationCatalogQuery(
                module_id=module, state="current", limit=20
            ),
            expected_state_revision=f.load_current_state(root).state_revision,
        ),
        producer_registry=f.build_development_fixture_producer_registry(),
        adapter_registry=f.build_development_fixture_adapter_registry(),
        authorization_gate=f.StaticAuthorizationGate("allowed"),
        clock=f.fixed_clock,
    )
    return root, publication


def test_pair(pair):
    root, _ = pair
    state, records = load_current_records_with_state(root)
    log, _ = visit(root, *START, "all", "D", "SELECT EVIDENCE", "5", "q")
    assert "D. Hide details" in log
    assert "Selected 2 items" in log, log
    assert log.count("Place selected work") == 2
    after, updated = load_current_records_with_state(root)
    assert after.state_revision == state.state_revision + 1
    assert len(updated) == len(records) + 8
    assert (
        len(
            {
                s.portfolio_id
                for s in project_curation_state(updated).active_selections()
            }
        )
        == 2
    )
    log, _ = visit(root, *START, "q")
    assert log.count("Already selected") == 2
    assert load_current_records_with_state(root) == (after, updated)


def test_scale(tmp_path):
    root = seed(tmp_path, 30)
    log, _ = visit(root, "all", "1", "1", "Winter", "", "SAVE CLASSES", "5", "q")
    assert log.count("30 · Missing evidence") == 2, log[-900:]


@pytest.mark.parametrize("case", ["cancel", "denied", "withdrawn", "roster", "revoked"])
def test_no_partial_save(pair, case, monkeypatch):
    root, publication = pair
    before = load_current_records_with_state(root)
    seen = []

    def decide(req):
        if req.action == "select_evidence":
            seen.append(req.course)
            if case == "revoked" and len(seen) == 4:
                return replace(permit(req), allowed=False)
            if len(seen) == 2:
                if case == "denied":
                    return replace(permit(req), allowed=False)
                if case == "withdrawn":
                    withdraw_publication(
                        root,
                        PublicationWithdrawalRequest(
                            publication_id=publication, reason="Synthetic withdrawal"
                        ),
                    )
                if case == "roster":
                    monkeypatch.setattr(
                        "vitrine.group_evidence.same_roster", lambda *args: False
                    )
        return permit(req)

    answers = (*START, "all", "", "q") if case == "cancel" else (*SAVE, "", "q")
    log, _ = visit(root, *answers, decide=decide)
    rounds = 0 if case == "cancel" else 2 if case in ("revoked", "roster") else 1
    assert seen == ["english10_p2", "english10_p3"] * rounds, log
    assert before == load_current_records_with_state(root)


def test_ambiguous(pair):
    root, _ = pair
    start = ("all", "2", "4", "1")
    before = load_current_records_with_state(root)
    log, _ = visit(root, *start, "all", "4", "1", "1,2", "q")
    assert log.count("Nothing saved") == 2, log
    assert before == load_current_records_with_state(root)
    log, _ = visit(root, *start, "1,3", "SELECT EVIDENCE", "q")
    assert "Selected 2 items" in log, log


def test_hidden(pair):
    root, _ = pair

    def decide(req):
        if req.action in ("preview_select_evidence", "portfolio_readiness"):
            return replace(permit(req), allowed=False)
        return permit(req)

    log, _ = visit(root, *START, "5", "q", decide=decide)
    assert log.count("Access unavailable") == 4
    assert "Student Feedback" not in log and "student_alpha" not in log


PLACE = ("all", "2", "6", "3")


@pytest.fixture(scope="module")
def chosen_template(template, tmp_path_factory):
    root, publication = template
    copy = shutil.copytree(root, tmp_path_factory.mktemp("chosen") / "workspace")
    log, _ = visit(copy, *SAVE, "q")
    assert "Selected 2 items" in log
    return copy, publication


@pytest.fixture
def chosen(chosen_template, tmp_path):
    root, publication = chosen_template
    return shutil.copytree(root, tmp_path / "workspace"), publication


def test_group_assembly(chosen):
    root, _ = chosen
    before, records = load_current_records_with_state(root)
    log, _ = visit(root, *PLACE, "all", "d", "PLACE WORK", "5", "6", "3", "q")
    assert "Placed 2 items" in log, log
    assert log.count("Already placed") == 2
    assert "Place selected work · Missing" not in log
    after, updated = load_current_records_with_state(root)
    assert after.state_revision == before.state_revision + 1
    assert len(updated) == len(records) + 8
    state = project_curation_state(updated)
    assert len(state.active_placements()) == 2
    for selection in state.active_selections():
        placements = state.active_placements(portfolio_id=selection.portfolio_id)
        assert (
            len(placements) == 1
            and placements[0].selection_id == selection.selection_id
        )
        arrangement = state.current_arrangement(
            selection.portfolio_id, selection.profile_binding_id, "feedback"
        )
        assert arrangement.placement_ids == (placements[0].placement_id,)


@pytest.mark.parametrize("case", ["cancel", "withdrawn", "revoked", "hidden", "roster"])
def test_group_placement_guard(chosen, case, monkeypatch):
    root, publication = chosen
    before = load_current_records_with_state(root)
    seen = []

    def decide(req):
        if case == "hidden" and req.action == "preview_place_evidence":
            return replace(permit(req), allowed=False)
        if req.action == "place_evidence":
            assert (
                req.edit.selection
                and req.edit.candidate
                and req.edit.section == "feedback"
            )
            seen.append(req.course)
            if len(seen) == 4:
                if case == "revoked":
                    return replace(permit(req), allowed=False)
                if case == "withdrawn":
                    withdraw_publication(
                        root,
                        PublicationWithdrawalRequest(
                            publication_id=publication, reason="Synthetic withdrawal"
                        ),
                    )
                if case == "roster":
                    monkeypatch.setattr(
                        "vitrine.group_evidence.same_roster", lambda *args: False
                    )
        return permit(req)

    answers = {"cancel": ("all", "", "q"), "hidden": ("q",)}.get(
        case, ("all", "PLACE WORK", "", "q")
    )
    log, _ = visit(root, *PLACE, *answers, decide=decide)
    if case == "hidden":
        assert "Student Feedback" not in log and "student_alpha" not in log
        assert log.count("Access unavailable") == 2
    assert seen == (
        [] if case in ("cancel", "hidden") else ["english10_p2", "english10_p3"] * 2
    ), log
    assert before == load_current_records_with_state(root)


def test_only_requested_section_and_explicit_subset(pair):
    root, _ = pair
    log, _ = visit(
        root,
        "all",
        "2",
        "4",
        "1",
        "1,3",
        "SELECT EVIDENCE",
        "6",
        "2",
        "6",
        "1",
        "1",
        "PLACE WORK",
        "q",
    )
    assert "No new items available" in log and "Placed 1 item" in log, log
    state = project_curation_state(load_current_records_with_state(root)[1])
    assert len(state.active_selections()) == 2
    (placement,) = state.active_placements()
    assert placement.section_id == "baseline"
    assert placement.portfolio_id == f.CURATION_PORTFOLIO_ID


def test_gallery_mixed_choices(pair):
    from vitrine.curation_services import select_candidate_directly

    root, _ = pair
    log, _ = visit(root, "all", "2", "4", "6", "1,3", "SELECT EVIDENCE", "q")
    assert "Selected 2 items" in log
    before, records = load_current_records_with_state(root)
    state = project_curation_state(records)
    used = {s.candidate_id for s in state.active_selections()}
    (other,) = (
        item
        for item in state.candidates
        if item.portfolio_id == f.CURATION_PORTFOLIO_ID
        and "gallery" in item.eligible_section_ids
        and item.candidate_id not in used
    )
    select_candidate_directly(
        root,
        portfolio_id=other.portfolio_id,
        candidate_id=other.candidate_id,
        selected_by=f.ACTOR,
        proposed_section_ids=("gallery",),
        expected_state_revision=before.state_revision,
        authority_gate=f.StaticCurationAuthorityGate(),
    )
    log, _ = visit(root, "all", "2", "6", "6", "all", "PLACE WORK", "q")
    assert "Choose one" in log and "Placed 1 item" in log, log
    snapshot = load_current_records_with_state(root)
    (placed,) = project_curation_state(snapshot[1]).active_placements()
    assert placed.portfolio_id == "portfolio_second"
    log, _ = visit(root, "all", "2", "6", "6", "1,2", "q")
    assert "Nothing saved" in log
    assert load_current_records_with_state(root) == snapshot
    log, _ = visit(root, "all", "2", "6", "6", "2", "PLACE WORK", "q")
    assert "Placed 1 item" in log
    assert (
        len(
            project_curation_state(
                load_current_records_with_state(root)[1]
            ).active_placements()
        )
        == 2
    )
