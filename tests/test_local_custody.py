"""Private B5 registration participant with the actual fictional PDF."""

import base64
import json
import os
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.test_dossier_registration import DOC, INTENT
from vitrine.models.identity import ActorAttribution, ProfileRevisionRef
from vitrine.storage.local_custody import SyntheticCustody
from vitrine.storage.local_evidence import EvidenceContext
from vitrine.storage.registration import Registration
from vitrine.storage.serialization import canonical_json_bytes

fixture = Path(__file__).parents[1] / "docs/design" / DOC["fixture"].split("#")[0]
PDF = base64.b64decode(
    json.loads(fixture.read_text(encoding="utf-8"))["fixture_payload"]["base64"],
    validate=True,
)
scope = DOC["scope"]
CTX = EvidenceContext(
    portfolio_id=scope["portfolio_id"],
    portfolio_subject_id=scope["portfolio_subject_id"],
    profile_binding_id=scope["profile_binding_id"],
    profile_revision=ProfileRevisionRef(**scope["profile_revision"]),
    actor=ActorAttribution(**DOC["actor"]),
    authority_id="allow01",
    authority_revision=1,
    recorded_at=datetime(2031, 2, 1, tzinfo=timezone.utc),
    origin_kind="paper_scan",
)
BOUND = CTX.bind(INTENT)


def test_context_binding():
    body = CTX.body(BOUND)
    assert body["scope"] == scope and body["creator_assertion"] == "unknown"
    assert body["schema_version"] == "2" and body["predecessor_ref"] is None
    assert b"fictional-inputs" not in canonical_json_bytes(body)
    assert replace(CTX, portfolio_subject_id="sub02").bind(BOUND) != BOUND
    with pytest.raises(ValueError):
        CTX.bind(replace(INTENT, revision=2))


@pytest.mark.skipif(os.name != "posix", reason="POSIX synthetic backend only")
@pytest.mark.parametrize(
    "case",
    [
        "ok",
        "desktop",
        "denied",
        "media",
        "hardlink",
        "symlink",
        "parent",
        "changed",
        "replaced",
        "collision",
        "intent",
        "stage",
        "late",
        "interrupted",
        "redirect",
        "scope",
    ],
)
def test_custody(tmp_path, case):
    root = tmp_path / "workspace"
    root.mkdir()
    src = tmp_path / "fictional-inputs" / "original.pdf"
    src.parent.mkdir()
    src.write_bytes(PDF)
    if case == "hardlink":
        os.link(src, tmp_path / "other")
    if case in ("symlink", "parent"):
        item = src if case == "symlink" else src.parent
        other = item.rename(tmp_path / "other")
        item.symlink_to(other)
    desktop = case == "desktop"

    def grant(i, phase):
        return not (case == "denied" or (case == "late" and phase == "commit"))

    adapter = SyntheticCustody(
        root,
        src,
        BOUND,
        CTX,
        grant,
        lambda data, m: case != "media" and data == PDF and m == "application/pdf",
        desktop=desktop,
    )
    reg = Registration(BOUND, adapter, desktop)
    paths = adapter.paths
    if case == "redirect":
        (root / "vitrine").symlink_to(src.parent)

    def prepare():
        reg.prepare(
            root,
            1,
            INTENT.expected_state_sha256,
            [
                replace(CTX, portfolio_subject_id="sub02").body(BOUND)
                if case == "scope"
                else CTX.body(BOUND)
            ],
        )

    if case in (
        "denied",
        "media",
        "hardlink",
        "symlink",
        "parent",
        "redirect",
        "scope",
    ):
        from vitrine.storage.errors import VitrineStorageConflictError

        with pytest.raises((ValueError, OSError, VitrineStorageConflictError)):
            prepare()
        assert not paths["intent"].exists() and not paths["stage"].exists()
        return
    prepare()
    assert paths["intent"].read_bytes() == BOUND.encode()
    if case == "changed":
        src.write_bytes(b"x" * len(PDF))
    if case == "replaced":
        src.rename(tmp_path / "saved")
        src.write_bytes(PDF)
    if case == "intent":
        paths["intent"].write_bytes(b"changed")
    if case == "stage":
        paths["stage"].write_bytes(b"x" * len(PDF))
    if case == "collision":
        paths["original"].parent.mkdir(parents=True)
        paths["original"].write_bytes(b"prior")
    if case in ("changed", "replaced", "stage", "collision", "intent"):
        with pytest.raises((ValueError, FileExistsError)):
            reg.publish(root)
        if case == "collision":
            assert paths["original"].read_bytes() == b"prior"
        else:
            assert not paths["original"].exists()
        return
    reg.publish(root)
    assert paths["original"].read_bytes() == src.read_bytes() == PDF
    assert not paths["stage"].exists()
    if case == "late":
        with pytest.raises(PermissionError):
            adapter.authorize(root, BOUND, "commit")
    elif case != "interrupted":
        adapter.authorize(root, BOUND, "commit")
        reg.finish(2, "d" * 64)
        assert json.loads(paths["receipt"].read_bytes())["state_revision"] == 2
        return
    assert not paths["receipt"].exists()
