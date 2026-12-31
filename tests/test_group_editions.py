import shutil
from dataclasses import replace

import pytest

from tests import test_class_editions as f
from tests.test_teacher_session import permit
from tests.test_teacher_workspace import visit
from vitrine import group_editions as group

DEPS = replace(
    f.default_workflow_dependencies(), snapshot_build_authority_gate=f.SnapshotGate()
)
START = ("all", "1", "7")
BUILD = (*START, "all", "BUILD EDITIONS", "q")


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    root = f.make_subject_workspace(tmp_path_factory.mktemp("editions"))
    f.setup_classroom(root)
    ref = f.ClassQualifiedStudentRef(
        class_id="csp_p1", school_year=f.YEAR, student_id="00107"
    )
    subject = f.create_portfolio_subject(
        root,
        ref,
        context=f.teacher_context(),
        expected_state_revision=f.observe_state_revision(root),
    ).subject_ids[0]
    records = f.load_current_records(root)

    def old(cls):
        return next(
            x
            for x in records
            if isinstance(x, cls) and x.portfolio_id == "portfolio_00107"
        )

    ids = dict(portfolio_id="portfolio_second")
    p = replace(old(f.Portfolio), **ids, portfolio_subject_id=subject)
    b = replace(
        old(f.PortfolioProfileBinding), **ids, profile_binding_id="binding_second"
    )
    r = replace(
        old(f.PortfolioReflection),
        **ids,
        portfolio_subject_id=subject,
        reflection_id="reflection_second",
        profile_binding_id=b.profile_binding_id,
    )
    f.commit_record_batch(
        root, (p, b, r), expected_state_revision=f.observe_state_revision(root)
    )
    f.freeze(root, p.portfolio_id)
    return root


@pytest.fixture
def root(template, tmp_path):
    return shutil.copytree(template, tmp_path / "workspace")


def test_build_and_resume(root, monkeypatch):
    execute = group.execute_prepared_current_portfolio_build
    calls = []

    def interrupted(path, plan, **kw):
        calls.append(plan.portfolio_id)
        if len(calls) == 2:
            raise OSError
        return execute(path, plan, **kw)

    with monkeypatch.context() as scope:
        scope.setattr(group, "execute_prepared_current_portfolio_build", interrupted)
        log, _ = visit(root, *BUILD, dependencies=DEPS)
        assert "1 verified · 2 still" in log, log
    log, _ = visit(root, *START, "all", "d", "BUILD EDITIONS", "q", dependencies=DEPS)
    assert "2 verified · 0 still" in log, log
    assert "Hide details" in log
    before = f.observe_state_revision(root)
    log, _ = visit(root, *START, "q", dependencies=DEPS)
    assert "No new editions" in log, log
    assert f.observe_state_revision(root) == before


def test_cancel_and_gate(root):
    before = f.observe_state_revision(root)
    log, _ = visit(root, *START, "q")
    assert "permissions" in log, log
    visit(root, *START, "all", "", "q", dependencies=DEPS)

    def deny(req):
        if req.action == "build_edition" and req.course == "english10_p2":
            return replace(permit(req), allowed=False)
        return permit(req)

    log, _ = visit(
        root, *START, "all", "BUILD EDITIONS", "", "q", decide=deny, dependencies=DEPS
    )
    assert "No changes saved" in log, log
    assert f.observe_state_revision(root) == before


def test_updates_only(root):
    targets = []

    def track(req):
        if req.action == "build_edition":
            targets.append(req.edit.portfolio)
            assert req.edit.content_sha256 and req.edit.section == "student_review"
        return permit(req)

    log, _ = visit(
        root, *START, "1", "BUILD EDITIONS", "q", dependencies=DEPS, decide=track
    )
    assert "1 verified · 0 still" in log, log
    (pid,) = set(targets)
    original = next(
        x
        for x in f.load_current_records(root)
        if isinstance(x, f.PortfolioReflection) and x.portfolio_id == pid
    )
    f.commit_record_batch(
        root,
        (
            replace(
                original,
                reflection_revision=2,
                predecessor_reflection_revision=1,
                content="New reflection.",
                created_at=f.LATER,
            ),
        ),
        expected_state_revision=f.observe_state_revision(root),
    )
    f.freeze(root, pid)
    targets.clear()
    log, _ = visit(
        root, *START, "u", "BUILD EDITIONS", "q", dependencies=DEPS, decide=track
    )
    assert "Ready to build" in log and "Ready to update" in log, log
    assert "edition 2 verified" in log
    assert set(targets) == {pid}


