import sys
from dataclasses import replace
from datetime import timedelta
from io import StringIO

import pytest

from tests.test_dossier_preparation import add_original, shared
from tests.test_dossier_preparation import pair as pair
from tests.test_dossier_records import allow, draft, make_lab, prepare, save
from tests.test_local_custody import CTX, scope
from vitrine.dossier_dashboard import _dashboard, run_dashboard
from vitrine.dossier_preparation import Preparation

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Desktop lab")


def session(lab, policy=allow):
    return Preparation(
        lab, CTX.actor, CTX.recorded_at + timedelta(days=1), "auth", 1, policy
    )


def screen(s, *answers, pause=None):
    output = StringIO()
    pending = iter(answers)

    def read(prompt):
        if pause and "Save these" in prompt:
            pause()
        return next(pending)

    run_dashboard(s, read=read, output=output)
    return output.getvalue()


def test_no_response_and_hidden(tmp_path):
    lab = make_lab(tmp_path)
    save(lab, draft(lab).activate())
    before = lab.reopen()
    result = screen(session(lab), "W", "")
    assert "Missing work (1)" in result and "00107" in result
    assert "student work" in result and "Ready for review" not in result
    assert "00107" not in screen(session(lab, lambda *_: False))
    assert lab.reopen() == before


def test_queue_edit_and_acknowledged(pair):
    lab, prior, other = pair
    s = session(lab)
    rows = _dashboard(s)[1]
    assert len(rows) == 2
    assert sum("N" in r.queues for r in rows) == 1
    result = screen(s, "ALL", "D", "ALL", "1", "Essay", "y", "")
    assert "Saved 1" in result and "00107" not in result
    assert (
        draft(lab).state.rows("assessment_context", other)[0]["task"]["value"]
        == "Essay"
    )
    assert lab.review_current(scope, prior, allow)
    assert "Acknowledged gaps" in screen(s, "2", "A", "")
    result = screen(s, "2", "A", "1", "4", "4", "y", "C", "")
    assert "Review changes (1)" in result and "00999" not in result
    assert not lab.review_current(scope, prior, allow)


def test_supporting_documents_to_ready(tmp_path):
    lab = make_lab(tmp_path)
    prepare(lab)
    add_original(lab, scope, "scoring", "scoring_context", 42)
    s = replace(session(lab), intake=shared(lab))
    result = screen(
        s, "P", "ALL", "D", "1", "2", "yes", "D", "F", "ALL", "Essay", "y", "V", ""
    )
    assert "Added 2 documents" in result, result
    assert "Saved 3 supporting documents" in result
    assert "Ready for review (1)" in result
    assert "Review changes" in result
    assert "Reviewed" not in result
    assert len(draft(lab).state.rows("assessment_context", scope)) == 4


def test_isolated_access_exception(pair):
    lab, _, other = pair
    s = session(lab, lambda action, _: action != "review_item")
    result = screen(s, "ALL", "X", "D", "1", "2", "Writing", "yes", "")
    assert "Check permissions" in result and "Saved 1" in result
    assert (
        draft(lab).state.rows("assessment_context", other)[0]["content_area"]["value"]
        == "Writing"
    )


def test_stale_preview(tmp_path):
    lab = make_lab(tmp_path)
    prepare(lab)
    result = screen(
        session(lab),
        "A",
        "1",
        "1",
        "New",
        "y",
        pause=lambda: save(lab, draft(lab).remove("a1")),
    )
    assert "Reopen the dashboard" in result
    assert (
        draft(lab).state.rows("assessment_context", scope)[0]["task"]["value"]
        == "Draft"
    )


def test_multiple_responses_once(tmp_path):
    lab = make_lab(tmp_path)
    prepare(lab)
    add_original(lab, scope, "second", "student_response", 75)
    result = screen(session(lab), "D", "1", "2", "1", "Second", "yes", "")
    assert "1 portfolio ·" in result and "Saved 1" in result
    assert sorted(
        r["task"]["value"] for r in draft(lab).state.rows("assessment_context", scope)
    ) == ["Draft", "Second"]


