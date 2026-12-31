"""Opt-in session boundary for a trusted local launcher. No default grants."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import TextIO
from uuid import uuid4

from vitrine.class_batch import Batch
from vitrine.class_edits import Edit, review_edits
from vitrine.class_updates import update_class
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import ActorAttribution
from vitrine.portfolio_setup import (
    PortfolioSetupPlan,
    PortfolioSetupProfileChoice,
    setup_choices_with_revision,
)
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
    edit: Edit | None = None
    profile: PortfolioSetupProfileChoice | None = None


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
        packet_directory: Path | None = None,
    ):
        self._root = root.resolve(strict=True)
        self._current = current
        self._decide = decide
        self._clock = clock
        self._packet_directory = packet_directory
        self._shared: dict[tuple[PortfolioSetupProfileChoice, str], str] = {}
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
        return (
            self._decision(course, year, action, revision, students, plan) is not None
        )

    def _decision(
        self,
        course: str,
        year: str,
        action: str,
        revision: int | None,
        students: tuple[str, ...] = (),
        plan: PortfolioSetupPlan | None = None,
        edit: Edit | None = None,
        profile: PortfolioSetupProfileChoice | None = None,
        window: list[tuple[int, int]] | None = None,
    ) -> str | None:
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
                return None
            request = Request(
                login,
                uuid4().hex,
                self._root,
                course,
                year,
                action,
                revision,
                plan.request.purpose_kind
                if plan
                else profile.purpose_kind
                if profile
                else "portfolio_setup",
                tuple(plan.selected_profile.audience_classes)
                if plan and plan.selected_profile
                else ("teacher",),
                students,
                plan,
                edit,
                profile,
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
                return None
            self._used.add(answer.decision_id)
            if window is not None:
                window.append((answer.starts, min(login.expires, answer.expires)))
            return (
                answer.decision_id
                if answer.starts <= self._clock() < min(login.expires, answer.expires)
                else None
            )
        except Exception:
            return None

    def _batch(self, window: list[tuple[int, int]]) -> Batch:
        def valid() -> bool:
            try:
                if self._current() != self._login or not window:
                    return False
                now = self._clock()
                return all(start <= now < end for start, end in window)
            except Exception:
                return False

        return Batch(window.clear, valid)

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
        together: bool = False,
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
                self._decision(
                    course, year, "review_class_setup", revision, ids, window=window
                )
                is not None
                and observe_state_revision(root) == revision
                and (course, year) in list_linkable_classes(root)
                and list_roster_students(root, class_id=course, school_year=year)
                == rows
            )

        window: list[tuple[int, int]] = []

        def authorize(plan: PortfolioSetupPlan) -> bool:
            ref = plan.request.student_reference
            return (
                ref.class_id == course
                and ref.school_year == year
                and ref.student_id in ids
                and self._decision(
                    course,
                    year,
                    "create_portfolio",
                    plan.observed_state_revision,
                    (ref.student_id,),
                    plan,
                    window=window,
                )
                is not None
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
            batch=self._batch(window) if together else None,
        )

    def setups(self, course: str, year: str) -> tuple[PortfolioSetupProfileChoice, ...]:
        return self.shared_setups(((course, year),))

    def shared_setups(
        self, group: tuple[tuple[str, str], ...]
    ) -> tuple[PortfolioSetupProfileChoice, ...]:
        """One projection, with independent permissions for every class."""
        if not group or len(set(group)) != len(group):
            return ()
        profiles, revision = setup_choices_with_revision(self._root)
        window: list[tuple[int, int]] = []

        def visible() -> bool:
            linked = list_linkable_classes(self._root)
            return all(
                (c, y) in linked
                and self._decision(c, y, "list_class", revision, window=window)
                for c, y in group
            )

        if not visible():
            return ()
        choices = tuple(
            profile
            for profile in profiles
            if all(
                self._decision(
                    c, y, "list_setup", revision, profile=profile, window=window
                )
                for c, y in group
            )
        )
        return (
            choices
            if observe_state_revision(self._root) == revision
            and visible()
            and self._batch(window).valid()
            else ()
        )

    def edit_class(
        self,
        course: str,
        year: str,
        profile: PortfolioSetupProfileChoice,
        operation: str,
        *,
        alternatives: bool = False,
        together: bool = False,
        input_fn: InputFunction,
        output: TextIO,
        clear_fn: ClearFunction,
    ) -> None:
        login = self._login
        if (
            (alternatives and operation != "select_evidence")
            or operation not in ("add_guidance", "edit_guidance", "select_evidence")
            or login is None
            or (course, year) not in self.classes()
        ):
            print(
                "Access could not be confirmed. Reopen your class to try again.",
                file=output,
            )
            return

        window: list[tuple[int, int]] = []

        def check(
            action: str, revision: int, students: tuple[str, ...], edit: Edit | None
        ) -> str | None:
            return self._decision(
                course,
                year,
                action,
                revision,
                students,
                edit=edit,
                profile=profile,
                window=window,
            )

        actor = ActorAttribution(
            actor_kind="authorized_adult",
            actor_id=login.principal,
            owning_system="local",
            role_snapshot="teacher",
        )
        review_edits(
            self._root,
            course,
            year,
            profile,
            operation,
            actor,
            check,
            self._shared,
            alternatives=alternatives,
            batch=self._batch(window) if together else None,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
        )