def test_denied_previews_and_stale_roster(root, monkeypatch):
    before = f.observe_state_revision(root)

    def hide(req):
        if req.action == "preview_edition":
            return replace(permit(req), allowed=False)
        return permit(req)

    log, _ = visit(root, *START, "q", dependencies=DEPS, decide=hide)
    assert "Completed Portfolio Acceptance" not in log and "No new editions" in log

    def stale(req):
        if req.action == "build_edition":
            monkeypatch.setattr("vitrine.group_evidence.same_roster", lambda *a: False)
        return permit(req)

    log, _ = visit(
        root, *START, "all", "BUILD EDITIONS", "", "q", decide=stale, dependencies=DEPS
    )
    assert "No changes saved" in log
    assert f.observe_state_revision(root) == before


PACK = ("all", "1", "8")


@pytest.fixture(scope="module")
def completed(template, tmp_path_factory):
    root = shutil.copytree(template, tmp_path_factory.mktemp("copies") / "workspace")
    log, _ = visit(root, *BUILD, dependencies=DEPS)
    assert "3 verified" in log, log
    return root


@pytest.fixture
def copies(completed, tmp_path):
    folder = tmp_path / "private"
    folder.mkdir(mode=0o700)
    return shutil.copytree(completed, tmp_path / "workspace"), folder


def test_packet(copies):
    from zipfile import ZipFile

    from vitrine.models import PortfolioPresentationArtifact

    root, folder = copies
    before = f.load_current_records(root)
    log, _ = visit(
        root, *PACK, "all", "d", "PREPARE PACKETS", "q", packet_directory=folder
    )
    assert "3 copies verified" in log and "Copy-001.pdf" in log, log
    (path,) = folder.iterdir()
    with ZipFile(path) as archive:
        assert archive.namelist() == [
            "Class-01/Copy-001.pdf",
            "Class-02/Copy-001.pdf",
            "Class-02/Copy-002.pdf",
        ]
        pdfs = {
            i.portfolio_id: (
                root / "vitrine" / i.printable_pdf_relative_path
            ).read_bytes()
            for i in before
            if isinstance(i, PortfolioPresentationArtifact)
        }
        assert [archive.read(p) for p in archive.namelist()] == [
            pdfs[k] for k in ("portfolio_second", "portfolio_00107", "portfolio_00421")
        ]
    assert f.load_current_records(root) == before


def test_packet_no_access(copies):
    root, folder = copies
    log, _ = visit(root, *PACK, "q")
    assert "private print folder" in log

    def hide(req):
        if req.action == "preview_packet":
            return replace(permit(req), allowed=False)
        return permit(req)

    log, _ = visit(root, *PACK, "q", packet_directory=folder, decide=hide)
    assert (
        "Access unavailable" in log
        and "No verified copies" in log
        and "edition 1" not in log
    )
    assert not list(folder.iterdir())


def test_packet_revoked(copies):
    root, folder = copies
    events = []

    def revoke(req):
        if req.action == "prepare_packet":
            events.append(req.edit)
            assert req.edit.destination == folder and req.edit.edition == 1
            if len(events) == 2:
                return replace(permit(req), allowed=False)
        return permit(req)

    log, _ = visit(
        root, *PACK, "1", "PREPARE PACKETS", "q", packet_directory=folder, decide=revoke
    )
    assert "Packet preparation stopped" in log, log
    assert len(events) == 2 and not list(folder.iterdir())


def test_packet_corrupt_copy(copies):
    from vitrine.models import PortfolioPresentationArtifact

    root, folder = copies
    bad = next(
        x
        for x in f.load_current_records(root)
        if isinstance(x, PortfolioPresentationArtifact)
        and x.portfolio_id == "portfolio_second"
    )
    (root / "vitrine" / bad.printable_pdf_relative_path).write_bytes(b"broken")
    log, _ = visit(root, *PACK, "", "q", packet_directory=folder)
    assert "Check portfolio individually" in log and "3. english10_p2" not in log, log
    assert not list(folder.iterdir())


def test_packet_reject_workspace_and_redirect(tmp_path):
    from vitrine.group_packets import _folder

    root = tmp_path / "workspace"
    root.mkdir(mode=0o700)
    with pytest.raises(ValueError):
        _folder(root, root)
    link = tmp_path / "redirect"
    try:
        link.symlink_to(root, target_is_directory=True)
    except OSError:
        pytest.skip("Directory links unavailable")
    with pytest.raises(ValueError):
        _folder(root, link)
