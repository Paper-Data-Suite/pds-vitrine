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
