from dataclasses import replace

import pytest

from tests.benchmark_class_batch import exercise
from tests.benchmark_teacher_workspace import seed
from tests.test_teacher_session import permit
from tests.test_teacher_workspace import visit
from vitrine.portfolio_services import list_portfolios
from vitrine.storage import load_current_records_with_state, store, write_lock_path

CREATE = ("1", "1", "1", "Winter", "all", "CREATE PORTFOLIOS", "q")


def test_full_workflow(tmp_path):
    exercise(seed(tmp_path, 3), 3)


@pytest.mark.parametrize("kind", ["deny", "expire", "interrupt", "roster"])
def test_guard_before_first_record(tmp_path, monkeypatch, kind):
    root = seed(tmp_path, 3)
    before = load_current_records_with_state(root)
    calls = []
    now = 100

    def decide(req):
        nonlocal now
        if req.action == "create_portfolio":
            calls.append(req)
            if len(calls) == 1 and kind == "expire":
                return replace(permit(req), expires=101)
            if len(calls) == 3:
                if kind == "expire":
                    now = 102
                if kind == "deny":
                    return replace(permit(req), allowed=False)
                if kind == "interrupt":
                    raise KeyboardInterrupt
                if kind == "roster":
                    monkeypatch.setattr(
                        "vitrine.class_batch.list_roster_students", lambda *a, **kw: ()
                    )
        return permit(req)

    with monkeypatch.context() as m:
        m.setattr(
            "vitrine.teacher_session.TeacherSession.__init__",
            init_with_clock(lambda: now),
        )
        log, _ = visit(root, *CREATE, decide=decide)
    assert "Nothing saved" in log and len(calls) == 3
    assert not write_lock_path(root).exists()
    assert load_current_records_with_state(root) == before
    monkeypatch.undo()
    assert "3 saved" in visit(root, *CREATE)[0]


def init_with_clock(clock):
    from vitrine.teacher_session import TeacherSession

    init = TeacherSession.__init__

    def wrapped(self, *args, **kwargs):
        init(self, *args, **{**kwargs, "clock": clock})

    return wrapped


@pytest.mark.parametrize("published", [False, True])
def test_interruption(tmp_path, monkeypatch, published):
    root = seed(tmp_path, 3)

    def fail(*args, **kwargs):
        raise RuntimeError("simulated interruption")

    with monkeypatch.context() as m:
        m.setattr(store, "load_current_record_graph" if published else "_publish", fail)
        log, _ = visit(root, *CREATE)
    assert len(list_portfolios(root)) == (3 if published else 0)
    assert not write_lock_path(root).exists()
    if published:
        assert "verification stopped" in log
        assert visit(root, "1", "1", "1", "Winter", "q")[0].count("already has") == 3
    else:
        assert "interrupted" in log


def test_guidance_revocation_preserves_prior_class(tmp_path):
    root = seed(tmp_path, 3)
    visit(root, *CREATE)
    before = load_current_records_with_state(root)
    seen = []

    def decide(req):
        if req.action == "add_guidance":
            seen.append(req)
            if len(seen) == 3:
                return replace(permit(req), allowed=False)
        return permit(req)

    log, _ = visit(
        root, "1", "1", "2", "1", "Draft.", "all", "ADD GUIDANCE", "q", decide=decide
    )
    assert "Nothing saved" in log and len(seen) == 3
    assert load_current_records_with_state(root) == before


def test_batch_workflow_checks_before_write(tmp_path, monkeypatch):
    root = seed(tmp_path, 2)
    original = load_current_records_with_state(root)
    checked = []

    def reject(records):
        checked.append(len(records))
        raise ValueError("synthetic invalid workflow")

    monkeypatch.setattr("vitrine.class_batch._validate_workflow_records", reject)
    log, _ = visit(root, *CREATE)
    assert checked == [len(original[1]) + 4]
    assert "synthetic invalid workflow" not in log
    assert load_current_records_with_state(root) == original
    assert not write_lock_path(root).exists()


def test_later_class_denied_first_class_intact(tmp_path):
    root = seed(tmp_path, 2)
    visit(root, *CREATE)
    first = load_current_records_with_state(root)

    def deny(req):
        return replace(permit(req), allowed=req.action != "create_portfolio")

    log, _ = visit(root, "2", *CREATE[1:], decide=deny)
    assert "Nothing saved" in log
    assert load_current_records_with_state(root) == first
    assert len(list_portfolios(root)) == 2
