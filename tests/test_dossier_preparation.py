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


def menu(lab, *answers, policy=allow, pause=None, intake=None):
    session = Preparation(
        lab,
        replace(CTX.actor, actor_id="secondteacher"),
        CTX.recorded_at + timedelta(days=1),
        "auth",
        1,
        policy,
        intake,
    )
    output = StringIO()
    pending = iter(answers)

    def read(prompt):
        output.write(prompt + "\n")
        if pause and ("Save these" in prompt or "Add these shared" in prompt):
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


def test_template_restart_and_privacy(pair):
    lab, prior, other = pair
    assert "Template saved" in menu(lab, "ALL", "2", "1", "S", "Argument", "y")
    assert lab.review_current(scope, prior, allow)
    lab = replace(lab, backup=lab.backup.copy())
    (template,) = draft(lab).state.rows("assessment_template", scope)
    assert template["details"] == {"task": "Draft", "scale": "1–4"}
    before = lab.reopen()
    assert "already in use" in menu(lab, "ALL", "2", "1", "S", "argument")
    assert "Cancelled" in menu(lab, "ALL", "1", "ALL", "T", "1", "n")
    assert lab.reopen() == before
    assert "Saved 1" in menu(lab, "ALL", "2", "ALL", "T", "1", "yes")
    (target,) = draft(lab).state.rows("assessment_context", other)
    assert target["score"] == target["feedback_refs"] == {"state": "unknown"}
    assert target["task"]["value"] == "Draft"
    assert lab.review_current(scope, prior, allow)
    assert "Already up to date" in menu(lab, "ALL", "2", "ALL", "T", "1")


def add_original(lab, target, key, role, n):
    ctx, i = revision(
        lab,
        1,
        **{
            k: target[k]
            for k in ("portfolio_subject_id", "portfolio_id", "profile_binding_id")
        },
    )
    intent = ctx.bind(
        replace(i, evidence_id=key, request_id=key, transaction_id=f"{n:032x}")
    )
    place(lab, (ctx, intent))
    save(lab, replace(draft(lab), scope=target).include(key + "link", key, 1, role))


def test_template_local_evidence_and_exceptions(pair):
    lab, _, other = pair
    add_original(lab, scope, "criteria", "rubric", 10)
    add_original(lab, scope, "prompt", "assessment_prompt", 11)
    assert "Template saved" in menu(lab, "ALL", "1", "S", "Essay", "y", "y", "y")
    before = lab.reopen()
    result = menu(lab, "ALL", "2", "T", "1")
    assert "Skipped" in result and lab.reopen() == before
    add_original(lab, other, "criteria2", "rubric", 12)
    add_original(lab, other, "prompt2", "assessment_prompt", 13)
    before = lab.reopen()
    result = menu(lab, "ALL", "ALL", "T", "1", "y")
    assert "Saved 2" in result
    assert lab.reopen()[0] == before[0] + 1
    state = draft(lab).state
    for target, key in ((scope, "criterialink"), (other, "criteria2link")):
        (row,) = state.rows("assessment_context", target)
        assert row["rubric_refs"]["value"][0]["id"] == key
    save(lab, draft(lab).remove("promptlink"))
    assert "No available templates" in menu(lab, "ALL", "ALL", "T")


def test_template_denial_and_tampering(pair):
    lab, _, other = pair
    assert "Template saved" in menu(lab, "ALL", "2", "1", "S", "Essay", "y")
    before = lab.reopen()

    def deny(action, raw):
        return action != "use_template"

    result = menu(lab, "ALL", "1", "1", "T", policy=deny)
    assert "Essay" not in result and "No available" in result
    assert "Check access" in menu(
        lab, "ALL", "1", "1", "T", "1", policy=lambda a, _: a != "match_template"
    )
    calls = []

    def revoke(action, raw):
        if action == "use_template":
            calls.append(action)
        return len(calls) < 2

    assert "Check access" in menu(lab, "ALL", "1", "1", "T", "1", "y", policy=revoke)
    assert lab.reopen() == before
    (template,) = draft(lab).state.rows("assessment_template", scope)
    from tests.test_dossier_records import fields
    from vitrine.storage.dossier_records import encode, link

    row = (
        replace(draft(lab), scope=other)
        .assess("c2", "a2", fields(task="Draft", scale="1–4", score="3"))
        .row()
    )
    row["template_ref"] = link(template)
    with pytest.raises(ValueError):
        save(lab, Change(encode(row)))
    for k in ("score", "scale", "task"):
        row[k]["actor"] = template["actor"]
    row["actor"] = template["actor"]
    with pytest.raises(ValueError):
        save(lab, Change(encode(row)))
    assert lab.reopen() == before


