from unittest.mock import patch

import pytest

from tests.benchmark_teacher_workspace import measure, seed
from tests.test_portfolio_setup_menu import _install_profile, make_subject_workspace
from tests.test_teacher_session import LOGIN, permit
from vitrine import storage
from vitrine.portfolio_setup import setup_choices_with_revision
from vitrine.teacher_session import TeacherSession


def test_quick_actions_still_review_both_classes(tmp_path, capsys):
    measure(seed(tmp_path, 2), 2, "all", True)
    assert "PROMPTS 18 SAVED 4" in capsys.readouterr().out


def test_one_validated_pass_and_no_reuse_after_damage(tmp_path):
    root = make_subject_workspace(tmp_path)
    assert storage.records_and_revision(root) == ((), None)
    _install_profile(root)
    with patch.object(
        storage, "_load_state_records", wraps=storage._load_state_records
    ) as reads:
        choices, revision = setup_choices_with_revision(root)
        assert choices and revision and reads.call_count == 1
        session = TeacherSession(root, lambda: LOGIN, permit, clock=lambda: 100)
        assert session.setups("csp_p1", "2026-2027") == choices
        assert reads.call_count == 3
    marker = storage.store_marker_path(root)
    marker.rename(marker.with_suffix(".missing"))
    with pytest.raises(storage.VitrineStorageNotFoundError):
        session.setups("csp_p1", "2026-2027")


def test_revoked_during_setup_list(tmp_path):
    root = make_subject_workspace(tmp_path)
    _install_profile(root)
    login = LOGIN

    def decide(req):
        nonlocal login
        if req.action == "list_setup":
            login = None
        return permit(req)

    assert (
        TeacherSession(root, lambda: login, decide, clock=lambda: 100).setups(
            "csp_p1", "2026-2027"
        )
        == ()
    )
