"""Issue #123 synthetic Core handoff, guard and teacher menu acceptance."""
import io
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pds_core.class_metadata import (
    create_class_metadata,
    write_class_metadata_for_class,
)
from pds_core.classes import load_class_roster, write_class_roster
from pds_core.rosters import create_roster
from pds_core.school_years import close_school_year, open_school_year
from pds_core.workspace import ensure_workspace_root, save_workspace_root

from scripts.curation_fixture_support import build_curation_fixture_workspace
from vitrine import teacher_handoff
from vitrine.menu import run_menu


@pytest.mark.skipif(not teacher_handoff.classroom_available(), reason="reviewed Core required")
def test_actual_core_back_routes_from_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = ensure_workspace_root(tmp_path / "workspace", create=True)
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(root))
    for keys, label in [(("3", "B", "Q"), "Workspace & Classroom Management"),
                        (("7", "B", "Q"), "Notes & Tasks"),
                        ((":notes", "B", "Q"), "Notes & Tasks")]:
        before = {p.relative_to(root).as_posix():p.read_bytes()
                  for p in root.rglob("*") if p.is_file()}
        values = iter(keys)
        output = io.StringIO()
        assert run_menu(input_fn=lambda _: next(values), output=output,
                        clear_fn=lambda: None, interactive=True) == 0
        assert label in output.getvalue()
        assert "No changes reported." in output.getvalue()
        assert {p.relative_to(root).as_posix():p.read_bytes()
                for p in root.rglob("*") if p.is_file()} == before
        assert "\x1b[" not in output.getvalue()
        assert os.environ["PDS_WORKSPACE_ROOT"] == str(root)


YEAR = "2030-2031"
STAMP = datetime(2030, 9, 1, tzinfo=UTC)
CLASS = "fictional_class"
ROWS = [
    {"student_id": "0001", "first_name": "Fictional", "last_name": "One", "period": "1"},
    {"student_id": "0002", "first_name": "Fictional", "last_name": "Two", "period": "1"},
]
ADD = ["2", "1", "A", "0003", "Fictional", "Three", "1", "DONE"]


def _seed(root: Path) -> None:
    ensure_workspace_root(root)
    open_school_year(root, YEAR, opened_at=STAMP)
    write_class_metadata_for_class(root, create_class_metadata(CLASS, YEAR, created_at=STAMP))
    write_class_roster(root, create_roster(CLASS, ROWS))


def _snapshot(root: Path) -> dict[str, bytes | None]:
    return {str(p.relative_to(root)): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")}


@pytest.mark.skipif(not teacher_handoff.classroom_available(), reason="reviewed Core required")
@pytest.mark.parametrize("case", ["commit", "cancel", "drift_environment", "drift_saved", "drift_year"])
def test_real_classroom_home_handoff(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str):
    a, b = tmp_path / "a", tmp_path / "b"
    _seed(a)
    _seed(b)
    profile = tmp_path / "profile"
    profile.mkdir()
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(profile))
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(a))
    if case == "drift_saved":
        save_workspace_root(a)
        monkeypatch.delenv("PDS_WORKSPACE_ROOT")
    before_a, before_b = _snapshot(a), _snapshot(b)
    keys = iter(["3", *ADD, *(["B", "M"] if case == "cancel" else ["C"]), "Q"])
    witness = None

    def read(_prompt: str) -> str:
        nonlocal witness
        value = next(keys)
        if value == "C":
            if case == "drift_environment":
                monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(b))
            elif case == "drift_saved":
                save_workspace_root(b)
            elif case == "drift_year":
                close_school_year(a, closed_at=datetime(2031, 6, 1, tzinfo=UTC))
            witness = _snapshot(a)
        return value

    out = io.StringIO()
    assert run_menu(input_fn=read, output=out, clear_fn=lambda: None, interactive=True) == 0
    assert _snapshot(b) == before_b
    if case == "commit":
        assert [r.student_id for r in load_class_roster(a, CLASS).students] == ["0001", "0002", "0003"]
        assert "Changes saved." in out.getvalue()
    elif case == "cancel":
        assert _snapshot(a) == before_a
        assert "No changes reported." in out.getvalue()
    else:
        assert witness is not None and _snapshot(a) == witness
        assert [r.student_id for r in load_class_roster(a, CLASS).students] == ["0001", "0002"]
        assert "No changes reported." in out.getvalue()
        assert "Workspace context changed or is uncertain." in out.getvalue()


