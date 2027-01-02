import sys
from dataclasses import replace
from hashlib import sha256
from io import StringIO

import pytest

from tests.test_dossier_dashboard import _dashboard, screen, session
from tests.test_dossier_export import YES, run
from tests.test_dossier_records import allow, draft, fields, make_lab, prepare, save
from tests.test_dossier_responses import batch as batch
from tests.test_dossier_responses import teacher
from tests.test_dossier_review import resolve
from tests.test_local_custody import PDF, scope
from vitrine.dossier_dashboard import run_dashboard
from vitrine.dossier_intake import Assessment, Submission
from vitrine.dossier_responses import _ref
from vitrine.dossier_review import ReviewTools
from vitrine.storage.dossier_records import Change, project
from vitrine.storage.store import load_current_records

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Synthetic desktop lab")


def assignment(lab, title, key, entries):
    s = teacher(lab, entries)
    return replace(
        s, intake=replace(s.intake, assessments=(Assessment(title, entries, key),))
    )


def another(source, n):
    data = PDF + b"\n" * n
    path = source.path.with_name(f"paper{n}.pdf")
    path.write_bytes(data)
    return replace(source, path=path, sha256=sha256(data).hexdigest())


def test_add_after_review_and_export(tmp_path):
    lab = make_lab(tmp_path)
    prior = prepare(lab)
    assert "Verified 1 of 1" in run(lab, *YES)
    base = lab.root / "vitrine-v2-packets"
    (folder,) = base.iterdir()
    before = {f: f.read_bytes() for f in folder.iterdir()}
    state = draft(lab).state
    (row,) = _dashboard(session(lab))[1]
    entry = another(
        Submission(
            _ref(row), lab.root.parent / "fictional-inputs" / "x.pdf", "", "Final"
        ),
        7,
    )
    s = assignment(lab, "Reflection", "reflection1", (entry,))
    result = screen(s, "I", "1", "yes", "")
    assert (
        "Review again after adding work" in result
        and "Added student work to 1" in result
    ), result
    assert not lab.review_current(scope, prior, allow)
    current = draft(lab).state
    for key, record in state.heads.items():
        assert current.heads[key] == record
    assert current.heads["assessment_context", "c1"]["score"]["value"] == "3"
    assert "Review changes" in screen(session(lab), "")
    seen = []
    answers = iter(
        [
            "C",
            "G",
            "i",
            "",
            "p",
            "Prompt unavailable",
            "No rubric",
            "No scoring sheet",
            "yes",
            "",
        ]
    )
    out = StringIO()

    def inspect(title, media, data):
        seen.append(data)
        return True

    run_dashboard(
        session(lab),
        read=lambda _: next(answers),
        output=out,
        review=ReviewTools(resolve, inspect),
    )
    assert "Prepared. Nothing shared." in out.getvalue(), out.getvalue()
    assert set(seen) == {PDF, entry.path.read_bytes()}
    assert "Verified 1 of 1" in run(lab, *YES)
    (updated,) = (path for path in base.iterdir() if path != folder)
    assert {p.read_bytes() for p in updated.glob("item-*.pdf")} == set(seen)
    assert {f: f.read_bytes() for f in folder.iterdir()} == before


def test_two_assignments_and_new_attempts(batch):
    lab, entries, alt = batch
    s = assignment(lab, "Essay", "essay1", entries)
    assert "Added student work to 3" in screen(s, "ALL", "I", "1", "yes", "")
    second = tuple(another(e, n) for n, e in enumerate(entries, 10))
    later = assignment(lab, "Reflection", "reflection1", second)
    result = screen(later, "ALL", "I", "1", "y", "")
    assert result.count("Earlier submissions kept") == 3, result
    for row, e, f in zip(_dashboard(session(lab))[1], entries, second, strict=True):
        assert {
            w.value("task"): w.draft.state.included(w.draft.scope)[w.item][
                "evidence_sha256"
            ]
            for w in row.responses
        } == {"Essay": e.sha256, "Reflection": f.sha256}
    before = lab.reopen()
    assert "Already added" in screen(later, "ALL", "I", "1", "")
    assert "No replacement" in screen(
        assignment(lab, "Renamed", "essay1", (alt,)), "ALL", "I", "1", ""
    )
    assert "matching assignment titles" in screen(
        assignment(lab, "ESSAY", "essay2", (alt,)), "ALL", "I", "1", ""
    )
    assert lab.reopen() == before


