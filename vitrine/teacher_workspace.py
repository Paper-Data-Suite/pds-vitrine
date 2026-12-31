"""Class-first Home for a trusted teacher session."""

from typing import TextIO

from pds_core.menu_navigation import QuitPDS, ReturnToMainMenu

from vitrine import teacher_handoff
from vitrine.class_reflections import select
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.multi_class import run_group
from vitrine.portfolio_setup import PortfolioSetupProfileChoice
from vitrine.storage import VitrineStorageError
from vitrine.teacher_session import TeacherSession
from vitrine.workflow_context import VitrineWorkflowDependencies


def run_workspace(
    session: TeacherSession,
    *,
    dependencies: VitrineWorkflowDependencies | None = None,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> int:
    def say(line: str) -> None:
        print(line, file=output)

    def read(prompt: str) -> str:
        value = input_fn(prompt).strip()
        if value.casefold() == "q":
            raise QuitPDS()
        if value.casefold() == "m":
            raise ReturnToMainMenu()
        return value

    def screen(title: str) -> None:
        teacher_handoff.begin_screen(
            output, clear_fn, title, legacy="Vitrine · " + title
        )

    def number(value: str, size: int) -> int | None:
        if value.isdecimal() and len(value) <= 6 and 1 <= int(value) <= size:
            return int(value) - 1
        return None

    selected: tuple[str, str] | None = None
    profile: PortfolioSetupProfileChoice | None = None
    title: str | None = None
    actions = {
        "2": "add_guidance",
        "3": "edit_guidance",
        "4": "select_evidence",
        "5": "select_evidence",
    }
    next_action = ""
    while True:
        shortcut, next_action = next_action, ""
        try:
            classes = session.classes()
            if selected not in classes:
                shortcut = ""
                selected = None
                screen("Home")
                if not classes:
                    say("No classes available. Check your access and sign in again.")
                    return 0
                say("Class portfolios")
                for i, (course, year) in enumerate(classes, 1):
                    say(f"{i}. {course} · {year}")
                group = select(
                    read("Choose a class, several (1,3), ALL or Q to quit: "), classes
                )
                if len(group) > 1:
                    run_group(
                        session, group, dependencies=dependencies, read=read, output=output, clear_fn=clear_fn
                    )
                    continue
                if not group:
                    continue
                selected = group[0]
            course, year = selected
            choices = session.setups(course, year)
            if not choices:
                say(
                    "No portfolio setup available. Check your access or choose another class."
                )
                selected = None
                read("Enter to return home: ")
                continue
            screen("Class portfolios")
            say(f"{course} · {year}")
            if profile not in choices or profile is None:
                for i, p in enumerate(choices, 1):
                    say(f"{i}. {p.label} · {p.purpose_kind.title()}")
                n = number(read("Choose a setup or B for classes: "), len(choices))
                if n is None:
                    selected = None
                    continue
                profile = choices[n]
                title = None
                continue
            say(f"{profile.label} · {profile.purpose_kind.title()}")
            say(
                "1. Prepare missing portfolios"
                + (f" · {title or 'Untitled'}" if title is not None else "")
            )
            say("2. Add shared instructions")
            say("3. Update matching instructions")
            say("4. Select evidence with one match")
            say("5. Choose between multiple matches")
            say("S. Change setup or title    C. Switch class    Q. Quit")
            action = shortcut or read("Choice: ").casefold()
            if action in ("c", "b"):
                selected = None
                continue
            if action == "s":
                profile = None
                title = None
                continue
            if action not in actions and action != "1":
                continue
            if action == "1" and title is None:
                value = read(
                    "Portfolio title for these classes (Enter for untitled, B to cancel): "
                )
                if value.casefold() == "b":
                    continue
                if not value.isprintable() or len(value) > 120:
                    say("Use a short title on one line.")
                    read("Enter to continue: ")
                    continue
                title = value
            if profile not in session.setups(course, year):
                say("This setup is no longer available. Choose again.")
                profile = None
                title = None
            elif action == "1":
                session.create(
                    course,
                    year,
                    (profile, title or ""),
                    together=True,
                    input_fn=read,
                    output=output,
                    clear_fn=clear_fn,
                )
            else:
                session.edit_class(
                    course,
                    year,
                    profile,
                    actions[action],
                    alternatives=action == "5",
                    together=True,
                    input_fn=read,
                    output=output,
                    clear_fn=clear_fn,
                )
            follow = read(
                "Enter for menu, 1–5 for next action, C for classes or Q to quit: "
            ).casefold()
            if follow == "c":
                selected = None
            elif follow in ("1", *actions):
                next_action = follow
        except ReturnToMainMenu:
            selected = None
        except (QuitPDS, EOFError, KeyboardInterrupt):
            return 0
        except (OSError, ValueError, RuntimeError, VitrineStorageError):
            say(
                "Could not refresh your portfolios. Reopen the class and check saved work before retrying."
            )
            return 1
