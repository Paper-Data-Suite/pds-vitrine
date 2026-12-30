"""Count actual Home-to-Home interactions with real Core roster discovery."""

from dataclasses import replace
from io import StringIO

from scripts.curation_fixture_support import StaticCurationAuthorityGate
from tests.test_portfolio_setup_menu import (
    _install_profile,
    make_subject_workspace,
    teacher_context,
)
from vitrine.menu import run_menu
from vitrine.models import ClassQualifiedStudentRef, CurationAnnotation
from vitrine.portfolio_services import list_portfolios
from vitrine.storage import load_current_records
from vitrine.subject_services import (
    create_portfolio_subject,
    list_roster_students,
    observe_state_revision,
)
from vitrine.workflow_context import default_workflow_dependencies

YEAR = "2026-2027"
COURSES = ("csp_p1", "english10_p2")


def classroom(tmp_path, monkeypatch):
    root = make_subject_workspace(tmp_path)
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(root))
    for course in COURSES:
        for student in list_roster_students(root, class_id=course, school_year=YEAR):
            create_portfolio_subject(
                root,
                ClassQualifiedStudentRef(
                    class_id=course, school_year=YEAR, student_id=student.student_id
                ),
                context=teacher_context(),
                expected_state_revision=observe_state_revision(root),
            )
    _install_profile(root)
    return root


def session(actions, deps=None):
    prompts = []
    out = StringIO()
    values = iter(["1", "4", "1", "s", "1", "1", "Winter", *actions, "b", "b", "q"])

    def read(prompt):
        prompts.append(prompt)
        value = next(values, None)
        assert value is not None, out.getvalue()[-700:] + prompt
        return value

    assert (
        run_menu(
            input_fn=read,
            output=out,
            clear_fn=lambda: None,
            dependencies=deps,
            interactive=False,
        )
        == 0
    )
    assert not list(values), out.getvalue()[-700:]
    assert prompts.count("Teacher identifier: ") <= 1
    return len(prompts), out.getvalue()


def test_two_class_batch(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)
    count, log = session(
        [
            "a",
            "teacher",
            "all",
            "CREATE PORTFOLIOS",
            "",
            "c",
            "2",
            "a",
            "all",
            "CREATE PORTFOLIOS",
            "",
        ]
    )
    assert log.count("2 saved") == 2, log[-800:]
    assert len({p.portfolio_subject_id for p in list_portfolios(root)}) == 4
    assert count == 21
    before = observe_state_revision(root)
    _, log = session(["a", "teacher", "", "c", "2", "a", ""])
    assert log.count("already has a portfolio") == 4
    assert observe_state_revision(root) == before
    deps = replace(
        default_workflow_dependencies(),
        curation_authority_gate=StaticCurationAuthorityGate(),
    )
    _, log = session(
        [
            "g",
            "teacher",
            "1",
            "Check your introduction.",
            "all",
            "ADD GUIDANCE",
            "",
            "c",
            "2",
            "g",
            "1",
            "/reuse",
            "all",
            "ADD GUIDANCE",
            "",
        ],
        deps,
    )
    notes = [a for a in load_current_records(root) if isinstance(a, CurationAnnotation)]
    assert len({a.portfolio_id for a in notes}) == 4, log[-800:]
    assert all(a.content == "Check your introduction." for a in notes)


def test_two_class_individual(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)
    count, log = session(
        [
            "1",
            "teacher",
            "c",
            "CREATE PORTFOLIO",
            "2",
            "c",
            "CREATE PORTFOLIO",
            "c",
            "2",
            "1",
            "c",
            "CREATE PORTFOLIO",
            "2",
            "c",
            "CREATE PORTFOLIO",
        ]
    )
    assert len({p.portfolio_subject_id for p in list_portfolios(root)}) == 4, log[-700:]
    assert count == 25


def test_unconfigured_and_cancel_change(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)
    before = observe_state_revision(root)
    _, log = session(["f", "Jay", "c", "b", "d", "p", "", "g", "", "e", ""])
    assert "Filtered list" in log.rsplit("Class readiness", 1)[-1]
    assert log.count("Nothing was saved.") == 3
    assert "Teacher Identity" not in log and "E. Build ready" not in log
    assert "P. Prepare paper" not in log and "G. Add shared" not in log
    assert observe_state_revision(root) == before


def test_no_build_writes_when_permissions_unconfigured(tmp_path, monkeypatch):
    import pytest

    from tests import test_current_portfolio_cli as cli_fixture
    from tests import test_current_portfolio_menu as menu_fixture
    from vitrine import current_portfolio_cli as cli
    from vitrine import current_portfolio_menu as menu

    def forbidden(*args, **kwargs):
        pytest.fail("executed an unconfigured build")

    for module in (cli, menu):
        monkeypatch.setattr(
            module, "execute_prepared_current_portfolio_build", forbidden
        )
    monkeypatch.setattr(cli, "_prepare", lambda *a, **kw: cli_fixture._preparation())
    monkeypatch.setattr(
        cli, "print_current_portfolio_preparation", lambda *a, **kw: None
    )
    deps = default_workflow_dependencies()
    with pytest.raises(cli.CurrentPortfolioCliError, match="permissions"):
        cli.run_current_portfolio_build_export_command(
            cli_fixture._namespace(tmp_path, command="execute"),
            dependencies=deps,
            output=StringIO(),
        )
    monkeypatch.setattr(
        menu, "prepare_working_composition", lambda *a, **kw: menu_fixture._working()
    )
    monkeypatch.setattr(menu, "_prepare", lambda *a, **kw: menu_fixture._preparation())
    out = StringIO()
    menu.run_current_portfolio_build_export_menu(
        root=tmp_path,
        portfolio_id="portfolio_1",
        input_fn=menu_fixture._input([""]),
        output=out,
        clear_fn=lambda: None,
        dependencies=deps,
    )
    assert (
        "permissions" in out.getvalue() and "Final confirmation" not in out.getvalue()
    )


def test_same_name_and_title_keep_class_and_teacher(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)
    from vitrine import portfolio_menu

    seen = []
    original = portfolio_menu._portfolio_context

    def observe(**kwargs):
        seen.append((kwargs["portfolio_id"], kwargs["actor"].actor_id))
        return original(**kwargs)

    monkeypatch.setattr(portfolio_menu, "_portfolio_context", observe)
    _, log = session(
        [
            "a",
            "teacher",
            "1",
            "CREATE PORTFOLIOS",
            "",
            "d",
            "1",
            "b",
            "c",
            "2",
            "a",
            "1",
            "CREATE PORTFOLIOS",
            "",
            "1",
            "b",
        ]
    )
    assert len(seen) == 2 and seen[0][0] != seen[1][0]
    assert [v for _, v in seen] == ["teacher", "teacher"]
    assert len(list_portfolios(root)) == 2
    for course in COURSES:
        assert f"Jane Doe (ID 00107) · {course} · {YEAR}" in log
