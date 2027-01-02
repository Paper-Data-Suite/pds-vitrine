import sys
from dataclasses import replace
from hashlib import sha256
from io import StringIO

import pytest

from tests.test_dossier_dashboard import _dashboard, screen, session
from tests.test_dossier_records import make_lab
from tests.test_local_custody import PDF
from vitrine.dossier_dashboard import run_dashboard
from vitrine.dossier_intake import Assessment, Intake, Submission
from vitrine.dossier_responses import _ref
from vitrine.storage.dossier_records import Change

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Synthetic desktop lab")


@pytest.fixture
def batch(tmp_path):
    lab = make_lab(tmp_path)
    screen(session(lab), "M", "1,3", "y", "")
    rows = _dashboard(session(lab))[1]
    folder = lab.root.parent / "fictional-inputs"
    folder.mkdir(exist_ok=True)

    def make(row, n):
        path = folder / f"sample{n}.pdf"
        data = PDF + b"\n" * n
        path.write_bytes(data)
        return Submission(_ref(row), path, sha256(data).hexdigest(), f"Attempt {n}")

    return lab, tuple(make(row, n) for n, row in enumerate(rows, 1)), make(rows[0], 4)


def teacher(lab, entries):
    intake = Intake(
        (),
        lambda data, media: data.startswith(PDF) and media == "application/pdf",
        (Assessment("Essay", entries),),
    )
    return replace(session(lab), intake=intake)


def test_across_classes(batch):
    lab, entries, _ = batch
    s = teacher(lab, entries)
    before = lab.reopen()
    result = screen(s, "ALL", "I", "1", "y", "")
    assert "Added student work to 3" in result, result
    assert lab.reopen()[0] == before[0] + 4
    for row, source in zip(_dashboard(session(lab))[1], entries, strict=True):
        (work,) = row.responses
        assert work.value("task") == "Essay"
        assert (
            work.draft.state.included(work.draft.scope)[work.item]["evidence_sha256"]
            == source.sha256
        )
    saved = lab.reopen()
    assert "No new work" in screen(s, "ALL", "I", "1", "")
    assert saved == lab.reopen()


def test_attempt_selection_and_missing(batch):
    lab, entries, alt = batch
    result = screen(teacher(lab, (entries[0], alt)), "ALL", "I", "1", "2", "y", "")
    assert "Add · Attempt 4" in result and result.count("No submission") == 2
    first, *rest = _dashboard(session(lab))[1]
    (work,) = first.responses
    assert (
        work.draft.state.resolve(
            work.draft.state.included(work.draft.scope)[work.item]
        )["sha256"]
        == alt.sha256
    )
    assert all(not r.responses for r in rest)


@pytest.mark.parametrize("choice", ["", "8"])
def test_unresolved_attempt(batch, choice):
    lab, entries, alt = batch
    before = lab.reopen()
    result = screen(teacher(lab, (entries[0], alt)), "ALL", "I", "1", choice, "")
    assert "No new work" in result and lab.reopen() == before


def test_conflicting_and_damaged(batch):
    lab, entries, _ = batch
    a, b, c = entries
    b = replace(b, path=a.path, sha256=a.sha256)
    c.path.write_bytes(b"untrusted")
    before = lab.reopen()
    result = screen(teacher(lab, (a, b, c)), "ALL", "I", "1", "")
    assert result.count("Same document") == 2 and "Check the document" in result
    assert lab.reopen() == before


def test_cancel_and_class_filter(batch):
    lab, entries, _ = batch
    s = teacher(lab, entries)
    before = lab.reopen()
    result = screen(s, "2", "I", "1", "n", "")
    assert "Attempt 1" not in result and "Attempt 3" in result
    assert lab.reopen() == before
    screen(s, "2", "I", "1", "yes", "")
    assert [len(row.responses) for row in _dashboard(s)[1]] == [0, 0, 1]


def test_changed_document_stops_before_registration(batch):
    lab, entries, _ = batch
    pending = iter(["ALL", "I", "1", "y", ""])

    def read(prompt):
        if prompt.startswith("Add "):
            entries[-1].path.write_bytes(PDF)
        return next(pending)

    out = StringIO()
    before = lab.reopen()
    run_dashboard(teacher(lab, entries), read=read, output=out)
    assert "Save interrupted" in out.getvalue() and lab.reopen() == before