def test_intake_before_first_response(tmp_path):
    lab = make_lab(tmp_path)
    save(lab, draft(lab).activate())
    (lab.root.parent / "fictional-inputs").mkdir(exist_ok=True)
    result = screen(
        replace(session(lab), intake=shared(lab)), "W", "B", "ALL", "1", "2", "yes", ""
    )
    assert "Added 2 documents" in result, result
    assert "Missing work (1)" in result.split("Added 2 documents")[-1]
    assert "Missing prompt" not in result.split("Added 2 documents")[-1]
    assert {a["role"] for a in draft(lab).state.included(scope).values()} == {
        "assessment_prompt",
        "rubric",
    }


def test_revoked_during_preview(tmp_path):
    lab = make_lab(tmp_path)
    prepare(lab)
    before = lab.reopen()
    revoked = []

    def policy(action, raw):
        return action != "inspect_dashboard" or not revoked

    result = screen(
        session(lab, policy),
        "A",
        "ALL",
        "1",
        "Changed",
        "yes",
        pause=lambda: revoked.append(True),
    )
    assert "Reopen the dashboard" in result
    assert lab.reopen() == before


def test_stale_original_is_exception(pair):
    from tests.test_desktop_lab import permit, revision

    lab, _, other = pair
    lab.withdraw(*revision(lab, 2, withdrawn=True), permit)
    result = screen(session(lab), "ALL", "X", "D", "ALL", "1", "Writing", "yes", "")
    assert "Check original" in result and "Saved 1" in result, result
    assert (
        draft(lab).state.rows("assessment_context", other)[0]["task"]["value"]
        == "Writing"
    )


def test_single_original_read_per_refresh_and_tamper_between_views(
    tmp_path, monkeypatch
):
    from vitrine.storage import desktop_lab

    lab = make_lab(tmp_path)
    prepare(lab)
    reads = []
    original = desktop_lab._read

    def count(path, limit):
        if path.name == "original":
            reads.append(path)
        return original(path, limit)

    monkeypatch.setattr(desktop_lab, "_read", count)
    s = session(lab)
    assert len(_dashboard(s)[1]) == 1
    (path,) = reads
    data = path.read_bytes()
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    with pytest.raises(ValueError):
        _dashboard(s)
    assert reads == [path, path]


def test_focused_view_checks_only_selected_row_and_rechecks_access(pair, monkeypatch):
    from vitrine.storage import desktop_lab

    lab, _, other = pair
    lab = lab.dashboard_session()
    reads = []
    original = desktop_lab._read
    inspected = []
    revoked = []

    def count(path, limit):
        if path.name == "original":
            reads.append(path)
        return original(path, limit)

    def policy(action, raw):
        if action == "inspect_dashboard":
            inspected.append(raw)
            return not revoked
        return True

    monkeypatch.setattr(desktop_lab, "_read", count)
    s = session(lab, policy)
    assert len(_dashboard(s)[1]) == len(reads) == len(inspected) == 2
    reads.clear()
    inspected.clear()
    key = other["profile_binding_id"]
    (row,) = _dashboard(s, key=key)[1]
    assert row.key == key and len(reads) == len(inspected) == 1
    revoked.append(True)
    assert not _dashboard(s, key=key)[1]
    assert len(inspected) == 2


@pytest.mark.parametrize("target", ["original", "legacy", "directory"])
def test_dashboard_session_rejects_drift(pair, target):
    import os

    lab, _, other = pair
    s = session(lab.dashboard_session())
    _, rows = _dashboard(s)
    assert len(rows) == 2
    if target == "directory":
        (lab.root / "vitrine/state/records/unexpected").mkdir(parents=True)
    else:
        if target == "original":
            entry = rows[0].destination.draft.state.registrations["local01"][1]
            path = lab.root / entry.paths(desktop=True)["original"]
        else:
            path = lab.root / "vitrine/state/current.json"
        stamp = path.stat()
        path.write_bytes(b"!" * stamp.st_size)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises(ValueError):
        _dashboard(s, key=other["profile_binding_id"])


