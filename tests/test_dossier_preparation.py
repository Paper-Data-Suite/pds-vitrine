import json
import sys
from dataclasses import replace
from datetime import timedelta
from io import StringIO

import pytest

from tests.test_desktop_lab import place, revision
from tests.test_dossier_records import allow, draft, make_lab, prepare, save
from tests.test_local_custody import CTX, scope
from vitrine.dossier_preparation import Preparation, run_preparation
from vitrine.storage.dossier_records import Change

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Desktop lab")


def menu(lab, *answers, policy=allow, pause=None):
    session = Preparation(
        lab,
        replace(CTX.actor, actor_id="secondteacher"),
        CTX.recorded_at + timedelta(days=1),
        "auth",
        1,
        policy,
    )
    output = StringIO()
    pending = iter(answers)

    def read(prompt):
        output.write(prompt + "\n")
        if pause and "Save these" in prompt:
            pause()
        return next(pending)

    run_preparation(session, read=read, output=output)
    return output.getvalue()


@pytest.fixture
def pair(tmp_path):
    lab = make_lab(tmp_path, True)
    prior = prepare(lab)
    other = dict(
        scope,
        portfolio_id="otherportfolio",
        portfolio_subject_id="otherstudent",
        profile_binding_id="binding02",
    )
    save(lab, replace(draft(lab), scope=other).activate())
    ctx, i = revision(
        lab,
        1,
        portfolio_id="otherportfolio",
        portfolio_subject_id="otherstudent",
        profile_binding_id="binding02",
    )
    other_intent = ctx.bind(
        replace(i, evidence_id="local02", request_id="other", transaction_id="e" * 32)
    )
    place(lab, (ctx, other_intent))
    save(
        lab,
        replace(draft(lab), scope=other).include(
            "a2", "local02", 1, "student_response"
        ),
    )
    return lab, prior, other


def test_two_classes_one_revision(pair):
    lab, prior, other = pair
    before = lab.reopen()
    result = menu(lab, "ALL", "2", "ALL", "A", "Final essay", "Writing", "1–4", "y")
    assert "Saved 2" in result and "4. Score" not in result
    assert lab.reopen()[0] == before[0] + 1
    assert not lab.review_current(scope, prior, allow)
    state = draft(lab).state
    for target in (scope, other):
        (row,) = state.rows("assessment_context", target)
        assert row["task"]["value"] == "Final essay"
        assert row["content_area"]["value"] == "Writing"
        assert row["scale"]["value"] == "1–4"
        assert row["task"]["actor"]["actor_id"] == "secondteacher"
        if target == scope:
            assert row["score"]["value"] == "3"
            assert row["score"]["actor"]["actor_id"] == CTX.actor.actor_id
        else:
            assert row["score"] == {"state": "unknown"}
    after = lab.reopen()
    assert "Already up to date" in menu(lab, "ALL", "ALL", "1", "Final essay")
    assert lab.reopen() == after


def test_attention_and_scope(pair):
    lab, prior, other = pair
    before = lab.reopen()
    assert "Nothing saved" in menu(lab, "ALL", "2", "ALL", "3", "Percent")
    assert "Cancelled" in menu(lab, "ALL", "1", "ALL", "1", "Practice", "")
    assert lab.reopen() == before
    result = menu(lab, "ALL", "1", "ALL", "1", "Practice", "yes")
    assert "Saved 1" in result and "00107" not in result
    assert lab.review_current(scope, prior, allow)
    assert (
        draft(lab).state.rows("assessment_context", other)[0]["task"]["value"]
        == "Practice"
    )


def test_revoked_member_stops_group(pair):
    lab, prior, other = pair
    before = lab.reopen()
    calls = []

    def deny(action, raw):
        if action == "supply_context":
            calls.append(json.loads(raw)["record"]["item_ref"]["id"])
        return len(calls) < 4

    assert "Check access" in menu(
        lab, "ALL", "2", "ALL", "2", "English", "y", policy=deny
    )
    assert calls == ["a1", "a2"] * 2
    assert lab.reopen() == before
    assert lab.review_current(scope, prior, allow)
    assert not draft(lab).state.rows("assessment_context", other)


def test_hidden_and_stale(tmp_path):
    lab = make_lab(tmp_path)
    prepare(lab)
    assert "00107" not in menu(lab, policy=lambda *_: False)

    def change():
        save(lab, draft(lab).remove("a1"))

    result = menu(lab, "2", "1", "4", "4", "y", pause=change)
    assert "Check access" in result
    assert (
        draft(lab).state.rows("assessment_context", scope)[0]["score"]["value"] == "3"
    )


def test_invalid_groups():
    row = dict(record_type="assessment_context", id="ctx")
    for rows in (
        [row, row],
        [row, dict(row, id="other", actor={})],
        [row, dict(row, id="x", record_type="local_association")],
    ):
        with pytest.raises(ValueError):
            Change.group(rows).members()


def test_permissions_and_single_score(tmp_path):
    lab = make_lab(tmp_path)
    prior = prepare(lab)
    result = menu(
        lab, "1", "4", "4", "yes", policy=lambda action, _: action != "review_item"
    )
    assert "Check permissions" in result and "Saved 1" in result
    assert not lab.review_current(scope, prior, allow)
    updated = draft(lab).state.rows("assessment_context", scope)[0]
    assert updated["score"]["value"] == "4"
    assert updated["task"]["value"] == "Draft"
    assert updated["task"]["actor"]["actor_id"] == CTX.actor.actor_id


def test_group_cannot_replace_individual_fields(pair):
    lab, prior, other = pair
    from tests.test_dossier_records import fields

    d = draft(lab)
    initial = lab.reopen()
    second = replace(d, scope=other).assess("c2", "a2", fields(task="Essay")).row()
    for edits in (dict(score="4"), dict(scale="Percent"), dict(task="Different")):
        values = dict(task="Essay", score="3", scale="1–4")
        values.update(edits)
        first = d.assess("c1", "a1", fields(**values)).row()
        with pytest.raises(ValueError):
            lab.commit_dossier(Change.group([first, second]), initial, allow)
    assert lab.reopen() == initial
    assert lab.review_current(scope, prior, allow)
