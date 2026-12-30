"""Opt-in session boundary for a trusted local launcher. No default grants."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import TextIO
from uuid import uuid4

from vitrine.class_updates import update_class
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import ActorAttribution
from vitrine.portfolio_setup import PortfolioSetupPlan, PortfolioSetupProfileChoice
from vitrine.profile_services import ProfileBindingContext
from vitrine.subject_services import (
    list_linkable_classes,
    list_roster_students,
    observe_state_revision,
)


@dataclass(frozen=True)
class Login:
    principal: str
    session_id: str
    policy_revision: str
    expires: int


@dataclass(frozen=True)
class Request:
    login: Login
    nonce: str
    workspace: Path
    course: str
    year: str
    action: str
    revision: int | None
    purpose: str
    audience: tuple[str, ...]
    students: tuple[str, ...]
    plan: PortfolioSetupPlan | None


@dataclass(frozen=True)
class Decision:
    request: Request
    decision_id: str
    allowed: bool
    starts: int
    expires: int


def _identifier(value: str) -> bool:
    return type(value) is str and value.isprintable() and bool(value.strip())


class TeacherSession:
    """The deployment supplies both callbacks. Times are UTC epoch seconds."""

    def __init__(
        self,
        root: Path,
        current: Callable[[], Login | None],
        decide: Callable[[Request], Decision],
        *,
        clock: Callable[[], float] = time,
    ):
        self._root = root.resolve(strict=True)
        self._current = current
        self._decide = decide
        self._clock = clock
        self._used: set[str] = set()
        try:
            self._login = current()
        except Exception:
            self._login = None

    def _allows(
        self,
        course: str,
        year: str,
        action: str,
        revision: int | None,
        students: tuple[str, ...] = (),
        plan: PortfolioSetupPlan | None = None,
    ) -> bool:
        login = self._login
        try:
            if (
                type(login) is not Login
                or not all(
                    map(
                        _identifier,
                        (login.session_id, login.principal, login.policy_revision),
                    )
                )
                or type(login.expires) is not int
                or self._current() != login
                or not self._clock() < login.expires
            ):
                return False
            request = Request(
                login,
                uuid4().hex,
                self._root,
                course,
                year,
                action,
                revision,
                plan.request.purpose_kind if plan else "portfolio_setup",
                tuple(plan.selected_profile.audience_classes)
                if plan and plan.selected_profile
                else ("teacher",),
                students,
                plan,
            )
            answer = self._decide(request)
            if (
                type(answer) is not Decision
                or answer.request != request
                or answer.allowed is not True
                or not _identifier(answer.decision_id)
                or answer.decision_id in self._used
                or type(answer.starts) is not int
                or type(answer.expires) is not int
                or self._current() != login
            ):
                return False
            self._used.add(answer.decision_id)
            return answer.starts <= self._clock() < min(login.expires, answer.expires)
        except Exception:
            return False

    def classes(self) -> tuple[tuple[str, str], ...]:
        revision = observe_state_revision(self._root)
        return tuple(
            (c, y)
            for c, y in list_linkable_classes(self._root)
            if self._allows(c, y, "list_class", revision)
        )

    def create(
        self,
        course: str,
        year: str,
        setup: tuple[PortfolioSetupProfileChoice, str],
        *,
        input_fn: InputFunction,
        output: TextIO,
        clear_fn: ClearFunction,
    ) -> None:
        root = self._root
        login = self._login
        message = "Access could not be confirmed. Reopen your class to try again."
        if login is None or (course, year) not in self.classes():
            print(message, file=output)
            return
        rows = list_roster_students(root, class_id=course, school_year=year)
        ids = tuple(row.student_id for row in rows)

        def visible(revision: int | None) -> bool:
            return (
                self._allows(course, year, "review_class_setup", revision, ids)
                and observe_state_revision(root) == revision
                and (course, year) in list_linkable_classes(root)
                and list_roster_students(root, class_id=course, school_year=year)
                == rows
            )

        def authorize(plan: PortfolioSetupPlan) -> bool:
            ref = plan.request.student_reference
            return (
                ref.class_id == course
                and ref.school_year == year
                and ref.student_id in ids
                and self._allows(
                    course,
                    year,
                    "create_portfolio",
                    plan.observed_state_revision,
                    (ref.student_id,),
                    plan,
                )
            )

        actor = ActorAttribution(
            actor_kind="authorized_adult",
            actor_id=login.principal,
            owning_system="local",
            role_snapshot="teacher",
        )
        update_class(
            root,
            course,
            year,
            rows,
            setup=setup,
            actor=actor,
            gate=None,
            context=ProfileBindingContext(),
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            done={},
            previous="",
            visible=visible,
            authorize=authorize,
        )
