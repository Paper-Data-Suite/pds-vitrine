from dataclasses import replace
from io import StringIO

import pytest

from tests.test_class_workflow import COURSES, YEAR, classroom
from vitrine.portfolio_services import list_portfolios
from vitrine.portfolio_setup import list_portfolio_setup_profiles
from vitrine.teacher_session import Decision, Login, TeacherSession

LOGIN = Login("teacher", "local-session", "policy1", 200)


def permit(req):
    return Decision(req, req.nonce, True, 50, 150)


def run(root, session, course, read=None):
    profile = list_portfolio_setup_profiles(root, purpose_kind="improvement")[0]
    out = StringIO()
    answers = iter(["all", "CREATE PORTFOLIOS"])
    session.create(
        course,
        YEAR,
        (profile, "Winter"),
        input_fn=read or (lambda _: next(answers)),
        output=out,
        clear_fn=lambda: None,
    )
    return out.getvalue()


def test_one_login_two_classes(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)
    seen = []

    def decide(req):
        if req.action == "create_portfolio":
            seen.append(req)
        return permit(req)

    session = TeacherSession(root, lambda: LOGIN, decide, clock=lambda: 100)
    for course in COURSES:
        assert "2 saved" in run(root, session, course)
    assert len(list_portfolios(root)) == 4
    assert len({(r.course, r.students) for r in seen}) == 4
    assert len({r.revision for r in seen}) == 4
    assert all(r.plan.ready and r.audience and r.purpose == "improvement" for r in seen)


@pytest.mark.parametrize(
    "reason", ["expiry", "switch", "policy", "wrong_class", "replay", "outage", "deny"]
)
def test_stop_after_first(tmp_path, monkeypatch, reason):
    root = classroom(tmp_path, monkeypatch)
    calls = []
    now = 100
    login = LOGIN

    def decide(req):
        nonlocal now, login
        if req.action == "create_portfolio":
            calls.append(req)
            if len(calls) == 2:
                if reason == "expiry":
                    now = 150
                if reason == "switch":
                    login = replace(LOGIN, principal="other")
                if reason == "policy":
                    login = replace(LOGIN, policy_revision="changed")
                if reason == "wrong_class":
                    return permit(replace(req, course=COURSES[1]))
                if reason == "replay":
                    return replace(permit(req), decision_id=calls[0].nonce)
                if reason == "outage":
                    raise RuntimeError("private details")
                if reason == "deny":
                    return replace(permit(req), allowed=False)
        return permit(req)

    session = TeacherSession(root, lambda: login, decide, clock=lambda: now)
    log = run(root, session, COURSES[0])
    assert "1 saved · 1 still to check" in log and "private details" not in log
    assert len(list_portfolios(root)) == 1


def test_visibility(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)

    def decide(req):
        return replace(
            permit(req), allowed=req.course == COURSES[0] and req.action == "list_class"
        )

    session = TeacherSession(root, lambda: LOGIN, decide, clock=lambda: 100)
    assert session.classes() == ((COURSES[0], YEAR),)
    for course in COURSES:
        log = run(root, session, course, lambda _: pytest.fail("unexpected prompt"))
        assert "Access" in log and course not in log and "00107" not in log
    assert not list_portfolios(root)


def test_logout_during_confirmation(tmp_path, monkeypatch):
    root = classroom(tmp_path, monkeypatch)
    login = LOGIN

    def read(prompt):
        nonlocal login
        if "Numbers" in prompt:
            return "all"
        login = None
        return "CREATE PORTFOLIOS"

    session = TeacherSession(root, lambda: login, permit, clock=lambda: 100)
    log = run(root, session, COURSES[0], read)
    assert "0 saved" in log and "Access changed" in log
    assert not list_portfolios(root)
