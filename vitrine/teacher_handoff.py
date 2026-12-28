"""Candidate adapter to the public Core teacher-experience v1 contract.

Only explicitly wired choice sites dispatch shared commands. A shared visit
never carries Vitrine student, Portfolio, evidence, draft or actor values.
"""
from __future__ import annotations

import importlib
import sys
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Iterator, TextIO
from uuid import uuid4

from pds_core.menu_navigation import QuitPDS, ReturnToMainMenu
from pds_core.school_years import get_active_school_year
from pds_core.workspace import inspect_workspace_root

_APPROVED_CLASSROOM_RELEASES = frozenset({"0.6.9"})
_CLASSROOM = frozenset({"classroom.menu.v1", "classroom.roster_edits.v1"})
_MENU_INTERACTIVE: ContextVar[bool | None] = ContextVar("vitrine_menu_interactive", default=None)
_RETURN_NOTICE: ContextVar[str | None] = ContextVar("vitrine_shared_return_notice", default=None)
_NOTES = frozenset({"terminal.notes_command.v1", "notes.records.v1", "notes.menu.v1"})


def capability_status() -> tuple[frozenset[str], str | None]:
    """Differentiate pre-contract Core from a broken or incompatible public API."""
    try:
        module = importlib.import_module("pds_core.teacher_experience")
        capabilities = module.get_teacher_experience_capabilities()
        if (module.TEACHER_EXPERIENCE_CONTRACT_VERSION == "1"
                and type(capabilities) is frozenset
                and all(type(item) is str for item in capabilities)):
            return frozenset(str(item) for item in capabilities), None
        return frozenset(), "Unsupported Core teacher-experience contract."
    except ModuleNotFoundError as error:
        if error.name == "pds_core.teacher_experience":
            return frozenset(), "This Core release predates shared teacher menus."
        return frozenset(), "Core teacher-experience import is incomplete."
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
        return frozenset(), "Core teacher-experience services are unavailable."


def _capabilities() -> frozenset[str]:
    return capability_status()[0]


def availability_notice() -> str | None:
    capabilities, reason = capability_status()
    if reason:
        return reason + " Local Workspace Settings remain available."
    if not _CLASSROOM.issubset(capabilities):
        return "Shared classroom management is unavailable; use local Workspace Settings."
    if not classroom_available():
        return "Shared classroom writes require a reviewed corrected Core release; local Workspace Settings only."
    if not _NOTES.issubset(capabilities):
        return "Notes & Tasks is unavailable with this Core build."
    return None


@contextmanager
def menu_session(interactive: bool) -> Iterator[None]:
    """One explicit scoped menu session (does not override system I/O)."""
    token = _MENU_INTERACTIVE.set(interactive)
    notice_token = _RETURN_NOTICE.set(None)
    try:
        yield
    finally:
        _MENU_INTERACTIVE.reset(token)
        _RETURN_NOTICE.reset(notice_token)


def interactive_session(output: TextIO) -> bool:
    explicit = _MENU_INTERACTIVE.get()
    if explicit is not None:
        return explicit
    try:
        return bool(sys.stdin.isatty() and output.isatty())
    except (AttributeError, OSError, ValueError):
        return False


def classroom_available() -> bool:
    try:
        return _CLASSROOM.issubset(_capabilities()) and version("pds-core") in _APPROVED_CLASSROOM_RELEASES
    except Exception:
        return False


def notes_available() -> bool:
    return _NOTES.issubset(_capabilities())


def header(output: TextIO, title: str, *, legacy: str | None = None,
           context_line: str | None = None) -> None:
    """Render fixed safe titles using Core; preserve old plain screen titles."""
    if "terminal.header.v1" in _capabilities():
        try:
            ui = importlib.import_module("pds_core.teacher_ui")
            try:
                value = ui.TeacherScreenHeader("Vitrine", title, context_line=context_line)
            except (TypeError, ValueError):
                # Never echo malformed dynamic context; retain the fixed screen.
                value = ui.TeacherScreenHeader("Vitrine", title)
            ui.print_teacher_header(value, output=output)
            return
        except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
            pass
    if legacy is not None:
        print(legacy, file=output)


def begin_screen(output: TextIO, clear_fn: Callable[[], None], title: str,
                 *, legacy: str | None = None, context_line: str | None = None) -> None:
    """Explicit screen boundary; preserve prior output on pre-contract Core."""
    clear_fn()
    header(output, title, legacy=legacy, context_line=context_line)