def test_denied_and_resumed(batch):
    lab, entries, _ = batch
    s = teacher(lab, entries)
    before = lab.reopen()
    denied = replace(s, policy=lambda action, _: action != "supply_context")
    assert "Save interrupted" in screen(denied, "ALL", "I", "1", "yes", "")
    assert lab.reopen()[0] == before[0] + 3
    assert not any(r.responses for r in _dashboard(s)[1])
    assert "Added student work to 3" in screen(s, "ALL", "I", "1", "yes", "")
    assert lab.reopen()[0] == before[0] + 4


def test_manifest_access(batch):
    lab, entries, _ = batch
    s = replace(
        teacher(lab, entries), policy=lambda action, _: action != "inspect_submissions"
    )
    before = lab.reopen()
    result = screen(s, "ALL", "I", "1", "")
    assert "Attempt" not in result and "Check permissions" in result
    assert lab.reopen() == before


def test_replay_rejects_mixed_context(batch):
    from vitrine.storage.dossier_records import project
    from vitrine.storage.store import load_current_records

    lab, entries, _ = batch
    screen(teacher(lab, entries), "ALL", "I", "1", "y", "")
    *history, event = lab.reconstruct()
    for key, value in [("task", "Other"), ("score", "100")]:
        rows = event.members()
        rows[1][key] = dict(rows[1]["task"], value=value)
        with pytest.raises(ValueError):
            project(load_current_records(lab.root), history).apply(Change.group(rows))
    rows = event.members()
    rows[1], rows[3] = rows[3], rows[1]
    with pytest.raises(ValueError):
        project(load_current_records(lab.root), history).apply(Change.group(rows))


@pytest.mark.parametrize("copied", [True, False])
def test_never_distribute_manifest_work(batch, copied):
    lab, entries, _ = batch
    s = teacher(lab, entries)
    path = entries[0].path
    if copied:
        path = path.with_name("prompt.pdf")
        path.write_bytes(entries[0].path.read_bytes())
    s = replace(s, intake=replace(s.intake, files=(path,)))
    before = lab.reopen()
    result = screen(s, "ALL", "W", "B", "ALL", *(["1"] if copied else []), "")
    assert ("Nothing shared." if copied else "Student work appears") in result
    assert lab.reopen() == before


def test_ambiguous_titles_and_labels(batch):
    lab, entries, alt = batch
    s = teacher(lab, (entries[0], replace(alt, label=entries[0].label)))
    before = lab.reopen()
    assert "Skipped" in screen(s, "ALL", "I", "1", "")
    duplicate = replace(
        s, intake=replace(s.intake, assessments=s.intake.assessments * 2)
    )
    assert "distinct title" in screen(duplicate, "ALL", "I", "")
    assert lab.reopen() == before


def test_three_classes_with_repeated_student_numbers(tmp_path):
    from scripts.measure_dossier_queue import response
    from tests.subject_helpers import StudentRecord, _write_class

    lab = make_lab(tmp_path)
    for i in range(3):
        course = f"alpha{i}"
        _write_class(
            lab.root,
            class_id=course,
            school_year="2026-2027",
            students=tuple(
                StudentRecord(
                    class_id=course,
                    student_id=f"{j:05}",
                    first_name=f"Student{j}",
                    last_name="Fiction",
                    period=str(i),
                    extra_fields={"preferred_name": ""},
                )
                for j in range(10)
            ),
        )
    screen(session(lab), "M", "1,2,3", "yes", "")
    entries = []
    folder = lab.root.parent / "fictional-inputs"
    folder.mkdir(exist_ok=True)
    for n, row in enumerate(_dashboard(session(lab))[1], 1):
        path = folder / f"sample{n}.pdf"
        data = response(n)
        path.write_bytes(data)
        entries.append(
            Submission(_ref(row), path, sha256(data).hexdigest(), f"Attempt {n}")
        )
    s = teacher(lab, tuple(entries))
    originals = {response(n) for n in range(1, 31)}
    s = replace(
        s,
        intake=replace(
            s.intake,
            inspect=lambda data, media: (
                media == "application/pdf" and data in originals
            ),
        ),
    )
    start = lab.reopen()
    result = screen(s, "ALL", "I", "1", "yes", "")
    assert "Added student work to 30" in result and lab.reopen()[0] == start[0] + 31
    rows = _dashboard(session(lab))[1]
    for row, source in zip(rows, entries, strict=True):
        (work,) = row.responses
        assert (
            work.value("task") == "Essay"
            and work.draft.state.included(work.draft.scope)[work.item][
                "evidence_sha256"
            ]
            == source.sha256
        )
    assert "No new work" in screen(s, "ALL", "I", "1", "")
    assert lab.reopen()[0] == start[0] + 31
