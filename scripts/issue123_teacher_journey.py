"""Reusable installed #123 journey, called only from the guarded synthetic probe."""
from __future__ import annotations

import io
import os
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

YEAR = "2030-2031"
STAMP = datetime(2030, 9, 1, tzinfo=UTC)
CLASS = "fictional_class"
ROWS = [
    {"student_id": "0001", "first_name": "Fictional", "last_name": "One", "period": "1"},
    {"student_id": "0002", "first_name": "Fictional", "last_name": "Two", "period": "1"},
]
ADD = ["2", "1", "A", "0003", "Fictional", "Three", "1", "DONE"]
PROFILE_KEYS = ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME")


def _inventory(root: Path) -> dict[str, str | None]:
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest() if p.is_file() else None
            for p in root.rglob("*")}


def exercise(root: Path) -> list[str]:
    """Actual public Vitrine/Home and Core menu controllers; scripted I/O only.

    Caller authenticates the package, isolated runtime and synthetic laboratory.
    Never accept an existing target. Core version is the qualified write candidate.
    """
    import sys

    assert sys.prefix != sys.base_prefix and sys.flags.isolated and sys.flags.dont_write_bytecode
    workspace = Path(os.environ["PDS_WORKSPACE_ROOT"])
    assert root.parent == workspace and workspace.is_dir() and not root.exists()
    assert version("pds-core") == "0.6.9"

    from pds_core.class_metadata import (
        create_class_metadata,
        write_class_metadata_for_class,
    )
    from pds_core.classes import load_class_roster, write_class_roster
    from pds_core.notes_service import list_notes
    from pds_core.rosters import create_roster
    from pds_core.school_years import close_school_year, open_school_year
    from pds_core.workspace import (
        ensure_workspace_root,
        get_workspace_config_path,
        save_workspace_root,
    )

    from scripts.curation_fixture_support import build_curation_fixture_workspace
    from vitrine.menu import run_menu
    from vitrine.teacher_handoff import classroom_available, notes_available

    assert classroom_available() and notes_available()
    root.mkdir()
    original = {name: os.environ.get(name) for name in ("PDS_WORKSPACE_ROOT", *PROFILE_KEYS)}
    passed: list[str] = []

    def seed(path: Path) -> None:
        ensure_workspace_root(path)
        open_school_year(path, YEAR, opened_at=STAMP)
        write_class_metadata_for_class(path, create_class_metadata(CLASS, YEAR, created_at=STAMP))
        write_class_roster(path, create_roster(CLASS, ROWS))

    def case(name: str, choices: list[str], *, change: str | None = None, expected: str = "none",
             portfolio: bool = False) -> None:
        area = root / name
        area.mkdir()
        profile = area / "profile"
        profile.mkdir()
        for key in PROFILE_KEYS:
            os.environ[key] = str(profile)
        a = (build_curation_fixture_workspace(area / "fictional").workspace
             if portfolio else area / "a")
        b = area / "b"
        if not portfolio:
            seed(a)
        seed(b)
        os.environ["PDS_WORKSPACE_ROOT"] = str(a)
        assert get_workspace_config_path().is_relative_to(profile)
        if change == "saved":
            save_workspace_root(a)
            del os.environ["PDS_WORKSPACE_ROOT"]
        before_a, before_b = _inventory(a), _inventory(b)
        witness = None
        values = iter(choices)

        def read(_prompt: str) -> str:
            nonlocal witness
            answer = next(values)
            if answer == "C":
                if change == "environment":
                    os.environ["PDS_WORKSPACE_ROOT"] = str(b)
                elif change == "saved":
                    save_workspace_root(b)
                elif change == "year":
                    close_school_year(a, closed_at=datetime(2031, 6, 1, tzinfo=UTC))
                witness = _inventory(a)
            elif answer == ":notes" and change == "nested":
                os.environ["PDS_WORKSPACE_ROOT"] = str(b)
            return answer

        output = io.StringIO()
        assert run_menu(input_fn=read, output=output, clear_fn=lambda:None, interactive=True) == 0
        transcript = output.getvalue()
        assert "\x1b[" not in transcript
        assert _inventory(b) == before_b
        after = _inventory(a)
        if expected == "add":
            assert [item.student_id for item in load_class_roster(a, CLASS).students] == ["0001", "0002", "0003"]
            assert witness is not None and after != witness and "Changes saved." in transcript
        elif expected == "refused":
            assert witness is not None and after == witness
            assert "No changes reported." in transcript and "context changed or is uncertain" in transcript
        elif expected == "notes":
            notes = list_notes(a, include_archived=True)
            assert len(notes) == 1 and notes[0].context is None and notes[0].category == "task"
            assert notes[0].text == "Fictional :notes literal task"
            assert all(after[k] == v for k,v in before_a.items() if k.startswith(("classes", "vitrine")))
            assert "Vitrine\nHome\nChanges saved." in transcript
        elif expected == "nested":
            assert after == before_a and "Workspace selection changed." in transcript
        else:
            assert after == before_a and "No changes reported." in transcript
        passed.append(name)

    try:
        case("classroom_back", ["3", "B", "Q"])
        case("classroom_add", ["3", *ADD, "C", "Q"], expected="add")
        case("classroom_cancel", ["3", *ADD, "B", "M", "Q"])
        for change in ("environment", "saved", "year"):
            case("classroom_drift_" + change, ["3", *ADD, "C", "Q"],
                 change=change, expected="refused")
        for name, route in (
            ("notes_explicit", ["7"]), ("notes_home", [":notes"]),
            ("notes_portfolios", ["1", ":notes"]), ("notes_subjects", ["2", ":notes"]),
            ("notes_profiles", ["4", ":notes"]), ("notes_inbox", ["5", ":notes"]),
            ("notes_attention", ["6", ":notes"]), ("notes_current_portfolio", ["1", "2", "1", ":notes"]),
        ):
            case(name, [*route, "1", "2", "Fictional :notes literal task", ":save", "B", "Q"],
                 expected="notes", portfolio=True)
        case("notes_nested_drift", ["1", "2", "1", ":notes", "Q"], change="nested",
             expected="nested", portfolio=True)
    finally:
        for name, value in original.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    return passed
