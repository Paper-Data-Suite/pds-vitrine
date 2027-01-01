import json
import sys
from dataclasses import replace
from io import StringIO

import pytest

from tests.test_dossier_dashboard import session
from tests.test_dossier_preparation import pair as pair
from tests.test_dossier_records import (
    GAPS,
    allow,
    audience,
    draft,
    fields,
    make_lab,
    prepare,
    save,
)
from tests.test_dossier_review import resolve
from tests.test_local_custody import PDF, scope
from vitrine.dossier_dashboard import run_dashboard
from vitrine.dossier_review import ReviewTools

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Desktop lab")
YES = ("E", "ALL", "y", "y", "y", "")


def run(lab, *answers, policy=allow, provider=resolve, pause=None):
    output = StringIO()
    pending = iter(answers)

    def read(prompt):
        if pause and prompt.startswith("Export "):
            pause()
        return next(pending)

    run_dashboard(
        session(lab, policy),
        read=read,
        output=output,
        review=ReviewTools(provider, lambda *_: False),
    )
    return output.getvalue()


@pytest.fixture
def lab(tmp_path):
    lab = make_lab(tmp_path)
    prepare(lab)
    return lab


def test_packet(lab):
    before = lab.reopen()
    result = run(lab, *YES)
    assert "Verified 1 of 1" in result, result
    (folder,) = (lab.root / "vitrine-v2-packets").iterdir()
    assert str(folder) in result
    assert {p.name for p in folder.iterdir()} == {
        "00-cover.html",
        "01-index.html",
        "item-001.pdf",
    }
    assert (folder / "item-001.pdf").read_bytes() == PDF
    index = (folder / "01-index.html").read_text()
    assert "Student work" in index and "item-001.pdf" in index
    for hidden in (
        "Draft",
        "Score",
        "00107",
        "reviewer01",
        "local01",
        "Prompt unavailable",
    ):
        assert hidden not in index
    assert lab.reopen()[0] == before[0] + 1
    lab = replace(lab, backup=lab.backup.copy())
    assert str(folder) in run(lab, *YES)
    assert lab.reopen()[0] == before[0] + 1
    assert len(draft(lab).state.rows("packet_export", scope)) == 1
    assert str(folder) not in run(lab, *YES, policy=lambda a, _: a != "packet_return")
    (folder / "01-index.html").write_text("tampered")
    assert str(folder) not in run(lab, *YES)


def test_class(pair):
    lab, _, other = pair
    save(lab, replace(draft(lab), scope=other).assess("c2", "a2", fields(task="Essay")))
    save(
        lab,
        replace(draft(lab), scope=other).review(
            "r2", ["a2"], audience("a2"), GAPS, "prepare"
        ),
    )
    result = run(lab, "ALL", *YES)
    assert "Verified 2 of 2" in result, result
    assert len(list((lab.root / "vitrine-v2-packets").iterdir())) == 2


def test_cancel_deny_and_stale(lab):
    before = lab.reopen()
    for n in range(3):
        assert "Cancelled" in run(lab, "E", "1", *(["y"] * n), "", "")

    def deny(action, raw):
        return action != "packet_item" or json.loads(raw)["phase"] != "export"

    assert "Export stopped" in run(lab, *YES, policy=deny)
    assert lab.reopen() == before
    result = run(lab, *YES, pause=lambda: save(lab, draft(lab).remove("a1")))
    assert "Export stopped" in result
    assert not (lab.root / "vitrine-v2-packets").exists()


def test_receipt_and_changed_disclosure(lab):
    assert "Verified 1" in run(lab, *YES)
    (folder,) = (lab.root / "vitrine-v2-packets").iterdir()
    first = (folder / "01-index.html").read_bytes()
    save(
        lab,
        draft(lab).assess("c1", "a1", fields(task="Essay & reflection", score="42")),
    )
    assert "E. Preview" not in run(lab, "")

    def new(raw):
        label, vector = resolve(raw)
        vector["disclosures"][0]["allowed_fields"].append("task")
        return label, vector

    vector = audience("a1")
    vector["disclosures"][0]["allowed_fields"].append("task")
    save(lab, draft(lab).review("review", ["a1"], vector, GAPS, "prepare"))
    stale = run(lab, "")
    assert "Review again" in stale and "E. Preview" not in stale
    result = run(lab, *YES, provider=new)
    assert "Verified 1" in result, result
    (updated,) = set(folder.parent.iterdir()) - {folder}
    index = (updated / "01-index.html").read_text()
    assert "Essay &amp; reflection" in index and "Score" not in index
    assert (folder / "01-index.html").read_bytes() == first
    old, newer = draft(lab).state.rows("packet_export", scope)
    assert newer["plan"]["composition"]["predecessor_composition_revision"] == 1
    assert old["plan"]["pointer"]["composition_revision"] == 1
    assert newer["plan"]["companion"]["composition_revision"] == 2


