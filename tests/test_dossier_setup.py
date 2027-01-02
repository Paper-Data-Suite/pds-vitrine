import sys
from io import StringIO

import pytest

from tests.subject_helpers import StudentRecord, _write_class
from tests.test_dossier_dashboard import _dashboard, screen, session
from tests.test_dossier_preparation import add_original
from tests.test_dossier_records import draft, make_lab, save
from vitrine.dossier_dashboard import run_dashboard
from vitrine.dossier_setup import status
from vitrine.storage.dossier_records import Change, Projection, encode
from vitrine.storage.store import load_current_records

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Desktop lab")


def test_multi_class_replay_and_work(tmp_path):
    lab = make_lab(tmp_path)
    original = load_current_records(lab.root)
    start = lab.reopen()
    result = screen(session(lab), "M", "1,2", "yes", "")
    assert "Keep · Jane Doe (00107)" in result
    assert "Created 3 portfolios" in result
    after = lab.reopen()
    assert after[0] == start[0] + 1 and load_current_records(lab.root) == original
    rows = _dashboard(session(lab))[1]
    assert len(rows) == 3 and len({r.key for r in rows}) == 3
    assert all("W" in r.queues for r in rows)
    assert "No new portfolios" in screen(session(lab), "M", "2,1", "")
    assert lab.reopen() == after
    target = rows[0].destination.draft.scope
    add_original(lab, target, "fresh", "student_response", 65)
    assert [len(r.responses) for r in _dashboard(session(lab))[1]] == [1, 0, 0]


@pytest.mark.parametrize(
    "selection,answers", [("1,1", []), ("5", []), ("1", [""]), ("ALL", ["no"])]
)
def test_cancel(tmp_path, selection, answers):
    lab = make_lab(tmp_path)
    before = lab.reopen()
    screen(session(lab), "M", selection, *answers, "")
    assert lab.reopen() == before


def test_scope_and_existing_dashboard(tmp_path):
    lab = make_lab(tmp_path)
    save(lab, draft(lab).activate())

    def policy(action, raw):
        return b"csp_p1" not in raw

    result = screen(session(lab, policy), "M", "1", "yes", "")
    assert "csp_p1" not in result and "Created 1 portfolio" in result
    assert "2 portfolios ·" in result
    assert len(_dashboard(session(lab))[1]) == 2


def test_revocation(tmp_path):
    lab = make_lab(tmp_path)
    before = lab.reopen()
    checks = []

    def policy(action, raw):
        if action == "create_portfolio":
            checks.append(raw)
            return len(checks) < 4
        return True

    result = screen(session(lab, policy), "M", "1", "y")
    assert "Check access" in result and len(checks) == 4
    assert lab.reopen() == before


def test_roster_change(tmp_path):
    lab = make_lab(tmp_path)
    before = lab.reopen()
    path = lab.root / "classes/csp_p1/roster.csv"
    inputs = iter(["M", "1", "y", ""])
    out = StringIO()

    def read(prompt):
        if prompt.startswith("Create "):
            path.write_bytes(path.read_bytes().replace(b"Jane", b"New"))
        return next(inputs)

    run_dashboard(session(lab), read=read, output=out)
    assert "Preview again" in out.getvalue()
    assert lab.reopen() == before


def test_conflict_and_forgery(tmp_path):
    lab = make_lab(tmp_path)
    records = load_current_records(lab.root)
    link = next(r for r in records if hasattr(r, "student_reference"))
    assert (
        status(Projection(records + (link,)), link.student_reference)
        == "Check student links"
    )
    screen(session(lab), "M", "3", "y", "")
    event = lab.reconstruct()[-1]
    with pytest.raises(ValueError):
        draft(lab).state.apply(event)
    for field in ("portfolio_id", "profile_binding_id"):
        row = event.row()
        row["scope"][field] = "other"
        with pytest.raises(ValueError):
            Projection(records).apply(Change(encode(row)))


def test_three_full_classes(tmp_path):
    lab = make_lab(tmp_path)
    for i in range(3):
        c = f"alpha{i}"
        _write_class(
            lab.root,
            class_id=c,
            school_year="2026-2027",
            students=tuple(
                StudentRecord(
                    class_id=c,
                    student_id=f"{j:05}",
                    first_name=f"Student{j}",
                    last_name="Fiction",
                    period=str(i),
                    extra_fields={"preferred_name": ""},
                )
                for j in range(30)
            ),
        )
    start = lab.reopen()

    result = screen(session(lab), "M", "1,2,3", "yes", "")

    assert "Created 90 portfolios" in result and lab.reopen()[0] == start[0] + 1
    assert len(_dashboard(session(lab))[1]) == 90
    assert "No new portfolios" in screen(session(lab), "M", "1,2,3", "")
    assert lab.reopen()[0] == start[0] + 1
