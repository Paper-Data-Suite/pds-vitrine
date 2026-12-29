"""Synthetic B5 storage primitives, without activating a workspace."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from vitrine.storage.dossier import Recovery, RegistrationIntent, inspect_registration
from vitrine.storage.errors import VitrineStorageValidationError

DOC = json.loads(
    (Path(__file__).parents[1] / "docs/design/dossier-b1-examples.json").read_text(
        encoding="utf-8"
    )
)
LOCAL = DOC["items"][3]
INTENT = RegistrationIntent(
    transaction_id="a" * 32,
    request_id="request01",
    evidence_id="local01",
    revision=1,
    expected_state_revision=1,
    expected_state_sha256="b" * 64,
    registration_sha256="c" * 64,
    media_type="application/pdf",
    byte_length=LOCAL["length"],
    sha256=LOCAL["sha256"],
)
GOOD = (INTENT.byte_length, INTENT.sha256)
OLD = (1, "b" * 64)
NEW = (2, "d" * 64)


def test_canonical():
    assert RegistrationIntent.decode(INTENT.encode()) == INTENT
    assert INTENT.custody_token == LOCAL["custody_token"]
    assert replace(INTENT, revision=2).custody_token != INTENT.custody_token
    assert replace(INTENT, evidence_id="local02").custody_token != INTENT.custody_token
    for desktop, base in [(True, "vitrine-v2"), (False, "vitrine")]:
        paths = INTENT.paths(desktop=desktop)
        assert len(set(paths.values())) == 5
        assert all(p.parts[:2] == (base, "dossier") for p in paths.values())
        assert (
            str(paths["original"])
            == f"{base}/dossier/objects/{INTENT.custody_token}/original"
        )
    replace(INTENT, byte_length=32 * 1024 * 1024)


@pytest.mark.parametrize(
    "change",
    [
        dict(revision=True),
        dict(expected_state_revision=0),
        dict(sha256="A" * 64),
        dict(byte_length=0),
        dict(byte_length=32 * 1024 * 1024 + 1),
        dict(media_type="text/html"),
        dict(transaction_id="../x"),
    ],
)
def test_reject(change):
    with pytest.raises(VitrineStorageValidationError):
        replace(INTENT, **change)


@pytest.mark.parametrize(
    "bad",
    [
        INTENT.encode() + b" ",
        b"[]",
        b"\xff",
        b'{"revision":1,' + INTENT.encode()[1:],
        INTENT.encode().replace(b'"2"', b'"1"'),
        b'{"extra":0,' + INTENT.encode()[1:],
    ],
)
def test_strict(bad):
    with pytest.raises(VitrineStorageValidationError):
        RegistrationIntent.decode(bad)


@pytest.mark.parametrize(
    "state,record,receipt,observed,result",
    [
        (OLD, None, None, None, Recovery.REVALIDATE),
        (NEW, None, None, None, Recovery.CONFLICT),
        (OLD, None, INTENT, None, Recovery.CONFLICT),
        (OLD, None, None, GOOD, Recovery.QUARANTINE),
        (NEW, INTENT, None, GOOD, Recovery.RECONCILE),
        (NEW, INTENT, INTENT, GOOD, Recovery.VERIFIED),
        (NEW, INTENT, INTENT, None, Recovery.REPAIR),
        (NEW, INTENT, INTENT, (1, INTENT.sha256), Recovery.REPAIR),
        (NEW, INTENT, INTENT, (INTENT.byte_length, "e" * 64), Recovery.REPAIR),
        (
            NEW,
            INTENT,
            replace(INTENT, registration_sha256="e" * 64),
            GOOD,
            Recovery.CONFLICT,
        ),
        (NEW, replace(INTENT, revision=2), INTENT, GOOD, Recovery.CONFLICT),
    ],
)
def test_recovery(state, record, receipt, observed, result):
    assert (
        inspect_registration(
            INTENT,
            current_state=state,
            reachable=record,
            receipt=receipt,
            observed=observed,
        )
        == result
    )