@pytest.mark.parametrize("attack", ["extra", "modified", "denied"])
def test_publication_guard(lab, attack):
    before = lab.reopen()

    def gate(action, raw):
        if action == "packet_publish" and attack != "denied":
            (stage,) = (lab.root / "vitrine-v2-packets").iterdir()
            (
                stage / ("unlisted.txt" if attack == "extra" else "00-cover.html")
            ).write_text("wrong")
        return not (action == "packet_record" and attack == "denied")

    result = run(lab, *YES, policy=gate)
    assert "Export stopped" in result and "vitrine-v2-packets" not in result
    assert lab.reopen() == before
    assert all(
        p.name.startswith(".pending-")
        for p in (lab.root / "vitrine-v2-packets").iterdir()
    )


def test_partial_class_stops_at_revocation(pair):
    lab, _, other = pair
    save(lab, replace(draft(lab), scope=other).assess("c2", "a2", fields(task="Essay")))
    save(
        lab,
        replace(draft(lab), scope=other).review(
            "r2", ["a2"], audience("a2"), GAPS, "prepare"
        ),
    )

    def gate(action, raw):
        return action != "packet_publish" or json.loads(raw)["scope"] == other

    result = run(lab, "ALL", *YES, policy=gate)
    assert "Verified 1 of 2" in result and "Export stopped" in result, result
    assert len(draft(lab).state.rows("packet_export", other)) == 1
    assert not draft(lab).state.rows("packet_export", scope)


def changed_policy(raw):
    label, terms = resolve(raw)
    if json.loads(raw)["scope"] == scope:
        terms["policy_revision"] = 2
    return label, terms


def test_review_again_then_export(lab):
    from tests.test_dossier_review import APPROVE, screen

    assert "Verified 1" in run(lab, *YES)
    (prior,) = (lab.root / "vitrine-v2-packets").iterdir()
    saved = {p: p.read_bytes() for p in prior.rglob("*") if p.is_file()}
    before = lab.reopen()
    result, seen = screen(lab, "U", *APPROVE[2:], "", provider=changed_policy)
    assert "Prepared. Nothing shared." in result and len(seen) == 1, result
    assert lab.reopen()[0] == before[0] + 1
    review = draft(lab).state.rows("preparation_review", scope)[0]
    assert review["revision"] == 2
    assert review["review_input"]["audience"]["policy_revision"] == 2
    assert "Verified 1" in run(lab, *YES, provider=changed_policy)
    assert len(draft(lab).state.rows("packet_export", scope)) == 2
    assert all(p.read_bytes() == data for p, data in saved.items())


def test_review_again_mixed_classes(pair):
    lab, _, other = pair
    save(lab, replace(draft(lab), scope=other).assess("c2", "a2", fields(task="Essay")))
    save(
        lab,
        replace(draft(lab), scope=other).review(
            "r2", ["a2"], audience("a2"), GAPS, "prepare"
        ),
    )
    result = run(lab, "ALL", "U", "s", *YES, provider=changed_policy)
    assert result.count("2 portfolios · 1 reviewed") >= 2
    assert "Review 1 of 1" in result and "Verified 1 of 1" in result
    assert not draft(lab).state.rows("packet_export", scope)
    assert len(draft(lab).state.rows("packet_export", other)) == 1


def test_review_unavailable(lab):
    before = lab.reopen()

    def unavailable(raw):
        raise PermissionError("private decision")

    for provider in (unavailable, lambda _: ("private decision", {})):
        result = run(lab, "X", "", provider=provider)
        assert "Check sharing permissions" in result
        assert all(
            s not in result
            for s in ("E. Preview", "U. Review", "private decision", "Draft")
        )
    assert lab.reopen() == before


def test_review_again_permissions_change_at_confirmation(lab):
    from tests.test_dossier_review import APPROVE, screen

    before = lab.reopen()
    changed = []

    def provider(raw):
        label, terms = changed_policy(raw)
        if changed:
            terms["policy_revision"] = 3
        return label, terms

    result, _ = screen(
        lab, "U", *APPROVE[2:], provider=provider, pause=lambda: changed.append(True)
    )
    assert changed and "Reopen the dashboard" in result
    assert lab.reopen() == before