def test_legacy_edit_and_removal(batch):
    lab, entries, alt = batch
    screen(teacher(lab, entries), "ALL", "I", "1", "yes", "")
    w = _dashboard(session(lab))[1][0].responses[0]
    save(lab, w.draft.assess(w.context["id"], w.item, fields(task="Revised title")))
    before = lab.reopen()
    for title in ("Essay", "REVISED   title"):
        assert "matching assignment titles" in screen(
            assignment(lab, title, "new", (alt,)), "ALL", "I", "1", ""
        )
    assert "Check assignment details" in screen(
        assignment(lab, "Reflection", None, (alt,)), "ALL", "I", "1", ""
    )
    assert lab.reopen() == before
    later = assignment(lab, "Reflection", "reflection1", (alt,))
    assert "Added student work to 1" in screen(later, "ALL", "I", "1", "y", "")
    work = next(
        w
        for w in _dashboard(session(lab))[1][0].responses
        if w.value("task") == "Reflection"
    )
    save(lab, work.draft.remove(work.item))
    before = lab.reopen()
    assert "Previously removed" in screen(later, "ALL", "I", "1", "")
    assert lab.reopen() == before


def test_tamper_and_duplicate_manifest(batch):
    lab, entries, _ = batch
    s = assignment(lab, "Essay", "essay1", entries)
    (first,) = s.intake.assessments
    duplicate = replace(
        s,
        intake=replace(
            s.intake, assessments=(first, replace(first, title="Different"))
        ),
    )
    assert "appears twice" in screen(duplicate, "ALL", "I", "")
    screen(s, "ALL", "I", "1", "yes", "")
    *history, event = lab.reconstruct()
    for indexes in ((0,), (0, 2, 4)):
        rows = event.members()
        for i in indexes:
            rows[i]["assessment_id"] = "forged"
        with pytest.raises(ValueError):
            project(load_current_records(lab.root), history).apply(Change.group(rows))


def test_mixed_attempts_and_retry(batch):
    lab, entries, alt = batch
    initial = assignment(lab, "Essay", "essay1", entries[:1])
    screen(initial, "ALL", "I", "1", "yes", "")
    mixed = assignment(lab, "Essay", "essay1", (alt, *entries[1:]))
    start = lab.reopen()
    result = screen(mixed, "ALL", "I", "1", "yes", "")
    assert "No replacement" in result and "Added student work to 2" in result
    assert lab.reopen()[0] == start[0] + 3
    first = _dashboard(session(lab))[1][0].responses[0]
    assert (
        first.draft.state.included(first.draft.scope)[first.item]["evidence_sha256"]
        == entries[0].sha256
    )
    later = assignment(lab, "Reflection", "reflection1", (alt,))
    denied = replace(later, policy=lambda action, _: action != "supply_context")
    assert "Save interrupted" in screen(denied, "ALL", "I", "1", "yes", "")
    assert all(len(r.responses) == 1 for r in _dashboard(session(lab))[1])
    retained = lab.reopen()
    assert "Added student work to 1" in screen(later, "ALL", "I", "1", "yes", "")
    assert lab.reopen()[0] == retained[0] + 1


def test_duplicate_content_and_cancel(batch):
    lab, entries, alt = batch
    screen(assignment(lab, "Essay", "essay1", entries), "ALL", "I", "1", "yes", "")
    start = lab.reopen()
    assert "No new work" in screen(
        assignment(lab, "Reflection", "reflection1", entries), "ALL", "I", "1", ""
    )
    assert "Cancelled" in screen(
        assignment(lab, "Reflection", "reflection1", (alt,)), "ALL", "I", "1", "n", ""
    )
    assert lab.reopen() == start
