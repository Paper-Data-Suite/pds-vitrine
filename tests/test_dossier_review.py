import json
import sys
from io import StringIO

import pytest

from tests.test_dossier_dashboard import session
from tests.test_dossier_preparation import add_original
from tests.test_dossier_preparation import pair as pair
from tests.test_dossier_records import (
    allow,
    audience,
    draft,
    fields,
    make_lab,
    prepare,
    save,
)
from tests.test_local_custody import PDF, scope
from vitrine.dossier_dashboard import run_dashboard
from vitrine.dossier_review import ReviewTools

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Desktop lab")


def resolve(raw):
    items = json.loads(raw)["items"]
    return "School review team", audience(*(r["association"]["id"] for r in items))


def screen(lab, *answers, policy=allow, provider=resolve, viewer=None, pause=None):
    output = StringIO()
    pending = iter(answers)
    seen = []

    def inspect(title, media, data):
        assert media == "application/pdf" and data == PDF
        seen.append(title)
        return True if viewer is None else viewer()

    def read(prompt):
        if pause and "Confirm inspection" in prompt:
            pause()
        return next(pending)

    run_dashboard(
        session(lab, policy),
        read=read,
        output=output,
        review=ReviewTools(provider, inspect),
    )
    return output.getvalue(), seen


def changed(lab):
    save(lab, draft(lab).assess("c1", "a1", fields(task="Essay", score="4")))


@pytest.fixture
def lab(tmp_path):
    store = make_lab(tmp_path)
    prepare(store)
    changed(store)
    return store


APPROVE = (
    "C",
    "G",
    "i",
    "p",
    "Separate prompt",
    "No rubric",
    "No scoring sheet",
    "yes",
)


def test_acknowledge_and_restart(lab):
    result, seen = screen(lab, *APPROVE, "")
    assert "Prepared. Nothing shared." in result and "1 reviewed" in result
    assert "Essay" not in result.split("Prepared for")[1]
    assert seen == ["Item 1 of 1 · Student work"]
    (review,) = draft(lab).state.rows("preparation_review", scope)
    assert review["revision"] == 2
    assert review["observations"][2]["acknowledgment"]["reason"] == "No rubric"
    assert lab.review_current(scope, review["review_input_sha256"], allow)


def test_revise_and_next(pair):
    lab, _, other = pair
    changed(lab)
    result, seen = screen(
        lab, "ALL", "N", "G", "e", "1", "1", "Essay", "y", "i", "r", "y", "i", "s", ""
    )
    assert "Revision requested" in result and "Saved 1. Left for later 1." in result, (
        result
    )
    assert len(seen) == 2
    assert draft(lab).state.rows("preparation_review", other)[0]["decision"] == "revise"
    assert len(draft(lab).state.rows("preparation_review", scope)) == 1


def test_refused_inspection_and_unexplained_gap(lab):
    before = lab.reopen()
    assert (
        "Inspection incomplete"
        in screen(lab, "N", "G", "i", "", viewer=lambda: False)[0]
    )
    assert "Deferred" in screen(lab, "N", "G", "i", "p", "", "")[0]
    assert "No review saved" in screen(lab, *APPROVE[:-1], "", "")[0]
    assert lab.reopen() == before


def test_authority_revocation(lab):
    before = lab.reopen()
    denied = []

    def policy(action, raw):
        return not (denied and action == "review_item")

    result, _ = screen(lab, *APPROVE, policy=policy, pause=lambda: denied.append(True))
    assert "Reopen the dashboard" in result
    assert lab.reopen() == before
    result, seen = screen(
        lab, "C", "G", "i", policy=lambda a, _: a != "inspect_review_original"
    )
    assert not seen and "Reopen the dashboard" in result


def test_audience_and_source_drift(lab):
    before = lab.reopen()
    revised = []

    def provider(raw):
        label, body = resolve(raw)
        if revised:
            body["policy_revision"] = 2
        return label, body

    result, _ = screen(
        lab, *APPROVE, provider=provider, pause=lambda: revised.append(True)
    )
    assert "Reopen the dashboard" in result
    assert lab.reopen() == before
    result, _ = screen(lab, *APPROVE, pause=lambda: save(lab, draft(lab).remove("a1")))
    assert "Reopen the dashboard" in result
    assert lab.reopen()[0] == before[0] + 1


def test_order_and_allowed_context(lab):
    add_original(lab, scope, "prompt", "assessment_prompt", 31)
    save(lab, draft(lab).assess("cp", "promptlink", fields(task="Prompt")))

    def provider(raw):
        name, body = resolve(raw)
        body["disclosures"][1]["allowed_fields"].append("score")
        return name, body

    result, seen = screen(
        lab, "N", "G", "i", "2,1", "i", "", "r", "yes", "", provider=provider
    )
    assert "Keep all items" in result and "Score · 4" in result
    assert seen == ["Item 1 of 2 · Assignment prompt", "Item 2 of 2 · Student work"]
    assert "promptlink" not in result


def test_edit_after_preview_requires_fresh_inspection(lab):
    result, seen = screen(
        lab, "C", "G", "i", "e", "1", "4", "5", "yes", "i", "r", "y", ""
    )
    assert len(seen) == 2 and "Revision requested" in result
    state = draft(lab).state
    (context,) = state.rows("assessment_context", scope)
    assert context["score"]["value"] == "5"
    (review,) = state.rows("preparation_review", scope)
    assert review["context_refs"][0]["revision"] == context["revision"]


