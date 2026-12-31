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


@pytest.fixture
def evidence_lab(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / ".synthetic-vitrine").write_bytes(b"fictional-only")
    commit_record_batch(
        root, make_improvement_graph().portfolio_subjects, expected_state_revision=None
    )
    return DesktopLab(root, "a" * 32, _inventory(root / "vitrine"), lambda phase: True)


def permit(*args):
    return True


def revision(lab, n, payload=PDF, *, withdrawn=False, **changes):
    from hashlib import sha256

    rev, digest = lab.reopen()
    ctx = replace(
        CTX,
        predecessor_revision=n - 1 or None,
        disposition="withdrawn" if withdrawn else "active",
        **changes,
    )
    i = ctx.bind(
        replace(
            BOUND,
            revision=n,
            request_id=f"op{n}",
            transaction_id=f"{n:032x}",
            expected_state_revision=rev,
            expected_state_sha256=digest,
            byte_length=len(payload),
            sha256=sha256(payload).hexdigest(),
        )
    )
    return ctx, i


def place(lab, entry, payload=PDF, grant=permit):
    ctx, i = entry
    src = lab.root.parent / "fictional-inputs" / "paper.pdf"
    src.parent.mkdir(exist_ok=True)
    src.write_bytes(payload)
    adapter = SyntheticCustody(
        lab.root,
        src,
        i,
        ctx,
        grant,
        lambda data, media: data == payload and media == "application/pdf",
        desktop=True,
    )
    lab.append(None, ctx, adapter)
    src.unlink()


def original(lab, entry):
    return lab.root / entry[1].paths(desktop=True)["original"]


def test_correction_withdrawal_restart(lab):
    lab.upgrade()
    first = revision(lab, 1)
    place(lab, first)
    assert lab.read_current(*first, permit) == PDF
    changed = PDF + b"\n"
    second = revision(lab, 2, changed)
    place(lab, second, changed)
    assert original(lab, first).read_bytes() == PDF
    assert original(lab, first) != original(lab, second)
    restart = replace(lab, backup=dict(lab.backup))
    assert restart.read_current(*second, permit) == changed
    with pytest.raises(ValueError):
        restart.read_current(*first, permit)
    third = revision(lab, 3, changed, withdrawn=True)
    restart.withdraw(*third, permit)
    assert not original(lab, third).exists()
    assert original(lab, second).read_bytes() == changed
    assert lab.reconstruct() == (first, second, third)
    lab.audit()
    before = lab.reopen()
    for entry in (first, second, third):
        with pytest.raises(ValueError):
            lab.read_current(*entry, permit)
        receipt = lab.root / entry[1].paths(desktop=True)["receipt"]
        assert lab.retry(*entry, permit) == receipt.read_bytes()
    with pytest.raises(ValueError):
        place(lab, revision(lab, 4))
    assert lab.reopen() == before
    assert _inventory(lab.root / "vitrine") == lab.backup


@pytest.mark.parametrize(
    "case",
    [
        "gap",
        "scope",
        "binding",
        "authority",
        "bytes",
        "request",
        "transaction",
        "stale",
        "missing_receipt",
        "foreign",
        "redirect",
        "fork",
    ],
)
def test_refuse_invalid_successor(evidence_lab, case):
    lab = evidence_lab
    lab.upgrade()
    first = revision(lab, 1)
    place(lab, first)
    before = lab.reopen()
    changes = {
        "scope": dict(portfolio_subject_id="other"),
        "binding": dict(profile_binding_id="other"),
    }
    ctx, i = revision(
        lab, 3 if case == "gap" else 2, withdrawn=True, **changes.get(case, {})
    )
    if case == "fork":
        ctx, i = revision(lab, 1)
        i = replace(i, request_id="new_request", transaction_id="f" * 32)
    if case == "bytes":
        i = replace(i, sha256="a" * 64)
    if case == "request":
        i = replace(i, request_id=first[1].request_id)
    if case == "transaction":
        i = replace(i, transaction_id=first[1].transaction_id)
    if case == "stale":
        i = replace(i, expected_state_sha256="a" * 64)
    if case == "missing_receipt":
        (lab.root / first[1].paths(desktop=True)["receipt"]).unlink()
    if case == "foreign":
        (lab.target / "dossier/extra").write_bytes(b"unexpected")
    if case == "redirect":
        (lab.target / "dossier/redirect").symlink_to(lab.root)
    i = ctx.bind(i)
    with pytest.raises((ValueError, PermissionError, FileNotFoundError)):
        if case == "fork":
            place(lab, (ctx, i))
        else:
            lab.withdraw(
                ctx,
                i,
                lambda c, intent, phase: (
                    case != "authority" or phase != "commit_withdrawal"
                ),
            )
    assert lab.reopen() == before and lab.reconstruct() == (first,)
    assert original(lab, first).read_bytes() == PDF