def shared(lab):
    from tests.test_local_custody import PDF
    from vitrine.dossier_intake import Intake

    paths = tuple(
        lab.root.parent / "fictional-inputs" / name
        for name in ("prompt.pdf", "rubric.pdf")
    )
    payloads = (PDF + b"\n", PDF + b"\n\n")
    for path, data in zip(paths, payloads, strict=True):
        path.write_bytes(data)
    return Intake(
        paths, lambda data, media: media == "application/pdf" and data in payloads
    )


def test_distribute_across_classes(pair):
    lab, prior, other = pair
    inputs = shared(lab)
    before = lab.reopen()
    result = menu(lab, "ALL", "2", "ALL", "D", "1", "2", "y", intake=inputs)
    assert "Added 4 documents" in result, result
    assert lab.reopen()[0] == before[0] + 5
    assert not lab.review_current(scope, prior, allow)
    state = draft(lab).state
    for target in (scope, other):
        items = state.included(target)
        assert {v["role"] for v in items.values()} == {
            "assessment_prompt",
            "rubric",
            "student_response",
        }
        for item in items.values():
            assert state.resolve(item)["scope"] == target
    after = lab.reopen()
    assert "Already complete 2" in menu(lab, "ALL", "ALL", "D", "1", "2", intake=inputs)
    assert lab.reopen() == after
    assert "Template saved" in menu(lab, "ALL", "1", "S", "Assignment", "y", "y", "yes")
    assert "Saved 2" in menu(lab, "ALL", "ALL", "T", "1", "yes")
    lab.audit()


def test_distribute_retry(pair):
    lab, prior, other = pair
    inputs = shared(lab)
    before = lab.reopen()

    def deny(action, raw):
        return action != "curate_local"

    result = menu(
        lab, "ALL", "2", "ALL", "D", "1", "", "yes", intake=inputs, policy=deny
    )
    assert "Check access" in result, result
    assert lab.reopen()[0] == before[0] + 2
    assert lab.review_current(scope, prior, allow)
    assert len(draft(lab).state.included(other)) == 1
    assert "Added 2 documents" in menu(
        lab, "ALL", "2", "ALL", "D", "1", "", "yes", intake=inputs
    )
    assert lab.reopen()[0] == before[0] + 3
    lab.audit()


def test_distribute_cancel_and_change(pair):
    lab, _, _ = pair
    inputs = shared(lab)
    before = lab.reopen()
    answers = ("ALL", "2", "ALL", "D", "1", "2")
    assert "Cancelled" in menu(lab, *answers, "", intake=inputs)
    assert "different documents" in menu(
        lab, "ALL", "2", "ALL", "D", "1", "1", intake=inputs
    )
    assert "Check access" in menu(
        lab,
        *answers,
        "y",
        intake=inputs,
        pause=lambda: inputs.files[1].write_bytes(b"changed"),
    )
    assert lab.reopen() == before


def test_distribute_conflict(pair):
    lab, _, other = pair
    inputs = shared(lab)
    add_original(lab, scope, "different", "rubric", 88)
    result = menu(lab, "ALL", "ALL", "D", "1", "2", "yes", intake=inputs)
    assert "Skipped 1" in result and "Added 2 documents" in result, result
    state = draft(lab).state
    assert len(state.included(scope)) == 2
    assert len(state.included(other)) == 3


def test_distribute_interrupted_between_copies(pair, monkeypatch):
    from vitrine.dossier_intake import Copy

    lab, prior, other = pair
    inputs = shared(lab)
    before = lab.reopen()
    original = Copy.register

    def interrupt(self, session, intake, expected):
        if self.work.draft.scope == other:
            raise OSError("simulated interruption")
        return original(self, session, intake, expected)

    answers = ("ALL", "2", "ALL", "D", "", "2", "yes")
    with monkeypatch.context() as patch:
        patch.setattr(Copy, "register", interrupt)
        assert "Save status uncertain" in menu(lab, *answers, intake=inputs)
    assert lab.reopen()[0] == before[0] + 1
    assert lab.review_current(scope, prior, allow)
    lab = replace(lab, backup=lab.backup.copy())
    assert "Added 2 documents" in menu(lab, *answers, intake=inputs)
    assert lab.reopen()[0] == before[0] + 3
    lab.audit()


def test_distribute_keep_conflict(pair):
    lab, _, other = pair
    inputs = shared(lab)
    add_original(lab, scope, "oldrubric", "rubric", 89)
    result = menu(lab, "ALL", "ALL", "D", "1", "2", "k", intake=inputs)
    assert "K can add Prompt only" in result and "Added 3 documents" in result, result
    state = draft(lab).state
    assert set(a["role"] for a in state.included(scope).values()) == {
        "rubric",
        "assessment_prompt",
        "student_response",
    }
    assert state.included(scope)["oldrubriclink"]["decision"] == "include"
    assert len(state.included(other)) == 3
