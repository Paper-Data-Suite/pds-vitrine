from io import StringIO

from scripts.curation_fixture_support import StaticCurationAuthorityGate
from tests.test_portfolio_setup_menu import (
    ACTOR,
    _install_profile,
    make_subject_workspace,
    teacher_context,
)
from vitrine.models import ClassQualifiedStudentRef, CurationAnnotation
from vitrine.portfolio_services import list_portfolios
from vitrine.portfolio_setup_menu import run_class_portfolios
from vitrine.storage import load_current_records
from vitrine.subject_services import create_portfolio_subject, observe_state_revision


def test_class_actions(tmp_path, monkeypatch):
    root = make_subject_workspace(tmp_path)
    course, year = "english10_p2", "2026-2027"
    for sid in ("00107", "00421"):
        create_portfolio_subject(
            root,
            ClassQualifiedStudentRef(class_id=course, school_year=year, student_id=sid),
            context=teacher_context(),
            expected_state_revision=observe_state_revision(root),
        )
    _install_profile(root)
    for module in ("portfolio_setup_menu", "class_updates"):
        monkeypatch.setattr(
            f"vitrine.{module}.list_linkable_classes",
            lambda _: ((course, year), ("csp_p1", year)),
        )

    def visit(*steps, gate=None):
        answers = iter(["1", "s", "1", "1", "Winter", *steps, "b"])
        out = StringIO()

        def read(prompt):
            try:
                return next(answers)
            except StopIteration:
                raise AssertionError(out.getvalue()[-750:] + prompt) from None

        run_class_portfolios(
            root,
            input_fn=read,
            output=out,
            clear_fn=lambda: None,
            actor=ACTOR,
            open_portfolio=lambda *_: None,
            reflection_gate=gate or StaticCurationAuthorityGate(),
        )
        assert not list(answers), out.getvalue()[-700:]
        return out.getvalue()

    visit("a", "all", "b", "")
    assert not list_portfolios(root)
    from vitrine import class_updates

    with monkeypatch.context() as scoped:
        roster = class_updates.list_roster_students(
            root, class_id=course, school_year=year
        )
        calls = iter([roster, ()])
        scoped.setattr(
            class_updates, "list_roster_students", lambda *a, **kw: next(calls)
        )
        assert "class changed" in visit("a", "all", "CREATE PORTFOLIOS", "")
        assert not list_portfolios(root)
    log = visit("a", "all", "CREATE PORTFOLIOS", "")
    assert len(list_portfolios(root)) == 2, log[-700:]
    assert "already has" in visit("a", "")
    text = "Explain one revision."
    assert "Permission" in visit(
        "g",
        "1",
        text,
        "all",
        "ADD GUIDANCE",
        "",
        gate=StaticCurationAuthorityGate("denied"),
    )
    assert not any(
        isinstance(a, CurationAnnotation) for a in load_current_records(root)
    )
    log = visit("g", "1", text, "all", "ADD GUIDANCE", "")
    notes = [a for a in load_current_records(root) if isinstance(a, CurationAnnotation)]
    assert len({a.portfolio_id for a in notes}) == 2, log[-700:]
    assert all(a.content == text for a in notes)
    assert "previously added" in visit("g", "1", text, "")
    assert "check student links" in visit("c", "2", "a", "")

    visit("f", "Jay", "g", "1", "Check citations.", "all", "ADD GUIDANCE", "")
    assert (
        len(
            [a for a in load_current_records(root) if isinstance(a, CurationAnnotation)]
        )
        == 3
    )
