from dataclasses import replace
from io import StringIO

from scripts.curation_fixture_support import build_curation_fixture_workspace
from tests.test_class_workflow import COURSES, YEAR, classroom
from tests.test_teacher_session import LOGIN, permit, run
from vitrine.curation_state import project_curation_state
from vitrine.portfolio_setup import list_portfolio_setup_profiles
from vitrine.storage import load_current_records
from vitrine.teacher_session import TeacherSession


def edit(session, root, action, *answers, course=COURSES[0], index=0):
    profile = list_portfolio_setup_profiles(root, purpose_kind="improvement")[index]
    out = StringIO()
    it = iter(answers)
    session.edit_class(
        course,
        YEAR,
        profile,
        action,
        input_fn=lambda _: next(it),
        output=out,
        clear_fn=lambda: None,
    )
    assert not list(it), out.getvalue()
    return out.getvalue()


def test_bulk(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)
    writes = []

    def decide(req):
        if req.action == "edit_guidance":
            writes.append(req)
            if len(writes) == 2:
                return replace(permit(req), allowed=False)
        return permit(req)

    session = TeacherSession(root, lambda: LOGIN, decide, clock=lambda: 100)
    run(root, session, COURSES[0])
    assert "2 saved" in edit(
        session, root, "add_guidance", "1", "Explain.", "all", "ADD GUIDANCE"
    )
    assert "1 saved" in edit(
        session,
        root,
        "edit_guidance",
        "1",
        "Explain.",
        "Reflect.",
        "all",
        "UPDATE GUIDANCE",
    )
    assert len({w.edit.portfolio for w in writes}) == 2
    assert all(
        w.edit.annotation and w.edit.prior_revision == 1 and w.edit.content_sha256
        for w in writes
    )
    assert "1 saved" in edit(
        session,
        root,
        "edit_guidance",
        "1",
        "Explain.",
        "Reflect.",
        "all",
        "UPDATE GUIDANCE",
    )
    assert len(project_curation_state(load_current_records(root)).annotations) == 4


def test_evidence(tmp_path):
    f = build_curation_fixture_workspace(tmp_path)
    root = f.workspace
    seen = []

    def decide(req):
        seen.append(req)
        return permit(req)

    session = TeacherSession(root, lambda: LOGIN, decide, clock=lambda: 100)

    def choose(*answers):
        return edit(
            session, root, "select_evidence", *answers, course="english10_p2", index=1
        )

    assert "No matching" in choose("1")
    assert "1 saved" in choose("3", "all", "SELECT EVIDENCE")
    assert "No matching" in choose("3")
    active = project_curation_state(load_current_records(root)).active_selections()
    assert len(active) == 1
    assert [q.edit.candidate for q in seen if q.action == "select_evidence"] == [
        active[0].candidate_id
    ]


def test_reuse_and_private_preview(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)

    def decide(req):
        if (
            req.action == "preview_add_guidance"
            and req.course == COURSES[1]
            and req.students == ("00107",)
        ):
            return replace(permit(req), allowed=False)
        return permit(req)

    session = TeacherSession(root, lambda: LOGIN, decide, clock=lambda: 100)
    for course in COURSES:
        run(root, session, course)
    edit(session, root, "add_guidance", "1", "Compare drafts.", "all", "ADD GUIDANCE")
    log = edit(
        session,
        root,
        "add_guidance",
        "1",
        "/reuse",
        "all",
        "ADD GUIDANCE",
        course=COURSES[1],
    )
    assert "00107" not in log and "Compare drafts." in log and "1 saved" in log
    assert len(project_curation_state(load_current_records(root)).annotations) == 3
