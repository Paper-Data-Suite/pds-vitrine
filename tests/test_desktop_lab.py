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
    assert lab.reconstruct() == ((CTX, i),)
    assert load_current_state(lab.root).state_revision == 1
    assert _inventory(lab.root / "vitrine") == lab.backup
    assert adapter.paths["receipt"].is_file()
    assert lab.reopen()[0] == 3
    with pytest.raises(ValueError):
        lab.reopen(())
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


def test_snapshot_migration(tmp_path):
    from tests.test_snapshot_bounded_custody_issue111 import _seal_distribution_fixture
    from vitrine.snapshot_distribution import create_snapshot_directory_export

    setup, plan, sealed = _seal_distribution_fixture(tmp_path)
    root = setup.workspace
    export = create_snapshot_directory_export(
        root,
        snapshot_series_id=sealed.edition.snapshot_series_id,
        edition_number=sealed.edition.edition_number,
        export_plan_id=plan.export_plans[0].export_plan_id,
        expected_state_revision=setup.state_revision,
    )
    (root / ".synthetic-vitrine").write_bytes(b"fictional-only")
    backup = _inventory(root / "vitrine")
    lab = DesktopLab(root, "a" * 32, backup, lambda phase: True)
    lab.upgrade()
    assert lab.reconstruct() == ()
    for folder in (sealed.edition_path, export.export_path):
        files = [f for f in folder.rglob("*") if f.is_file()]
        assert files
        for file in files:
            assert (
                lab.target / file.relative_to(root / "vitrine")
            ).read_bytes() == file.read_bytes()
    foreign = lab.target / "snapshots" / "extra"
    foreign.write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        lab.reconstruct()


def test_restart_and_tamper(lab):
    lab.upgrade()
    source = lab.root.parent / "fictional-inputs" / "sample.pdf"
    source.parent.mkdir()
    source.write_bytes(PDF)
    expected = []
    for n in (1, 2):
        revision, digest = lab.reopen()
        intent = CTX.bind(
            replace(
                BOUND,
                transaction_id=str(n) * 32,
                evidence_id=f"doc{n}",
                request_id=f"request{n}",
                expected_state_revision=revision,
                expected_state_sha256=digest,
            )
        )
        adapter = SyntheticCustody(
            lab.root,
            source,
            intent,
            CTX,
            lambda *_: True,
            lambda data, _: data == PDF,
            desktop=True,
        )
        lab.append(None, CTX, adapter)
        expected.append((CTX, intent))
    source.unlink()
    restarted = replace(lab, backup=dict(lab.backup))
    assert restarted.reconstruct() == tuple(expected)
    for path in (
        lab.target / "state/revisions/3.json",
        adapter.paths["intent"],
        adapter.paths["original"],
    ):
        before = path.read_bytes()
        path.write_bytes(before + b" ")
        with pytest.raises(ValueError):
            restarted.reconstruct()
        path.write_bytes(before)
    (lab.target / "state/revisions/5.json").write_bytes(b"uncommitted")
    with pytest.raises(ValueError):
        restarted.reopen()


def test_route_and_recover_lost_receipt(lab):
    assert lab.route() == lab.root / "vitrine"
    lab.upgrade()
    assert lab.route() == lab.target
    rev, digest = lab.reopen()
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
    lab.append(None, CTX, adapter)
    old = lab.reopen()
    path = adapter.paths["receipt"]
    saved = path.read_bytes()
    path.unlink()
    source.unlink()
    with pytest.raises(ValueError):
        replace(lab, authorize=lambda phase: phase != "repair_receipt").recover_receipt(
            i
        )
    with pytest.raises(ValueError):
        lab.recover_receipt(replace(i, request_id="wrong"))
    assert not path.exists()
    assert lab.recover_receipt(i)
    assert not lab.recover_receipt(i)
    assert path.read_bytes() == saved and lab.reopen() == old
    path.write_bytes(b"conflicting")
    with pytest.raises(ValueError):
        lab.recover_receipt(i)
    assert path.read_bytes() == b"conflicting"
    (lab.control / "active.json").unlink()
    with pytest.raises(FileNotFoundError):
        lab.route()


def test_no_legacy_fallback_from_staging(lab):
    (lab.root / ("vitrine-v2-stage-" + "b" * 32)).mkdir()
    with pytest.raises(ValueError):
        lab.route()