def test_dashboard_session_rechecks_original_bytes_even_with_matching_stamp(
    pair, monkeypatch
):
    from vitrine.storage import desktop_lab

    lab, _, other = pair
    s = session(lab.dashboard_session())
    _, rows = _dashboard(s)
    entry = rows[0].destination.draft.state.registrations["local01"][1]
    path = lab.root / entry.paths(desktop=True)["original"]
    stamp = desktop_lab._identity(path.stat())
    path.write_bytes(b"!" * stamp[2])
    monkeypatch.setattr(desktop_lab, "_identity", lambda _: stamp)
    with pytest.raises(ValueError):
        _dashboard(s, key=scope["profile_binding_id"])
    with pytest.raises(ValueError):
        s.lab.reopen()


@pytest.mark.parametrize("damage", ["revision", "extra", "intent", "receipt"])
def test_same_pointer_does_not_hide_history_changes(tmp_path, damage):
    lab = make_lab(tmp_path)
    prepare(lab)
    s = session(lab.dashboard_session())
    (rev, _), rows = _dashboard(s)
    assert s.lab._session.replay is not None
    revisions = lab.target / "state/revisions"
    if damage == "extra":
        (revisions / f"{rev + 1}.json").write_bytes(b"{}")
    else:
        entry = rows[0].destination.draft.state.registrations["local01"][1]
        path = (
            revisions / f"{rev}.json"
            if damage == "revision"
            else lab.root / entry.paths(desktop=True)[damage]
        )
        data = path.read_bytes()
        path.write_bytes(data[:-1] + b"!")
    with pytest.raises(ValueError):
        _dashboard(s)


def test_replay_is_private_and_replaced_on_commit(tmp_path):
    from tests.test_dossier_records import fields

    lab = make_lab(tmp_path)
    prepare(lab)
    s = session(lab.dashboard_session())
    before, rows = _dashboard(s)
    rows[0].destination.draft.state.heads.clear()
    _, fresh = _dashboard(s)
    assert fresh[0].status == "Reviewed"
    fresh[0].destination.draft.state.heads.clear()
    assert _dashboard(s)[1][0].status == "Reviewed"
    save(lab, draft(lab).assess("c1", "a1", fields(task="Updated")))
    after, revised = _dashboard(s)
    assert after[0] == before[0] + 1 and revised[0].status != "Reviewed"


def test_replay_over_budget_uses_full_validation(tmp_path, monkeypatch):
    from vitrine.storage import desktop_lab

    lab = make_lab(tmp_path)
    prepare(lab)
    s = session(lab.dashboard_session())
    monkeypatch.setattr(desktop_lab, "_REPLAY_LIMIT", 1)
    assert _dashboard(s)[1][0].status == "Reviewed"
    assert s.lab._session.replay is None
    assert _dashboard(s)[1][0].status == "Reviewed"


def test_pending_list_shares_one_fresh_return_view(tmp_path, monkeypatch):
    from tests.test_dossier_review import changed, resolve
    from vitrine import dossier_dashboard
    from vitrine.dossier_review import ReviewTools

    lab = make_lab(tmp_path)
    prepare(lab)
    changed(lab)
    calls = []
    revoked = []

    def load(s, tools, key=None):
        calls.append(key)
        return _dashboard(s, tools, key)

    monkeypatch.setattr(dossier_dashboard, "_dashboard", load)
    answers = iter(["C", "G", "", ""])

    def read(prompt):
        if "Inspect" in prompt:
            revoked.append(True)
        return next(answers)

    output = StringIO()
    run_dashboard(
        session(lab, lambda action, _: action != "inspect_dashboard" or not revoked),
        read=read,
        output=output,
        review=ReviewTools(resolve, lambda *_: True),
    )
    assert revoked and calls == [None, scope["profile_binding_id"], None]
    result = output.getvalue().split("Left for later 1.")[-1]
    assert "No accessible portfolios" in result and "00107" not in result


def test_original_changed_inside_grant_cannot_be_viewed(tmp_path):
    lab = make_lab(tmp_path)
    prepare(lab)
    s = session(lab.dashboard_session())
    _, rows = _dashboard(s)
    ctx, intent = rows[0].destination.draft.state.registrations["local01"]
    path = lab.root / intent.paths(desktop=True)["original"]
    phases = []

    def grant(source, entry, phase):
        phases.append(phase)
        if phase == "read":
            path.write_bytes(b"!" * intent.byte_length)
        return True

    with pytest.raises(ValueError):
        s.lab.read_current(ctx, intent, grant)
    assert phases == ["preview", "read"]
