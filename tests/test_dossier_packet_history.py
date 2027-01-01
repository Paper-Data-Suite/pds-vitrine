"""Compatibility checks for synthetic local packet history."""

import sys
from dataclasses import replace
from hashlib import sha256

import pytest

from tests.test_dossier_export import YES, run
from tests.test_dossier_records import GAPS, audience, draft, make_lab, prepare, save
from tests.test_local_custody import scope
from vitrine.storage import dossier_packet as packets
from vitrine.storage import dossier_packet_v1 as v1
from vitrine.storage.dossier_records import Change, digest
from vitrine.storage.serialization import canonical_json_bytes as encode

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Desktop lab")
NEXT = "test-only-html-v2"


def future(state, target):
    plan, pages = v1.render(state, target)
    plan["renderer"] = NEXT
    for name in pages:
        pages[name] += b"\n"
        plan["inventory"][name] = dict(
            length=len(pages[name]), sha256=sha256(pages[name]).hexdigest()
        )
    plan["inventory_sha256"] = digest(plan["inventory"])
    return plan, pages


def test_upgrade_retry_and_successor(tmp_path, monkeypatch):
    lab = make_lab(tmp_path)
    prepare(lab)
    assert "Verified 1" in run(lab, *YES)
    root = lab.root / "vitrine-v2-packets"
    (first,) = root.iterdir()
    files = {p.name: p.read_bytes() for p in first.iterdir()}
    # Captured at C32, before format dispatch was introduced.
    assert (
        sha256(files["00-cover.html"]).hexdigest()
        == "c509c5c514772fc29a5cceb88c536907b9bdc81048da21fe3fa59cd7e1e2f338"
    )
    assert (
        sha256(files["01-index.html"]).hexdigest()
        == "0c9705e4fdf5bff457c849e30f0ced92d979629ecac3a09079f6043e80577763"
    )
    before = lab.reopen()
    monkeypatch.setattr(packets, "_RENDERERS", {**packets._RENDERERS, NEXT: future})
    monkeypatch.setattr(packets, "DEFAULT_RENDERER", NEXT)
    lab = replace(lab, backup=lab.backup.copy())
    assert lab.reopen() == before
    assert str(first) in run(lab, *YES)
    assert lab.reopen() == before
    assert str(first) not in run(lab, *YES, policy=lambda a, _: a != "packet_return")
    terms = audience("a1")
    terms["policy_revision"] = 2
    save(lab, draft(lab).review("review", ["a1"], terms, GAPS, "prepare"))
    assert "Verified 1" in run(lab, *YES, provider=lambda _: ("New team", terms))
    (second,) = set(root.iterdir()) - {first}
    assert (second / "00-cover.html").read_bytes() == files["00-cover.html"] + b"\n"
    assert files == {p.name: p.read_bytes() for p in first.iterdir()}
    monkeypatch.setattr(packets, "DEFAULT_RENDERER", v1.RENDERER)
    after = lab.reopen()
    assert str(second) in run(lab, *YES, provider=lambda _: ("New team", terms))
    assert lab.reopen() == after
    old, new = draft(lab).state.rows("packet_export", scope)
    assert [r["plan"]["renderer"] for r in (old, new)] == [
        "vitrine-local-html-v1",
        NEXT,
    ]
    assert new["plan"]["composition"]["predecessor_composition_revision"] == 1
    monkeypatch.setattr(packets, "_RENDERERS", {v1.RENDERER: v1.render})
    with pytest.raises(ValueError, match="Unsupported dossier packet format"):
        lab.reopen()


def test_replay_rejects_forged_inventory_and_version(tmp_path):
    lab = make_lab(tmp_path)
    prepare(lab)
    d = draft(lab)
    for version in ("unknown", None, [], v1.RENDERER):
        plan, _ = packets.render(d.state, scope)
        plan["renderer"] = version
        plan["inventory"]["00-cover.html"]["length"] += 1
        plan["inventory_sha256"] = digest(plan["inventory"])
        seal = digest(plan)
        event = Change(
            encode(
                dict(
                    **d._base("packet_export", "packet_" + seal[:32]),
                    plan=plan,
                    seal_sha256=seal,
                )
            )
        )
        with pytest.raises(ValueError):
            d.state.apply(event)
        assert not d.state.rows("packet_export", scope)
