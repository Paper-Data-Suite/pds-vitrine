from dataclasses import replace
from io import StringIO

from scripts.curation_fixture_support import build_curation_fixture_workspace
from tests.test_class_workflow import classroom
from tests.test_teacher_session import LOGIN, permit
from vitrine.curation_state import project_curation_state
from vitrine.menu import run_menu
from vitrine.portfolio_services import list_portfolios
from vitrine.storage import load_current_records
from vitrine.teacher_session import TeacherSession


def visit(root, *answers, decide=permit, dependencies=None, packet_directory=None):
    session = TeacherSession(
        root,
        lambda: LOGIN,
        decide,
        clock=lambda: 100,
        packet_directory=packet_directory,
    )
    stream = StringIO()
    it = iter(answers)
    prompts = []

    def read(prompt):
        prompts.append(prompt)
        value = next(it, None)
        assert value is not None, stream.getvalue()[-800:] + prompt
        return value

    assert (
        run_menu(
            teacher_session=session,
            dependencies=dependencies,
            interactive=False,
            input_fn=read,
            output=stream,
            clear_fn=lambda: None,
        )
        == 0
    ), stream.getvalue()[-800:]
    assert not list(it), stream.getvalue()[-800:]
    assert "Teacher identifier" not in str(prompts)
    assert "Workspace Settings" not in stream.getvalue()
    return stream.getvalue(), prompts


def test_two_classes(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)
    log, prompts = visit(
        root,
        "1",
        "1",
        "1",
        "Winter",
        "all",
        "CREATE PORTFOLIOS",
        "",
        "2",
        "1",
        "Explain.",
        "all",
        "ADD GUIDANCE",
        "",
        "c",
        "2",
        "1",
        "all",
        "CREATE PORTFOLIOS",
        "",
        "2",
        "1",
        "/reuse",
        "all",
        "ADD GUIDANCE",
        "",
        "3",
        "1",
        "Explain.",
        "Reflect.",
        "all",
        "UPDATE GUIDANCE",
        "m",
        "q",
    )
    assert log.count("2 saved") == 5, log[-900:]
    assert sum("Choose a setup" in p for p in prompts) == 1
    assert sum("Portfolio title" in p for p in prompts) == 1
    assert len(list_portfolios(root)) == 4
    assert len(project_curation_state(load_current_records(root)).annotations) == 6


def test_choose_exception(tmp_path):
    f = build_curation_fixture_workspace(tmp_path)
    root = f.workspace
    log, _ = visit(
        root,
        "1",
        "2",
        "5",
        "1",
        "all",
        "",
        "5",
        "1",
        "1,2",
        "",
        "5",
        "1",
        "2",
        "SELECT EVIDENCE",
        "",
        "q",
    )
    assert log.count("Nothing saved") == 2
    assert "1 saved" in log, log[-700:]
    selected = project_curation_state(load_current_records(root)).active_selections()
    assert len(selected) == 1
    assert next(
        c.display_snapshot
        for c in f.candidate_records_by_source.values()
        if c.candidate_id == selected[0].candidate_id
    ) in "\n".join(log.split("Type SELECT EVIDENCE")[0].splitlines()[-3:])


def test_denied_setup(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)

    def deny(req):
        return replace(permit(req), allowed=req.action == "list_class")

    log, _ = visit(root, "1", "", "q", decide=deny)
    assert "No portfolio setup available" in log and "Prepare missing" not in log
    assert not list_portfolios(root)


def test_incomplete_choices_are_hidden(tmp_path):
    fixture = build_curation_fixture_workspace(tmp_path)
    root = fixture.workspace
    hidden = next(
        c.candidate_id
        for c in fixture.candidate_records_by_source.values()
        if "baseline" in c.eligible_section_ids
    )

    def decide(req):
        if req.action == "preview_select_evidence" and req.edit.candidate == hidden:
            return replace(permit(req), allowed=False)
        return permit(req)

    log, _ = visit(root, "1", "2", "5", "1", "", "q", decide=decide)
    assert "No matching changes" in log
    assert "Literary Analysis" not in log and "Revision Paragraph" not in log
    assert not project_curation_state(load_current_records(root)).active_selections()
