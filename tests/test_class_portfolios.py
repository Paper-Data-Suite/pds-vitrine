from io import StringIO

from tests.test_portfolio_setup_menu import (
    ACTOR,
    _install_profile,
    make_subject_workspace,
)
from vitrine.portfolio_services import list_portfolios
from vitrine.portfolio_setup_menu import run_class_portfolios


def test_shared_setup(tmp_path, monkeypatch):
    workspace = make_subject_workspace(tmp_path)
    _install_profile(workspace)
    monkeypatch.setattr(
        "vitrine.portfolio_setup_menu.list_linkable_classes",
        lambda _: (("english10_p2", "2026-2027"), ("csp_p1", "2026-2027")),
    )
    output = StringIO()
    opened = []
    answers = iter(
        [
            "1",
            "s",
            "1",
            "1",
            "Fall writing",
            "f",
            "Jay",
            "1",
            "1",
            "1",
            "I teach this student",
            "create portfolio",
            "1",
            "1",
            "c",
            "2",
            "1",
            "1",
            "1",
            "I teach this class",
            "create portfolio",
            "b",
        ]
    )

    def read(prompt):
        try:
            return next(answers)
        except StopIteration:
            raise AssertionError(output.getvalue()[-1200:]) from None

    run_class_portfolios(
        workspace,
        input_fn=read,
        output=output,
        clear_fn=lambda: None,
        actor=ACTOR,
        open_portfolio=lambda pid, actor, label: opened.append(pid),
    )
    portfolios = list_portfolios(workspace)
    assert len(portfolios) == 2
    assert len({p.portfolio_subject_id for p in portfolios}) == 2
    assert all(p.title_snapshot == "Fall writing" for p in portfolios)
    assert len(opened) == 1 and opened[0] in {p.portfolio_id for p in portfolios}
    assert output.getvalue().count("Choose Improvement Profile") == 1
    assert "Created this session across classes: 2" in output.getvalue()


def test_stop_mid_class_preserves_completed_students(tmp_path, monkeypatch):
    workspace = make_subject_workspace(tmp_path)
    _install_profile(workspace)
    monkeypatch.setattr(
        "vitrine.portfolio_setup_menu.list_linkable_classes",
        lambda _: (("english10_p2", "2026-2027"),),
    )
    answers = iter(
        [
            "1",
            "s",
            "1",
            "1",
            "Winter",
            "1",
            "1",
            "1",
            "I teach this student",
            "create portfolio",
            "r",
            "1",
            "1",
            "1",
            "I teach this class",
            "b",
            "b",
        ]
    )
    output = StringIO()
    run_class_portfolios(
        workspace,
        input_fn=lambda _: next(answers),
        output=output,
        clear_fn=lambda: None,
        actor=ACTOR,
        open_portfolio=lambda *_: None,
    )
    assert [p.title_snapshot for p in list_portfolios(workspace)] == ["Winter"]
    assert "Created this session across classes: 1" in output.getvalue()