def is_notes_choice(choice: str, *, interactive: bool) -> bool:
    """Called at an explicitly safe menu-choice boundary only."""
    if not notes_available() or not interactive:
        return False
    try:
        parser = importlib.import_module("pds_core.teacher_commands")
        return bool(parser.parse_shared_teacher_command(
            choice, prompt_kind=parser.PromptKind.MENU_CHOICE,
            interactive=True, allow_notes=True,
        ) is parser.SharedTeacherCommand.NOTES)
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
        return False


@dataclass(frozen=True)
class Visit:
    message: str
    quit_requested: bool = False
    force_home: bool = False


def _workspace_context() -> tuple[Path, str | None]:
    status = inspect_workspace_root()
    return status.root, get_active_school_year(status.root) if status.exists and status.is_dir else None


def visit(
    *, notes: bool, interactive: bool, read_line: Callable[[], str], output: TextIO,
    expected_workspace: Path | None = None,
) -> Visit:
    feature = "Notes & Tasks" if notes else "Workspace & Classroom Management"
    if not interactive:
        return Visit(f"{feature} requires an interactive session.")
    if not (notes_available() if notes else classroom_available()):
        return Visit(f"{feature} is unavailable with this Core build.")
    try:
        context = importlib.import_module("pds_core.teacher_context")
        menus = importlib.import_module("pds_core.teacher_menus")
        before = _workspace_context()
        if expected_workspace is not None and before[0] != expected_workspace.resolve():
            return Visit("Workspace selection changed. Return to Home and reopen the Portfolio.", force_home=True)
        request = context.SharedTeacherMenuRequest(
            caller_application="Vitrine",
            return_token=uuid4().hex,
            context=context.TeacherContextHint(workspace_root=before[0] if notes else None),
        )
        scope = context.TeacherChangeScope
        allowed = ({scope.NOTES} if notes else
                   {scope.WORKSPACE, scope.SCHOOL_YEAR, scope.CLASS, scope.ROSTER, scope.STANDARDS})
        controller = menus.run_notes_tasks_menu if notes else menus.run_workspace_classroom_menu
        result = controller(request, read_line=read_line, output=output, interactive=True)
        if (not isinstance(result, context.SharedTeacherMenuResult)
                or result.return_token != request.return_token
                or not result.change_scopes.issubset(allowed)):
            raise ValueError("invalid receipt")
        # Reread the effective context even for NO_CHANGE. Any nested caller
        # deliberately unwinds to Home regardless: no cached Portfolio state.
        after = _workspace_context()
        status = context.TeacherDurability
        message = {
            status.NO_CHANGE: "No changes reported.",
            status.COMMITTED: "Changes saved.",
            status.PARTIAL: "Some changes saved; inspect Core.",
            status.INDETERMINATE: "Save status uncertain; inspect Core.",
        }[result.durability]
        exits = context.TeacherMenuExit
        outcome = {
            exits.FAILED: f"{feature} failed.",
            exits.UNAVAILABLE: f"{feature} is unavailable.",
            exits.CANCELLED: f"{feature} cancelled.",
        }.get(result.exit)
        if outcome:
            message = f"{outcome} {message}"
        changed = (before != after or result.durability in {status.PARTIAL, status.INDETERMINATE}
                   or (not notes and result.durability is not status.NO_CHANGE))
        return Visit(message + (" Workspace context changed or is uncertain." if changed else ""),
                     result.exit is context.TeacherMenuExit.QUIT,
                     changed or result.exit is context.TeacherMenuExit.MAIN_MENU)
    except (Exception, KeyboardInterrupt):
        return Visit(f"{feature} return could not be verified; inspect Core before retrying.",
                     force_home=True)


def show_return_notice(output: TextIO) -> None:
    notice = _RETURN_NOTICE.get()
    if notice is not None:
        _RETURN_NOTICE.set(None)
        print(notice, file=output)


def record_return_notice(message: str) -> None:
    _RETURN_NOTICE.set(message)


def notes_hint(output: TextIO) -> None:
    if notes_available() and _MENU_INTERACTIVE.get() is True:
        print(":notes. Notes & Tasks (returns to Vitrine Home)", file=output)


def notes_from_safe_menu(
    choice: str, *, input_fn: Callable[[str], str], output: TextIO,
    workspace_root: Path | None = None,
) -> None:
    """An explicitly wired nested choice; discard its selected context on return."""
    if not is_notes_choice(choice, interactive=_MENU_INTERACTIVE.get() is True):
        return
    result = visit(notes=True, interactive=True, read_line=lambda: input_fn(""), output=output,
                   expected_workspace=workspace_root)
    record_return_notice(result.message)
    if result.quit_requested:
        show_return_notice(output)
        raise QuitPDS
    raise ReturnToMainMenu