@pytest.mark.skipif(not teacher_handoff.notes_available(), reason="Notes capability required")
@pytest.mark.parametrize("route", [
    ["7"], [":notes"], ["1", ":notes"], ["2", ":notes"],
    ["4", ":notes"], ["5", ":notes"], ["6", ":notes"],
    ["1", "2", "1", ":notes"],
])
def test_real_unscoped_notes_home_and_nested(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                            route: list[str]) -> None:
    from pds_core.notes_service import list_notes

    first = build_curation_fixture_workspace(tmp_path / "case")
    other = tmp_path / "other"
    _seed(other)
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(first.workspace))
    initial, other_before = _snapshot(first.workspace), _snapshot(other)
    keys = iter([*route, "1", "2", "Fictional :notes literal task", ":save", "B", "Q"])
    out = io.StringIO()
    assert run_menu(input_fn=lambda _: next(keys), output=out, clear_fn=lambda:None,
                    interactive=True) == 0
    notes = list_notes(first.workspace, include_archived=True)
    assert len(notes) == 1 and notes[0].text == "Fictional :notes literal task"
    assert notes[0].category == "task" and notes[0].context is None
    assert _snapshot(other) == other_before
    after = _snapshot(first.workspace)
    assert all(after[p] == v for p,v in initial.items() if p.startswith(("classes", "vitrine")))
    assert "Vitrine\nHome\nChanges saved." in out.getvalue()


@pytest.mark.skipif(not teacher_handoff.notes_available(), reason="Notes capability required")
def test_nested_notes_rejects_changed_workspace_before_dispatch(tmp_path: Path, monkeypatch):
    first = build_curation_fixture_workspace(tmp_path / "case")
    second = tmp_path / "other"
    _seed(second)
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(first.workspace))
    initial, other = _snapshot(first.workspace), _snapshot(second)
    choices = iter(["1", "2", "1", ":notes", "Q"])
    out = io.StringIO()

    def read(_prompt):
        v = next(choices)
        if v == ":notes":
            monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(second))
        return v

    assert run_menu(input_fn=read, output=out, clear_fn=lambda:None, interactive=True) == 0
    assert "Workspace selection changed." in out.getvalue()
    assert _snapshot(first.workspace) == initial and _snapshot(second) == other


def test_missing_capabilities_and_classroom_release_guard(tmp_path: Path, monkeypatch):
    # Feature tokens alone cannot qualify a Core write surface.
    monkeypatch.setattr(teacher_handoff, "version", lambda _: "0.6.8")
    monkeypatch.setattr(teacher_handoff, "capability_status", lambda: (
        frozenset({"classroom.menu.v1","classroom.roster_edits.v1",
                   "terminal.notes_command.v1","notes.records.v1","notes.menu.v1"}), None))
    assert not teacher_handoff.classroom_available()
    assert teacher_handoff.notes_available()
    assert "reviewed corrected Core release" in teacher_handoff.availability_notice()
    monkeypatch.setattr(teacher_handoff, "capability_status", lambda: (frozenset(), "Unavailable."))
    assert not teacher_handoff.classroom_available()
    assert not teacher_handoff.notes_available()
    assert not teacher_handoff.is_notes_choice(":notes", interactive=True)


def test_no_notes_in_confirmation_or_data_entry(tmp_path: Path, monkeypatch):
    from vitrine.menu_interactions import confirm_exact_phrase
    before = tmp_path / "not-created"
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(before))
    called = []
    monkeypatch.setattr(teacher_handoff, "visit", lambda **kw: called.append(kw))
    values = iter([":notes", "B"])
    with teacher_handoff.menu_session(True):
        assert not confirm_exact_phrase(expected_phrase="CREATE", input_fn=lambda _:next(values),
            output=io.StringIO(), clear_fn=lambda:None, render_review=lambda:None)
    assert not called and not before.exists()


