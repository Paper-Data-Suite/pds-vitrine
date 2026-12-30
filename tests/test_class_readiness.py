from dataclasses import replace
from io import StringIO

from tests.test_portfolio_completion_issue103 import _history, _working
from tests.test_portfolio_setup_menu import (
    ACTOR,
    _install_profile,
    make_subject_workspace,
    teacher_context,
)
from vitrine.class_readiness import describe
from vitrine.models import ClassQualifiedStudentRef
from vitrine.portfolio_completion import project_portfolio_completion
from vitrine.portfolio_setup_menu import run_class_portfolios
from vitrine.subject_services import create_portfolio_subject, observe_state_revision
from vitrine.working_composition import WorkingCompositionRequirementSummary


def test_status():
    working = _working()
    status = project_portfolio_completion(working, _history(composition_revision=2))
    assert not describe(working, status).complete
    assert "Finish student copy" in describe(working, status).action
    status = project_portfolio_completion(
        working, _history(composition_revision=2, with_presentation=True)
    )
    assert describe(working, status).complete
    assert (
        describe(working, replace(status, state="update_ready")).action
        == "Ready to update"
    )
    assert (
        describe(working, replace(status, state="ready_to_build")).action
        == "Ready to build"
    )
    req = WorkingCompositionRequirementSummary(
        "reflection",
        "Reflection",
        "Reflect",
        "reflection",
        "required",
        "section",
        "reflection",
        "reflection_presence",
        "unresolved_missing",
        True,
        (),
    )
    working = replace(working, requirements=(req,))
    status = project_portfolio_completion(working, _history(composition_revision=2))
    assert describe(working, status).action == "Awaiting reflection"
    assert (
        "Check saved work"
        in describe(
            working, replace(status, state="recovery_or_integrity_blocked")
        ).action
    )


def test_dashboard(tmp_path, monkeypatch):
    root = make_subject_workspace(tmp_path)
    course, year = "english10_p2", "2026-2027"
    create_portfolio_subject(
        root,
        ClassQualifiedStudentRef(class_id=course, school_year=year, student_id="00107"),
        context=teacher_context(),
        expected_state_revision=None,
    )
    _install_profile(root)
    monkeypatch.setattr(
        "vitrine.portfolio_setup_menu.list_linkable_classes",
        lambda _: ((course, year), ("csp_p1", year)),
    )
    monkeypatch.setattr(
        "vitrine.class_updates.list_linkable_classes", lambda _: ((course, year),)
    )
    opened = []

    def visit(*steps):
        out = StringIO()
        answers = iter(["1", "d", *steps, "b"])
        run_class_portfolios(
            root,
            input_fn=lambda _: next(answers),
            output=out,
            clear_fn=lambda: None,
            actor=ACTOR,
            open_portfolio=lambda pid, actor, label: opened.append(pid),
        )
        assert not list(answers)
        return out.getvalue()

    log = visit("s", "1", "1", "Winter", "a", "all", "CREATE PORTFOLIOS", "")
    assert "Create portfolio" in log and "Missing evidence" in log, log[-900:]
    revision = observe_state_revision(root)
    log = visit("t", "1", "c", "2")
    assert len(opened) == 1 and "Check student link" in log
    assert "Missing evidence" not in log.split("csp_p1 ·")[-1]
    monkeypatch.setattr(
        "vitrine.portfolio_setup_menu.load_current_state",
        lambda _: type("Stale", (), {"state_revision": -1}),
    )
    assert "Portfolios changed" in visit("1")
    assert len(opened) == 1 and revision == observe_state_revision(root)


def test_attention_filter_keeps_numbering_and_refreshes(tmp_path, monkeypatch):
    from vitrine.class_readiness import Readiness

    root = make_subject_workspace(tmp_path)
    course, year = "english10_p2", "2026-2027"
    _install_profile(root)
    revision = observe_state_revision(root)
    opened = []

    def dashboard(*args):
        return revision, {
            "00107": Readiness("Complete", "first", True),
            "00421": Readiness("Complete", "second", True)
            if opened
            else Readiness("Awaiting reflection", "second"),
        }

    monkeypatch.setattr("vitrine.portfolio_setup_menu.readiness", dashboard)
    monkeypatch.setattr(
        "vitrine.portfolio_setup_menu.list_linkable_classes",
        lambda _: ((course, year),),
    )
    answers = iter(["1", "d", "t", "1", "b"])
    out = StringIO()
    run_class_portfolios(
        root,
        input_fn=lambda _: next(answers),
        output=out,
        clear_fn=lambda: None,
        actor=None,
        open_portfolio=lambda pid, actor, label: opened.append(pid),
    )
    assert opened == ["second"]
    assert (
        "2 complete" in out.getvalue() and "No outstanding students" in out.getvalue()
    )
