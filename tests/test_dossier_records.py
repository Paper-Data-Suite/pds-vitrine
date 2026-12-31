import sys
from dataclasses import replace

import pytest

from tests.subject_helpers import make_subject_workspace
from tests.test_desktop_lab import permit, place, revision
from tests.test_local_custody import CTX, PDF, scope
from vitrine.models import (
    ClassQualifiedStudentRef,
    Portfolio,
    PortfolioSubject,
    PortfolioSubjectClassLink,
)
from vitrine.storage.desktop_lab import DesktopLab, _inventory
from vitrine.storage.dossier_records import FIELDS, Change, Draft, encode, link, project
from vitrine.storage.store import commit_record_batch, load_current_records

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="Synthetic desktop store"
)


def allow(action, raw):
    return True


@pytest.fixture
def lab(tmp_path):
    return make_lab(tmp_path)


def make_lab(tmp_path, paired=False):
    root = make_subject_workspace(tmp_path)
    (root / ".synthetic-vitrine").write_bytes(b"fictional-only")
    sid = CTX.portfolio_subject_id
    student = ClassQualifiedStudentRef(
        class_id="english10_p2", school_year="2026-2027", student_id="00107"
    )
    records = (
        PortfolioSubject(
            portfolio_subject_id=sid, created_by=CTX.actor, created_at=CTX.recorded_at
        ),
        PortfolioSubjectClassLink(
            portfolio_subject_id=sid,
            subject_link_id="confirmed01",
            student_reference=student,
            confirmed_by=CTX.actor,
            confirmed_at=CTX.recorded_at,
            confirmation_basis="teacher_confirmed",
            authority_reference="roster",
        ),
        Portfolio(
            portfolio_id=CTX.portfolio_id,
            portfolio_subject_id=sid,
            created_by=CTX.actor,
            created_at=CTX.recorded_at,
        ),
    )
    if paired:
        sid2 = "otherstudent"
        records += (
            replace(records[0], portfolio_subject_id=sid2),
            replace(
                records[1],
                portfolio_subject_id=sid2,
                subject_link_id="confirmed02",
                student_reference=replace(
                    student, class_id="csp_p1", student_id="00999"
                ),
            ),
            replace(
                records[2], portfolio_subject_id=sid2, portfolio_id="otherportfolio"
            ),
        )
    commit_record_batch(root, records, expected_state_revision=None)
    target = DesktopLab(
        root, "f" * 32, _inventory(root / "vitrine"), lambda phase: True
    )
    target.upgrade()
    return target


def draft(lab):
    return Draft(
        project(load_current_records(lab.root), lab.reconstruct()),
        scope,
        CTX.actor,
        CTX.recorded_at,
        "authorization",
        1,
    )


def save(lab, event):
    return lab.commit_dossier(event, lab.reopen(), allow)


def fields(**changes):
    return {
        k: dict(state="known", value=changes[k])
        if k in changes
        else dict(state="unknown")
        for k in FIELDS
    }


def audience(*items):
    return dict(
        recipient_scope="reviewer01",
        representation="directory_package",
        policy_revision=1,
        disclosures=[
            dict(
                item_id=k,
                decision=dict(id="allow_" + k, revision=1),
                allowed_fields=["original"],
            )
            for k in items
        ],
    )


GAPS = dict(
    assessment_prompt="Prompt unavailable",
    rubric="Rubric pending",
    scoring_context="Score pending",
)


def prepare(lab):
    save(lab, draft(lab).activate())
    entry = revision(lab, 1)
    place(lab, entry)
    save(lab, draft(lab).include("a1", entry[1].evidence_id, 1, "student_response"))
    save(
        lab, draft(lab).assess("c1", "a1", fields(task="Draft", score="3", scale="1–4"))
    )
    review = draft(lab).review("review", ["a1"], audience("a1"), GAPS, "prepare")
    save(lab, review)
    return review.row()["review_input_sha256"]


def test_restart_update_remove(lab):
    digest = prepare(lab)
    restart = replace(lab, backup=lab.backup.copy())
    assert restart.review_current(scope, digest, allow)
    save(restart, draft(restart).assess("c1", "a1", fields(score="4")))
    assert not lab.review_current(scope, digest, allow)
    updated = draft(lab).review("review", ["a1"], audience("a1"), GAPS, "prepare")
    save(lab, updated)
    fresh = updated.row()["review_input_sha256"]
    assert fresh != digest and lab.review_current(scope, fresh, allow)
    save(lab, draft(lab).remove("a1"))
    assert not lab.review_current(scope, fresh, allow)
    lab.audit()
    assert _inventory(lab.root / "vitrine") == lab.backup


@pytest.mark.parametrize("withdraw", [True, False])
def test_custody_changes_invalidate(lab, withdraw):
    digest = prepare(lab)
    if withdraw:
        lab.withdraw(*revision(lab, 2, withdrawn=True), permit)
    else:
        changed = PDF + b"\n"
        place(lab, revision(lab, 2, changed), changed)
    assert not lab.review_current(scope, digest, allow)
    with pytest.raises(ValueError):
        draft(lab).review("review", ["a1"], audience("a1"), GAPS, "prepare")
    save(lab, draft(lab).remove("a1"))
    if not withdraw:
        save(lab, draft(lab).include("a2", "local01", 2, "student_response"))
        assert not lab.review_current(scope, digest, allow)


