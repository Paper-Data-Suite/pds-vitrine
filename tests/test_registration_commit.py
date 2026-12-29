"""Exercise real writer boundaries with a synthetic batch standing in for v2."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from tests.runtime_fixture_factory import make_improvement_graph
from tests.storage_helpers import (
    flatten_graph,
    improvement_base_graph,
    snapshot_records,
)
from vitrine.storage import store
from vitrine.storage.dossier import RegistrationIntent
from vitrine.storage.errors import (
    VitrineStorageConflictError,
    VitrineStoragePartialSuccessError,
)
from vitrine.storage.registration import Registration
from vitrine.storage.serialization import canonical_json_bytes


class Lab:
    def __init__(self, root: Path, intent: RegistrationIntent):
        self.root = root
        self.paths = {k: root / v for k, v in intent.paths(desktop=False).items()}
        self.stop = ""
        self.calls: list[str] = []
        for p in self.paths.values():
            p.parent.mkdir(parents=True, exist_ok=True)
        self.paths["stage"].write_bytes(b"fictional")

    def authorize(self, root: Path, intent: RegistrationIntent, phase: str) -> None:
        assert root == self.root and store.write_lock_path(root).exists()
        self.calls.append(phase)
        if phase == self.stop:
            raise PermissionError

    def persist_intent(self, raw: bytes) -> None:
        with self.paths["intent"].open("xb") as f:
            f.write(raw)

    def publish_staged_no_replace(self) -> None:
        os.link(self.paths["stage"], self.paths["original"])
        self.paths["stage"].unlink()

    def read_original(self, limit: int) -> bytes:
        return self.paths["original"].read_bytes()[:limit]

    def persist_receipt(self, raw: bytes) -> None:
        assert store.write_lock_path(self.root).exists()
        if self.stop == "receipt":
            raise OSError
        with self.paths["receipt"].open("xb") as f:
            f.write(raw)


@pytest.mark.parametrize(
    "stop",
    [
        "",
        "prepare",
        "publish",
        "commit",
        "receipt",
        "collision",
        "corrupt",
        "digest",
        "batch",
    ],
)
def test_single_writer(tmp_path: Path, stop: str) -> None:
    graph = make_improvement_graph()
    first = store.commit_record_batch(
        tmp_path,
        flatten_graph(improvement_base_graph(graph)),
        expected_state_revision=None,
    )
    records = tuple(snapshot_records(graph))
    bodies = [
        store.record_to_dict(r) for r in sorted(records, key=store.key_for_record)
    ]
    i = RegistrationIntent(
        transaction_id="a" * 32,
        request_id="req01",
        evidence_id="local01",
        revision=1,
        expected_state_revision=1,
        expected_state_sha256=first.state_sha256,
        registration_sha256=hashlib.sha256(canonical_json_bytes(bodies)).hexdigest(),
        media_type="application/pdf",
        byte_length=9,
        sha256=hashlib.sha256(b"fictional").hexdigest(),
    )
    lab = Lab(tmp_path, i)
    lab.stop = stop
    if stop == "collision":
        lab.paths["original"].write_bytes(b"prior")
    if stop == "corrupt":
        lab.paths["stage"].write_bytes(b"fictionaL")
    if stop == "digest":
        i = replace(i, expected_state_sha256="0" * 64)
    if stop == "batch":
        i = replace(i, registration_sha256="0" * 64)

    def run() -> None:
        store._commit_record_batch(
            tmp_path,
            records,
            expected_state_revision=1,
            registration=Registration(i, lab, False),
        )

    if stop in ("digest", "batch"):
        with pytest.raises(VitrineStorageConflictError):
            run()
        assert lab.calls == []
    elif stop == "prepare":
        with pytest.raises(PermissionError):
            run()
    elif stop:
        with pytest.raises(VitrineStoragePartialSuccessError) as caught:
            run()
        assert caught.value.pointer_published == (stop == "receipt")
    else:
        run()
        assert lab.calls == ["prepare", "publish", "commit"]
        receipt = json.loads(lab.paths["receipt"].read_bytes())
        assert (
            receipt["state_sha256"] == store.load_current_state(tmp_path).state_sha256
        )
        assert receipt["intent_sha256"] == hashlib.sha256(i.encode()).hexdigest()
    assert not store.write_lock_path(tmp_path).exists()
    assert store.load_current_state(tmp_path).state_revision == (
        2 if stop in ("", "receipt") else 1
    )
    assert lab.paths["receipt"].exists() == (not stop)
    assert lab.paths["intent"].exists() == (stop not in ("prepare", "digest", "batch"))
    if stop == "collision":
        assert lab.paths["original"].read_bytes() == b"prior"
    if stop in ("", "receipt"):
        with pytest.raises(VitrineStorageConflictError):
            run()