def test_expired_inspection_and_bad_disclosure(lab):
    before = lab.reopen()

    def policy(action, raw):
        return (
            action != "inspect_review_original" or json.loads(raw)["phase"] != "confirm"
        )

    result, seen = screen(lab, *APPROVE, policy=policy)
    assert len(seen) == 1 and "Reopen the dashboard" in result

    def invalid(raw):
        name, body = resolve(raw)
        body["disclosures"] = None
        return name, body

    result, seen = screen(lab, "N", "G", "i", provider=invalid)
    assert not seen and "Reopen the dashboard" in result
    assert lab.reopen() == before


def test_stop_leaves_authorized_pending_list(pair):
    lab, _, other = pair
    changed(lab)
    result, _ = screen(
        lab, "ALL", "N", "G", "e", "1", "1", "Essay", "yes", "i", "r", "y", "", ""
    )
    assert "Saved 1. Left for later 1." in result
    assert "Pending · english10_p2" in result
    assert draft(lab).state.rows("preparation_review", other)[0]["decision"] == "revise"


@pytest.fixture
def two_classes(pair):
    from dataclasses import replace

    lab, _, other = pair
    changed(lab)
    save(lab, replace(draft(lab), scope=other).assess("c2", "a2", fields(task="Essay")))
    return lab, other


SHARED = ("ALL", "N", "H", "Oral prompt", "No rubric", "Conference")


def reasons(lab, target):
    (review,) = draft(lab).state.rows("preparation_review", target)
    return {
        entry["slot"]: entry["acknowledgment"]["reason"]
        for entry in review["observations"]
        if entry["acknowledgment"]
    }


def test_shared_exception_does_not_cross_classes(two_classes):
    lab, other = two_classes
    result, seen = screen(
        lab, *SHARED, "i", "p", "2", "Alternate rubric", "yes", "i", "p", "y", ""
    )
    assert len(seen) == 2 and "Saved 2" in result
    assert "Alternate rubric" not in result.split("Review 2 of 2")[-1]
    assert reasons(lab, other) == dict(
        assessment_prompt="Oral prompt",
        rubric="Alternate rubric",
        scoring_context="Conference",
    )
    assert reasons(lab, scope) == dict(
        assessment_prompt="Oral prompt",
        rubric="No rubric",
        scoring_context="Conference",
    )


def test_blank_shared_field_and_present_material(two_classes):
    lab, other = two_classes
    add_original(lab, scope, "prompt", "assessment_prompt", 31)
    save(lab, draft(lab).assess("cp", "promptlink", fields(task="Prompt")))
    result, seen = screen(
        lab,
        "ALL",
        "N",
        "H",
        "",
        "Conference",
        "i",
        "p",
        "Oral",
        "Separate",
        "y",
        "i",
        "",
        "p",
        "Unavailable",
        "y",
        "",
    )
    assert len(seen) == 3 and "Saved 2" in result
    assert reasons(lab, other)["assessment_prompt"] == "Oral"
    assert reasons(lab, other)["rubric"] == "Separate"
    assert reasons(lab, scope) == dict(
        rubric="Unavailable", scoring_context="Conference"
    )


def test_shared_suggestions_not_saved_or_carried_forward(two_classes):
    lab, _ = two_classes
    before = lab.reopen()
    result, seen = screen(
        lab, *SHARED, "i", "p", "n", "i", "p", "1", "", "N", "G", "i", "p", "", "s", ""
    )
    assert len(seen) == 3 and "Deferred" in result
    assert lab.reopen() == before


def test_shared_review_still_requires_inspection_and_fresh_access(two_classes):
    lab, _ = two_classes
    before = lab.reopen()
    result, seen = screen(lab, *SHARED, "i", "s", "", viewer=lambda: False)
    assert seen and "Inspection incomplete" in result
    revoked = []
    result, _ = screen(
        lab,
        *SHARED,
        "i",
        "p",
        "y",
        pause=lambda: revoked.append(True),
        policy=lambda action, _: not (revoked and action == "review_item"),
    )
    assert revoked and "Reopen the dashboard" in result and lab.reopen() == before


def test_changed_work_discards_shared_reasons(two_classes):
    lab, other = two_classes
    result, _ = screen(
        lab,
        *SHARED,
        "e",
        "1",
        "1",
        "Different task",
        "y",
        "i",
        "p",
        "Revised prompt",
        "Specific rubric",
        "Pending",
        "y",
        "s",
        "",
    )
    assert "Work changed" in result
    assert reasons(lab, other) == dict(
        assessment_prompt="Revised prompt",
        rubric="Specific rubric",
        scoring_context="Pending",
    )


def test_no_shared_reason_for_missing_student_work(two_classes):
    from dataclasses import replace

    from vitrine.dossier_dashboard import _dashboard
    from vitrine.dossier_review import shared_gaps

    lab, other = two_classes
    for target, key, n in ((scope, "a1", 41), (other, "a2", 42)):
        add_original(lab, target, f"prompt{n}", "assessment_prompt", n)
        save(lab, replace(draft(lab), scope=target).remove(key))
    rows = _dashboard(session(lab))[1]
    assert shared_gaps(rows) == {"rubric": 2, "scoring_context": 2}
