"""Minimal low-density teacher-facing menu for the Vitrine package baseline."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TextIO

from pds_core.menu_navigation import (
    NavigationChoice,
    QuitPDS,
    ReturnToMainMenu,
    parse_navigation_choice,
)
from pds_core.workspace import WorkspaceRootError

from vitrine import teacher_handoff
from vitrine.attention_menu import run_attention_menu
from vitrine.candidate_inbox_menu import run_candidate_inbox_menu
from vitrine.menu_interactions import ReviewRenderer, confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.portfolio_menu import run_portfolio_menu
from vitrine.profile_menu import run_profile_menu
from vitrine.subject_menu import run_subject_menu
from vitrine.teacher_session import TeacherSession
from vitrine.teacher_workspace import run_workspace
from vitrine.workflow_context import (
    VitrineWorkflowDependencies,
    default_workflow_dependencies,
)
from vitrine.workspace import (
    WorkspaceReview,
    show_workspace,
)


def clear_screen() -> None:
    """Clear the active terminal using the platform's conventional command."""
    command = "cls" if os.name == "nt" else "clear"
    os.system(command)  # noqa: S605, S607 - fixed platform command, no user input


def _write_lines(output: TextIO, *lines: str) -> None:
    for line in lines:
        print(line, file=output)


def _pause(input_fn: InputFunction) -> None:
    input_fn("Press Enter to continue...")


def _read(input_fn: InputFunction, prompt: str) -> str:
    return input_fn(prompt).strip()


def _show_main_help(*, output: TextIO, input_fn: InputFunction) -> None:
    _write_lines(
        output,
        "Vitrine Help",
        "",
        "Vitrine manages Portfolio identity and curation in the shared PDS workspace.",
        "Portfolio Subject links use exact Core class, school-year, and student IDs.",
        "Cross-class identity confirmation does not grant source or disclosure access.",
    )
    _pause(input_fn)


def _show_workspace_help(*, output: TextIO, input_fn: InputFunction) -> None:
    _write_lines(
        output,
        "Workspace Help",
        "",
        "Paper Data Suite Core owns workspace resolution and configuration.",
        "Reset clears only the saved preference and never deletes workspace data.",
    )
    _pause(input_fn)


def _render_workspace_status(output: TextIO, explicit_root: Path | None = None) -> None:
    status = show_workspace(explicit_root)
    _write_lines(
        output,
        f"Workspace: {status.root}",
        f"Source: {status.source}",
        f"Exists: {'yes' if status.exists else 'no'}",
        f"Writable: {'yes' if status.is_writable else 'no'}",
    )


def _confirm(
    *,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    word: str,
    render_review: ReviewRenderer,
) -> bool:
    return confirm_exact_phrase(
        expected_phrase=word,
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=render_review,
    )