@pytest.mark.skipif("terminal.header.v1" not in teacher_handoff._capabilities(), reason="Core header required")
def test_header_plain_when_no_color(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    class Tty(io.StringIO):
        def isatty(self):
            return True
    out = Tty()
    teacher_handoff.header(out, "Portfolio Overview")
    assert out.getvalue() == "Vitrine\nPortfolio Overview\n" and "\x1b[" not in out.getvalue()


def test_actual_installed_core_gate_and_legacy_home(tmp_path: Path, monkeypatch):
    from importlib.metadata import version
    core_version = version("pds-core")
    root = ensure_workspace_root(tmp_path / "workspace")
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(root))
    before = _snapshot(root)
    out = io.StringIO()
    if core_version == "0.6.9":
        assert teacher_handoff.classroom_available()
        assert teacher_handoff.notes_available()
        choices = ["3", "B", "Q"]
        expected = "PDS Core\nWorkspace & Classroom Management"
    elif core_version in {"0.6.7", "0.6.8"}:
        assert not teacher_handoff.classroom_available()
        assert teacher_handoff.notes_available()
        choices = ["3", "B", "Q"]
        expected = "3. Workspace Settings"
    else:
        assert core_version == "0.6.6"
        assert not teacher_handoff.classroom_available()
        assert not teacher_handoff.notes_available()
        assert "predates" in teacher_handoff.capability_status()[1]
        choices = ["3", "B", "Q"]
        expected = "3. Workspace Settings"
    values = iter(choices)
    assert run_menu(input_fn=lambda _: next(values), output=out, clear_fn=lambda:None,
                    interactive=True) == 0
    assert expected in out.getvalue()
    if core_version != "0.6.9":
        assert "PDS Core\nWorkspace & Classroom Management" not in out.getvalue()
    assert _snapshot(root) == before


def test_every_existing_explicit_screen_boundary_uses_shared_header():
    import ast

    import vitrine

    root = Path(vitrine.__file__).resolve().parent
    count = 0
    for path in sorted(root.glob("*menu*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = ast.unparse(node.func)
            if name == "teacher_handoff.begin_screen":
                count += 1
            elif name == "clear_fn":
                # The only direct legacy-style clear is the Home boundary,
                # immediately followed by the same shared header renderer.
                assert path.name == "menu.py"
                assert any(isinstance(x, ast.Call) and ast.unparse(x.func) == "teacher_handoff.header"
                           and x.lineno == node.lineno + 1 for x in ast.walk(tree))
    assert count >= 179


@pytest.mark.skipif(not teacher_handoff.notes_available(), reason="Notes required")
@pytest.mark.parametrize(("exit_name", "durability", "expected"), [
    ("FAILED", "NO_CHANGE", "Notes & Tasks failed."),
    ("UNAVAILABLE", "NO_CHANGE", "Notes & Tasks is unavailable."),
    ("CANCELLED", "NO_CHANGE", "Notes & Tasks cancelled."),
    ("QUIT", "PARTIAL", "Some changes saved"),
    ("QUIT", "INDETERMINATE", "Save status uncertain"),
])
def test_notes_receipt_survives_redraw_or_quit(tmp_path, monkeypatch, exit_name, durability, expected):
    from pds_core import teacher_context as ctx
    from pds_core import teacher_menus

    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(tmp_path))
    def controller(request, **_kwargs):
        return ctx.SharedTeacherMenuResult(
            request.return_token, ctx.TeacherMenuExit[exit_name], ctx.TeacherDurability[durability],
            frozenset() if durability == "NO_CHANGE" else frozenset({ctx.TeacherChangeScope.NOTES}),
            "Private untrusted details",
        )
    monkeypatch.setattr(teacher_menus, "run_notes_tasks_menu", controller)
    keys = iter(["7", "Q"])
    out = io.StringIO()
    run_menu(input_fn=lambda _: next(keys), output=out, interactive=True,
             clear_fn=lambda: (out.seek(0), out.truncate()))
    assert expected in out.getvalue()
    assert "Private untrusted details" not in out.getvalue()
