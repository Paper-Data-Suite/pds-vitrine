from __future__ import annotations

import io
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from vitrine.menu import run_menu


def scripted_input(values: list[str]) -> Callable[[str], str]:
    iterator: Iterator[str] = iter(values)
    return lambda _prompt: next(iterator)


def test_immediate_quit_creates_no_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(tmp_path / "workspace"))
    output = io.StringIO()
    clears: list[None] = []
    result = run_menu(
        input_fn=scripted_input(["Q"]),
        output=output,
        clear_fn=lambda: clears.append(None),
    )
    assert result == 0
    assert not (tmp_path / "workspace").exists()
    assert "B. Back" not in output.getvalue()
    assert "M. Main Menu" not in output.getvalue()
    assert clears


def test_help_returns_to_main_menu() -> None:
    output = io.StringIO()
    result = run_menu(
        input_fn=scripted_input(["h", "", "q"]),
        output=output,
        clear_fn=lambda: None,
    )
    assert result == 0
    assert "Vitrine Help" in output.getvalue()


def test_workspace_submenu_back_and_main_navigation() -> None:
    output = io.StringIO()
    result = run_menu(
        input_fn=scripted_input(["3", "b", "3", "m", "q"]),
        output=output,
        clear_fn=lambda: None,
    )
    assert result == 0
    assert output.getvalue().count("Vitrine\n") >= 3



def test_workspace_confirmation_mismatch_is_explicit_and_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(workspace))
    output = io.StringIO()
    clears: list[str] = []

    result = run_menu(
        input_fn=scripted_input(
            ["3", "3", "WRONG", "create", "", "b", "q"]
        ),
        output=output,
        clear_fn=lambda: clears.append("clear"),
    )

    assert result == 0
    assert (workspace / ".pds" / "workspace.json").is_file()
    rendered = output.getvalue()
    assert "Confirmation not accepted." in rendered
    assert rendered.count("Validate / Create Workspace") == 2
    assert len(clears) >= 5


def test_eof_and_keyboard_interrupt_exit_cleanly() -> None:
    for exception in (EOFError(), KeyboardInterrupt()):

        def raising(_prompt: str, exc: BaseException = exception) -> str:
            raise exc

        assert (
            run_menu(input_fn=raising, output=io.StringIO(), clear_fn=lambda: None)
            == 0
        )


def test_cancelled_workspace_set_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    workspace = tmp_path / "workspace"
    output = io.StringIO()
    result = run_menu(
        input_fn=scripted_input(["3", "2", str(workspace), "", "b", "q"]),
        output=output,
        clear_fn=lambda: None,
    )
    assert result == 0
    assert not workspace.exists()
    assert not (tmp_path / "config").exists()


def test_confirmed_validate_creates_workspace_without_saving(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    config = tmp_path / "config"
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(workspace))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    output = io.StringIO()
    result = run_menu(
        input_fn=scripted_input(["3", "3", "create", "", "b", "q"]),
        output=output,
        clear_fn=lambda: None,
    )
    assert result == 0
    assert (workspace / ".pds" / "workspace.json").is_file()
    assert not (config / "paper-data-suite" / "config.json").exists()


@pytest.mark.parametrize("action", ["SET", "CREATE", "RESET"])
@pytest.mark.parametrize("drift", ["saved", "override", "none"])
def test_workspace_review(tmp_path, monkeypatch, action, drift):
    from pds_core.workspace import load_workspace_config, save_workspace_root

    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.delenv("PDS_WORKSPACE_ROOT", raising=False)
    initial, other, selected = (tmp_path / name for name in ("initial", "other", "selected"))
    save_workspace_root(initial)
    out = io.StringIO()
    choices = {"SET": ["2", str(selected)], "CREATE": ["3"], "RESET": ["4"]}
    keys = iter(["3", *choices[action], action, "", "Q"])

    def read(_):
        key = next(keys)
        if key == action:
            assert str(initial.resolve()) in out.getvalue()
            if drift == "saved":
                save_workspace_root(other)
            if drift == "override":
                monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(other))
        return key

    run_menu(input_fn=read, output=out, clear_fn=lambda: None, interactive=False)
    saved = load_workspace_config().workspace_root
    assert not other.exists()
    if drift != "none":
        assert "Workspace changed" in out.getvalue()
        assert saved == (other if drift == "saved" else initial).resolve()
        assert not initial.exists() and not selected.exists()
    else:
        assert saved == {"SET": selected.resolve(), "CREATE": initial.resolve(), "RESET": None}[action]
        assert initial.exists() == (action == "CREATE")
        assert selected.exists() == (action == "SET")