def test_profile_identity_authorization(lab):

    proposed = draft(lab).activate()
    before = lab.reopen()
    seen = []

    def revoke(action, raw):
        seen.append(action)
        return len(seen) == 1

    with pytest.raises(PermissionError):
        lab.commit_dossier(proposed, before, revoke)
    assert seen == ["activate_profile"] * 2
    for key in ("portfolio_id", "portfolio_subject_id"):
        with pytest.raises(ValueError):
            replace(draft(lab), scope={**scope, key: "other"}).activate()
    forged = proposed.row()
    forged["template"]["purpose"] = "regulated"
    with pytest.raises(ValueError):
        save(lab, Change(encode(forged)))
    roster = lab.root / "classes/english10_p2/roster.csv"
    roster.write_bytes(roster.read_bytes().replace(b"00107", b"00998"))
    with pytest.raises(ValueError):
        save(lab, proposed)
    assert lab.reopen() == before


def test_context_references_and_gaps(lab):
    save(lab, draft(lab).activate())
    first = revision(lab, 1)
    place(lab, first)
    for key, role in (
        ("work", "student_response"),
        ("criteria", "rubric"),
        ("comments", "producer_feedback"),
    ):
        save(lab, draft(lab).include(key, "local01", 1, role))
    d = draft(lab)
    links = d.state.included(scope)
    before = lab.reopen()
    with pytest.raises(ValueError):
        save(lab, d.include("duplicate", "local01", 1, "student_response"))
    with pytest.raises(ValueError):
        save(lab, d.assess("c", "work", fields(rubric_refs=[link(links["comments"])])))
    with pytest.raises(ValueError):
        save(
            lab,
            d.assess(
                "c",
                "work",
                fields(feedback_refs=[dict(link(links["comments"]), revision=2)]),
            ),
        )
    assert lab.reopen() == before
    context = d.assess(
        "c",
        "work",
        fields(
            rubric_refs=[link(links["criteria"])],
            feedback_refs=[link(links["comments"])],
            score="3.50 / 4",
            scale="raw",
        ),
    )
    save(lab, context)
    order = list(links)
    with pytest.raises(ValueError):
        draft(lab).review("r", order, audience(*order), {}, "revise")
    for key in ("criteria", "comments"):
        save(lab, draft(lab).assess("context_" + key, key, fields()))
    d = draft(lab)
    with pytest.raises(ValueError):
        d.review("r", order, audience(*order), {}, "prepare")
    gaps = {
        "assessment_prompt": "Not supplied",
        "scoring_context": "Original unavailable",
    }
    review = d.review("r", order, audience(*order), gaps, "prepare")
    assert len(review.row()["observations"]) == 7
    save(lab, review)
    save(lab, draft(lab).remove("criteria"))
    with pytest.raises(ValueError):
        draft(lab).review(
            "r", ["work", "comments"], audience("work", "comments"), {}, "revise"
        )


def test_review_integrity_and_unrelated_write(lab):
    from vitrine.storage.dossier_records import digest

    current = prepare(lab)
    stale = lab.reopen()
    d = draft(lab)
    changed = d.review(
        "review", ["a1"], audience("a1"), dict(GAPS, rubric="New reason"), "prepare"
    )
    assert changed.row()["review_input_sha256"] != current
    for case in (
        "extra",
        "context",
        "order",
        "digest",
        "boolean",
        "origin",
        "disclosure",
    ):
        row = changed.row()
        vector = row["review_input"]
        if case == "extra":
            vector["extra"] = True
        if case == "context":
            vector["contexts"][0]["digest"] = "0" * 64
        if case == "order":
            vector["sections"].reverse()
        if case == "boolean":
            row["predecessor_ref"]["revision"] = True
        if case == "origin":
            vector["sections"][2]["items"][0]["content_digest"] = None
        if case == "disclosure":
            vector["audience"]["disclosures"][0]["allowed_fields"] = ["private_note"]
        row["review_input_sha256"] = digest(vector) if case != "digest" else "0" * 64
        with pytest.raises(ValueError):
            lab.commit_dossier(Change(encode(row)), stale, allow)
    ctx, i = revision(lab, 1)
    other = ctx.bind(
        replace(
            i, evidence_id="unrelated", transaction_id="d" * 32, request_id="unrelated"
        )
    )
    place(lab, (ctx, other))
    with pytest.raises(ValueError):
        lab.commit_dossier(changed, stale, allow)
    assert lab.review_current(scope, current, allow)
    with pytest.raises(PermissionError):
        lab.review_current(scope, current, lambda *_: False)

    def deny_item(action, raw):
        return action != "review_item"

    before = lab.reopen()
    with pytest.raises(PermissionError):
        lab.review_current(scope, current, deny_item)
    with pytest.raises(PermissionError):
        lab.commit_dossier(changed, before, deny_item)
    assert lab.reopen() == before
    file = lab.target / f"state/revisions/{before[0] - 1}.json"
    file.write_bytes(file.read_bytes() + b" ")
    with pytest.raises(ValueError):
        lab.reconstruct()


def test_interrupted_metadata_publication(lab, monkeypatch):
    import os

    proposal = draft(lab).activate()
    before = lab.reopen()
    pointer = lab.target / "state/current.json"
    original = pointer.read_bytes()
    replace_file = os.replace

    def interrupt(source, destination, **kwargs):
        if destination == "current.json":
            raise OSError("simulated metadata interruption")
        return replace_file(source, destination, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", interrupt)
        with pytest.raises(OSError, match="simulated metadata interruption"):
            lab.commit_dossier(proposal, before, allow)
    assert pointer.read_bytes() == original
    with pytest.raises(ValueError):
        lab.commit_dossier(proposal, before, allow)
    assert _inventory(lab.root / "vitrine") == lab.backup