def test_withdrawal_receipt_repair_and_denied_retry(evidence_lab):
    lab = evidence_lab
    lab.upgrade()
    first = revision(lab, 1)
    place(lab, first)
    for denied in ("preview", "read"):
        with pytest.raises(PermissionError):
            lab.read_current(*first, lambda c, i, p: p != denied)
    entry = revision(lab, 2, withdrawn=True)
    lab.withdraw(*entry, permit)
    before = lab.reopen()
    receipt = lab.root / entry[1].paths(desktop=True)["receipt"]
    raw = receipt.read_bytes()
    receipt.unlink()
    with pytest.raises(FileNotFoundError):
        lab.retry(*entry, permit)
    assert lab.recover_receipt(entry[1])
    assert lab.retry(*entry, permit) == raw
    with pytest.raises(PermissionError):
        lab.retry(*entry, lambda *_: False)
    with pytest.raises(ValueError):
        lab.retry(entry[0], replace(entry[1], sha256="b" * 64), permit)
    assert lab.reopen() == before


def test_late_denial_holds_original(evidence_lab):
    import json

    lab = evidence_lab
    lab.upgrade()
    before = lab.reopen()
    first = revision(lab, 1)
    with pytest.raises(PermissionError):
        place(lab, first, grant=lambda i, phase: phase != "commit")
    paths = first[1].paths(desktop=True)
    hold = json.loads((lab.root / paths["hold"]).read_bytes())
    assert hold["sha256"] == first[1].sha256 and hold["stage"] == "commit_denied"
    assert original(lab, first).read_bytes() == PDF
    assert lab.reopen() == before and not (lab.root / paths["receipt"]).exists()
    with pytest.raises(ValueError):
        lab.audit()
    with pytest.raises(ValueError):
        lab.read_current(*first, permit)
    with pytest.raises(ValueError):
        lab.recover_receipt(first[1])


def test_pointer_change_during_staging(evidence_lab):
    lab = evidence_lab
    lab.upgrade()
    first = revision(lab, 1)

    def race(i, phase):
        if phase == "publish":
            (lab.target / "state/current.json").write_bytes(b"changed")
        return True

    with pytest.raises(ValueError):
        place(lab, first, grant=race)
    assert not original(lab, first).exists()


def test_lock_cleanup_after_commit(evidence_lab, monkeypatch):
    from vitrine.storage.paths import write_lock_path

    lab = evidence_lab
    lab.upgrade()
    entry = revision(lab, 1)
    lock = write_lock_path(lab.root)
    unlink = Path.unlink
    saved = []

    def interrupted(path, *args, **kwargs):
        if path == lock:
            saved.append(lock.read_bytes())
            raise OSError("Simulated lock cleanup failure")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", interrupted)
        with pytest.raises(OSError, match="Simulated lock cleanup"):
            place(lab, entry)
    receipt = lab.root / entry[1].paths(desktop=True)["receipt"]
    assert receipt.is_file() and saved == [lock.read_bytes()]
    with pytest.raises(FileExistsError):
        lab.retry(*entry, permit)
    # Only this isolated test owns the interrupted writer and its exact stale lock.
    assert saved == [lock.read_bytes()]
    lock.unlink()
    assert lab.retry(*entry, permit) == receipt.read_bytes()
    assert lab.reconstruct() == (entry,)


@pytest.mark.parametrize("invalid", [None, True, 0, 2, "1"])
def test_strict_predecessor(invalid):
    with pytest.raises(ValueError):
        replace(CTX, predecessor_revision=invalid).bind(replace(BOUND, revision=2))


def test_failed_receipt_write_after_pointer(evidence_lab, monkeypatch):
    lab = evidence_lab
    lab.upgrade()
    first = revision(lab, 1)
    place(lab, first)
    second = revision(lab, 2, PDF + b"\n")

    def interrupted(self, raw):
        raise OSError("Simulated receipt failure")

    with monkeypatch.context() as patch:
        patch.setattr(SyntheticCustody, "persist_receipt", interrupted)
        with pytest.raises(OSError, match="Simulated receipt failure"):
            place(lab, second, PDF + b"\n")
    assert lab.reconstruct() == (first, second)
    before = lab.reopen()
    with pytest.raises(FileNotFoundError):
        lab.read_current(*second, permit)
    assert lab.recover_receipt(second[1])
    assert lab.reopen() == before
    assert lab.read_current(*second, permit) == PDF + b"\n"
    with pytest.raises(ValueError):
        lab.read_current(*first, permit)