def _workspace_menu(
    *,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
    while True:
        teacher_handoff.begin_screen(output, clear_fn, 'Workspace Settings', legacy='Workspace Settings')
        _write_lines(
            output,
            "",
            "1. Show current workspace",
            "2. Set workspace folder",
            "3. Validate/create current workspace",
            "4. Reset saved workspace preference",
            "H. Help",
            "B. Back",
            "M. Main Menu",
            "Q. Quit",
        )
        choice = _read(input_fn, "Choice: ")
        if choice.casefold() == "h":
            teacher_handoff.begin_screen(output, clear_fn, 'Workspace Help')
            _show_workspace_help(output=output, input_fn=input_fn)
            continue
        navigation = parse_navigation_choice(choice)
        if navigation is NavigationChoice.BACK:
            return
        try:
            if choice == "1":
                teacher_handoff.begin_screen(output, clear_fn, 'Current Workspace')
                _render_workspace_status(output)
                _pause(input_fn)
            elif choice in {"2", "3", "4"}:
                action, title = {
                    "2": ("set", "Set Workspace Folder"),
                    "3": ("create", "Validate / Create Workspace"),
                    "4": ("reset", "Reset Workspace Preference"),
                }[choice]
                path = None
                if action == "set":
                    teacher_handoff.begin_screen(output, clear_fn, "Set Workspace Folder")
                    path = _read(input_fn, "Workspace folder: ")
                    if not path:
                        continue
                review = WorkspaceReview.capture(action, path)

                def render_review() -> None:
                    _write_lines(output, title, "", f"Workspace: {review.current.root}",
                                 f"Source: {review.current.source}",
                                 f"Saved preference: {review.saved or '(none)'}")
                    if review.target is not None:
                        _write_lines(output, f"Selected workspace: {review.target.root}",
                                     "Saving may initialize the selected workspace.")
                    elif action == "reset":
                        _write_lines(output, "Resetting the preference does not delete any workspace files.")
                    else:
                        _write_lines(output, "Validation creates missing workspace structure only when needed.")

                if _confirm(input_fn=input_fn, output=output, clear_fn=clear_fn,
                            word=action.upper(), render_review=render_review):
                    message = review.apply()
                    if action == "set":
                        teacher_handoff.begin_screen(output, clear_fn, "Saved Workspace")
                    elif action == "reset":
                        teacher_handoff.begin_screen(output, clear_fn, "Workspace Preference")
                    else:
                        teacher_handoff.begin_screen(output, clear_fn, "Workspace Result")
                    _write_lines(output, message)
                    _pause(input_fn)
            else:
                _write_lines(output, "Please choose 1-4, H, B, M, or Q.")
                _pause(input_fn)
        except WorkspaceRootError as exc:
            _write_lines(output, "", f"Workspace problem: {exc}")
            _pause(input_fn)


def run_menu(
    *,
    input_fn: InputFunction = input,
    output: TextIO | None = None,
    clear_fn: ClearFunction = clear_screen,
    dependencies: VitrineWorkflowDependencies | None = None,
    teacher_session: TeacherSession | None = None,
    interactive: bool | None = None,
) -> int:
    """Run the minimal teacher-facing menu without creating workspace state."""
    stream = sys.stdout if output is None else output
    session_interactive = teacher_handoff.interactive_session(stream) if interactive is None else interactive
    with teacher_handoff.menu_session(session_interactive):
        if teacher_session is not None:
            return run_workspace(
                teacher_session, input_fn=input_fn, output=stream,
                clear_fn=clear_fn, dependencies=dependencies,
            )
        workflow_dependencies = dependencies or default_workflow_dependencies()
        try:
            while True:
                clear_fn()
                teacher_handoff.header(stream, "Home", legacy="Vitrine")
                teacher_handoff.show_return_notice(stream)
                shared_classroom = teacher_handoff.classroom_available()
                shared_notes = teacher_handoff.notes_available()
                if session_interactive:
                    notice = teacher_handoff.availability_notice()
                    if notice:
                        _write_lines(stream, notice)
                _write_lines(
                    stream,
                    "",
                    "1. Portfolios",
                    "2. Portfolio Subjects",
                    "3. Workspace & Classroom Management" if shared_classroom and session_interactive else "3. Workspace Settings",
                    "4. Portfolio Profiles",
                    "5. Candidate Inbox",
                    "6. Attention / Next Actions",
                    *(("7. Notes & Tasks (:notes)",) if shared_notes and session_interactive else ()),
                    "H. Help",
                    "Q. Quit",
                )
                choice = _read(input_fn, "Choice: ")
                if choice.casefold() == "h":
                    teacher_handoff.begin_screen(stream, clear_fn, 'Vitrine Help')
                    _show_main_help(output=stream, input_fn=input_fn)
                    continue
                if choice.casefold() == "q":
                    return 0
                if (choice == "7" and shared_notes and session_interactive) or teacher_handoff.is_notes_choice(choice, interactive=session_interactive):
                    result = teacher_handoff.visit(notes=True, interactive=session_interactive,
                        read_line=lambda: input_fn(""), output=stream)
                    teacher_handoff.record_return_notice(result.message)
                    if result.quit_requested:
                        teacher_handoff.show_return_notice(stream)
                        return 0
                    continue
                if choice == "1":
                    try:
                        run_portfolio_menu(
                            input_fn=input_fn,
                            output=stream,
                            clear_fn=clear_fn,
                            dependencies=workflow_dependencies,
                        )
                    except ReturnToMainMenu:
                        continue
                elif choice == "2":
                    try:
                        run_subject_menu(
                            input_fn=input_fn,
                            output=stream,
                            clear_fn=clear_fn,
                        )
                    except ReturnToMainMenu:
                        continue
                elif choice == "3":
                    if shared_classroom and session_interactive:
                        result = teacher_handoff.visit(notes=False, interactive=session_interactive,
                            read_line=lambda: input_fn(""), output=stream)
                        teacher_handoff.record_return_notice(result.message)
                        if result.quit_requested:
                            teacher_handoff.show_return_notice(stream)
                            return 0
                        continue
                    try:
                        _workspace_menu(
                            input_fn=input_fn,
                            output=stream,
                            clear_fn=clear_fn,
                        )
                    except ReturnToMainMenu:
                        continue
                elif choice == "4":
                    try:
                        run_profile_menu(
                            input_fn=input_fn,
                            output=stream,
                            clear_fn=clear_fn,
                        )
                    except ReturnToMainMenu:
                        continue
                elif choice == "5":
                    try:
                        run_candidate_inbox_menu(
                            input_fn=input_fn,
                            output=stream,
                            clear_fn=clear_fn,
                            dependencies=workflow_dependencies,
                        )
                    except ReturnToMainMenu:
                        continue
                elif choice == "6":
                    try:
                        run_attention_menu(
                            output=stream, clear_fn=clear_fn, portfolio_id=None,
                            input_fn=input_fn, dependencies=workflow_dependencies,
                        )
                    except ReturnToMainMenu:
                        continue
                else:
                    _write_lines(
                        stream,
                        ("Please choose 1-7, :notes, H, or Q." if shared_notes and session_interactive
                         else "Please choose 1, 2, 3, 4, 5, 6, H, or Q."),
                    )
                    _pause(input_fn)
        except (EOFError, KeyboardInterrupt, QuitPDS):
            return 0
