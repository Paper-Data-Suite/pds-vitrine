import sys
from dataclasses import replace
from pathlib import Path

import pytest

from tests.runtime_fixture_factory import make_improvement_graph
from tests.storage_helpers import (
    flatten_graph,
    improvement_base_graph,
    snapshot_records,
)
from tests.test_local_custody import BOUND, CTX, PDF
from vitrine.storage.desktop_lab import DesktopLab, _inventory
from vitrine.storage.local_custody import SyntheticCustody
from vitrine.storage.store import commit_record_batch, load_current_state

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="Linux synthetic transition"
)


@pytest.fixture
def lab(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / ".synthetic-vitrine").write_bytes(b"fictional-only")
    commit_record_batch(
        root,
        flatten_graph(improvement_base_graph(make_improvement_graph())),
        expected_state_revision=None,
    )
    return DesktopLab(root, "a" * 32, _inventory(root / "vitrine"), lambda phase: True)


def test_append(lab):
    lab.upgrade()
    rev, digest = lab.reopen()
    assert rev == 2
    i = replace(BOUND, expected_state_revision=rev, expected_state_sha256=digest)
    source = lab.root.parent / "fictional-inputs" / "sample.pdf"
    source.parent.mkdir()
    source.write_bytes(PDF)
    adapter = SyntheticCustody(
        lab.root,
        source,
        i,
        CTX,
        lambda *_: True,
        lambda data, _: data == PDF,
        desktop=True,
    )
    lab.append((), CTX, adapter)
    assert lab.reopen(((CTX, i),))[0] == 3
    assert load_current_state(lab.root).state_revision == 1
    assert _inventory(lab.root / "vitrine") == lab.backup
    assert adapter.paths["receipt"].is_file()
    with pytest.raises(ValueError):
        lab.reopen()
    adapter.paths["original"].write_bytes(b"x")
    with pytest.raises(ValueError):
        lab.reopen(((CTX, i),))


@pytest.mark.parametrize("step", ["copy", "rename", "activate"])
def test_interruption(lab, step):
    with pytest.raises(ValueError):
        replace(lab, authorize=lambda phase: phase != step).upgrade()
    assert not (lab.control / "active.json").exists()
    assert _inventory(lab.root / "vitrine") == lab.backup
    if step == "activate":
        lab.resume_after_rename()
        assert lab.reopen()[0] == 2
        with pytest.raises(FileExistsError):
            lab.resume_after_rename()


@pytest.mark.parametrize(
    "case", ["target", "legacy", "pointer", "intent", "active", "record"]
)
def test_divergence(lab, case):
    lab.upgrade()
    if case == "legacy":
        commit_record_batch(
            lab.root,
            snapshot_records(make_improvement_graph()),
            expected_state_revision=1,
        )
    elif case == "target":
        lab.target.rename(lab.root / "lost")
    elif case == "record":
        (lab.target / "state/revisions/1.json").write_bytes(b"bad")
    elif case == "pointer":
        (lab.target / "state/current.json").write_bytes(
            lab.backup["state/current.json"]
        )
    else:
        (lab.control / f"{case}.json").unlink()
    with pytest.raises((ValueError, OSError)):
        lab.reopen()


def test_extra_target_file_prevents_recovery(lab):
    with pytest.raises(ValueError):
        replace(lab, authorize=lambda phase: phase != "activate").upgrade()
    (lab.target / "state/revisions/3.json").write_bytes(b"unowned")
    with pytest.raises(ValueError):
        lab.resume_after_rename()
    assert not (lab.control / "active.json").exists()


def test_existing_target_preserved(lab):
    lab.target.mkdir()
    with pytest.raises(ValueError):
        lab.upgrade()
    assert not lab.control.exists()
