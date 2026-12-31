from dataclasses import replace

import pytest

from tests.benchmark_multi_class import exercise
from tests.benchmark_teacher_workspace import seed
from tests.test_teacher_session import permit
from tests.test_teacher_workspace import visit
from vitrine.models import CurationAnnotation, Portfolio
from vitrine.storage import load_current_records_with_state, write_lock_path

START = ("1,2", "1", "1", "Winter", "1", "Explain.")
SAVE = (*START, "SAVE CLASSES", "q")


def test_lifecycle(tmp_path):
    exercise(seed(tmp_path, 2), 2)


@pytest.mark.parametrize("case", ["cancel", "denied", "preview", "roster", "setup"])
def test_no_partial_effect(tmp_path, monkeypatch, case):
    root = seed(tmp_path, 2)
    original = load_current_records_with_state(root)
    seen = []

    def decide(req):
        if (
            req.action == "list_setup"
            and case == "setup"
            and req.course == "fictional_p2"
        ):
            return replace(permit(req), allowed=False)
        if (
            req.action == "preview_add_guidance"
            and case == "preview"
            and req.course == "fictional_p2"
        ):
            return replace(permit(req), allowed=False)
        if req.action == "add_guidance":
            seen.append(req)
            if len(seen) == 4:
                if case == "denied":
                    return replace(permit(req), allowed=False)
                if case == "roster":
                    monkeypatch.setattr(
                        "vitrine.multi_class.same_roster", lambda *args: False
                    )
        return permit(req)

    answers = {
        "setup": ("all", "q"),
        "preview": (*START, "q"),
        "cancel": (*START, "", "q"),
    }.get(case, SAVE)
    log, _ = visit(root, *answers, decide=decide)
    if case in ("denied", "roster"):
        assert len(seen) == 4 and "No changes saved" in log
        assert len({(r.course, r.students) for r in seen}) == 4
        assert all(r.edit.portfolio == r.plan.proposed_ids.portfolio_id for r in seen)
    if case in ("preview", "setup"):
        assert "Learner" not in log
    assert load_current_records_with_state(root) == original
    assert not write_lock_path(root).exists()


def test_skip_existing_and_repeat(tmp_path):
    root = seed(tmp_path, 2)
    visit(root, "1", "1", "1", "Individual", "1", "CREATE PORTFOLIOS", "q")
    log, _ = visit(root, *SAVE)
    assert "Skip 1" in log and "Saved for 3" in log
    before = load_current_records_with_state(root)
    existing = next(
        p
        for p in before[1]
        if isinstance(p, Portfolio) and p.title_snapshot == "Individual"
    )
    assert not any(
        isinstance(n, CurationAnnotation) and n.portfolio_id == existing.portfolio_id
        for n in before[1]
    )
    log, _ = visit(root, *START, "q")
    assert (
        "No changes needed" in log and load_current_records_with_state(root) == before
    )


def test_add_separately(tmp_path):
    root = seed(tmp_path, 2)
    log, _ = visit(
        root,
        "all",
        "1",
        "1",
        "Winter",
        "",
        "SAVE CLASSES",
        "2",
        "1",
        "Draft.",
        "SAVE CLASSES",
        "q",
    )
    assert log.count("Saved for 4") == 2, log[-600:]
    assert (
        len(
            [
                n
                for n in load_current_records_with_state(root)[1]
                if isinstance(n, CurationAnnotation)
            ]
        )
        == 4
    )


def test_review_names_and_cancel(tmp_path):
    root = seed(tmp_path, 2)
    snapshot = load_current_records_with_state(root)
    log, _ = visit(root, *START, "d", "d", "", "q")
    assert log.count("Learner Example0 (s000)") == 2
    assert log.count("D. Review selected students") == 2
    assert load_current_records_with_state(root) == snapshot


def test_reject_duplicate_indices(tmp_path):
    root = seed(tmp_path, 2)
    before = load_current_records_with_state(root)
    log, _ = visit(root, "1,1", "q")
    assert "Shared setup" not in log and "Growth Profile" not in log
    assert load_current_records_with_state(root) == before


def test_skip_individual_guidance(tmp_path):
    root = seed(tmp_path, 2)
    visit(root, *SAVE)
    visit(
        root, "1", "1", "3", "1", "Explain.", "Individual.", "1", "UPDATE GUIDANCE", "q"
    )
    log, _ = visit(
        root, "all", "1", "3", "1", "Explain.", "Reflect.", "SAVE CLASSES", "q"
    )
    assert "Skip 1" in log and "Saved for 3" in log
    notes = [
        r.content
        for r in load_current_records_with_state(root)[1]
        if isinstance(r, CurationAnnotation)
    ]
    assert notes.count("Individual.") == 1 and notes.count("Reflect.") == 3


def test_wrong_class_decision(tmp_path):
    root = seed(tmp_path, 2)
    original = load_current_records_with_state(root)

    def decide(req):
        if req.action == "edit_guidance":
            raise AssertionError
        if req.action == "create_portfolio" and req.course == "fictional_p2":
            return replace(permit(req), request=replace(req, course="fictional_p1"))
        return permit(req)

    log, _ = visit(root, *SAVE, decide=decide)
    assert "No changes saved" in log
    assert load_current_records_with_state(root) == original
