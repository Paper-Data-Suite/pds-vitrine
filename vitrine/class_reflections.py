"""Teacher-selected whole-portfolio paper reflections for a visible roster."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, TypeVar
from uuid import uuid4

from pds_core.rosters import StudentRecord

from vitrine import teacher_handoff
from vitrine.curation_services import CurationAuthorityGate, CurationWorkflowError
from vitrine.identity_state import project_identity_state
from vitrine.menu_interactions import confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import (
    ActorAttribution,
    ClassQualifiedStudentRef,
    CurationTargetRef,
    Portfolio,
    PortfolioReflection,
)
from vitrine.paper_reflection_workflow import _project_requirement
from vitrine.profile_state import project_profile_state
from vitrine.storage import (
    VitrineStorageError,
    VitrineStorageNotFoundError,
    load_current_records_with_state,
)
from vitrine.subject_services import list_roster_students


@dataclass(frozen=True)
class Target:
    student: ClassQualifiedStudentRef
    name: str
    portfolio: str
    title: str
    binding: str
    link: str
    requirement: str
    question: str
    statement: str

    @property
    def label(self) -> str:
        return f"{self.name} (ID {self.student.student_id}) · {self.title} · {self.question}"


def preview(
    root: Path, class_id: str, year: str, visible: tuple[StudentRecord, ...]
) -> tuple[int, tuple[Target, ...], tuple[str, ...]]:
    roster = list_roster_students(root, class_id=class_id, school_year=year)
    try:
        state, records = load_current_records_with_state(root)
    except VitrineStorageNotFoundError:
        return 0, (), ("Open or create a portfolio for each student first.",)
    identity = project_identity_state(records)
    profiles = project_profile_state(records)
    counts = Counter(s.student_id for s in visible)
    ready = []
    skipped = []
    for s in visible:
        name = f"{s.extra_fields.get('preferred_name', '').strip() or s.first_name} {s.last_name}"
        ref = ClassQualifiedStudentRef(
            school_year=year, class_id=class_id, student_id=s.student_id
        )
        label = f"{name} (ID {s.student_id})"
        if (
            s.class_id != class_id
            or counts[s.student_id] != 1
            or [r for r in roster if r.student_id == s.student_id] != [s]
        ):
            skipped.append(f"{label} — check the class list.")
            continue
        subjects = identity.current_subjects_for_reference(ref)
        if len(subjects) != 1:
            skipped.append(f"{label} — confirm the student link first.")
            continue
        links = [
            link
            for link in identity.current_links(subjects[0])
            if link.student_reference == ref
        ]
        portfolios = [
            p
            for p in records
            if isinstance(p, Portfolio) and p.portfolio_subject_id == subjects[0]
        ]
        if len(links) != 1 or len(portfolios) != 1:
            skipped.append(f"{label} — open the student and choose one portfolio.")
            continue
        p = portfolios[0]
        binding = profiles.active_binding(p.portfolio_id)
        if binding is None:
            skipped.append(f"{label} — finish portfolio setup.")
            continue
        requirements = [
            r
            for r in profiles.requirements_for(binding.profile_revision)
            if r.requirement_kind == "reflection"
        ]
        if len(requirements) != 1:
            skipped.append(f"{label} — check the reflection requirements individually.")
            continue
        status = _project_requirement(
            records,
            portfolio_id=p.portfolio_id,
            portfolio_subject_id=p.portfolio_subject_id,
            profile_binding_id=binding.profile_binding_id,
            requirement=requirements[0],
        )
        if status.status != "not_issued" or any(
            isinstance(record, PortfolioReflection)
            and record.portfolio_id == p.portfolio_id
            and record.reflection_requirement_id == status.requirement_id
            for record in records
        ):
            skipped.append(
                f"{label} — open Student Reflection to review or reprint existing work."
            )
            continue
        ready.append(
            Target(
                ref,
                name,
                p.portfolio_id,
                p.title_snapshot or "Untitled",
                binding.profile_binding_id,
                links[0].subject_link_id,
                status.requirement_id,
                status.title,
                status.statement,
            )
        )
    return state.state_revision, tuple(ready), tuple(skipped)


_T = TypeVar("_T")


def select(raw: str, ready: tuple[_T, ...]) -> tuple[_T, ...]:
    if raw.strip().lower() == "all":
        return ready
    tokens = [v.strip() for v in raw.split(",")]
    if any(
        not v.isdecimal() or len(v) > 6 or not 1 <= int(v) <= len(ready) for v in tokens
    ):
        return ()
    indexes = [int(v) - 1 for v in tokens]
    if len(set(indexes)) != len(indexes):
        return ()
    return tuple(ready[n] for n in indexes)


def run_reflections(
    root: Path,
    class_id: str,
    year: str,
    visible: tuple[StudentRecord, ...],
    *,
    actor: ActorAttribution,
    gate: CurationAuthorityGate,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
    previous: str,
) -> str:
    from pds_core.menu_navigation import parse_navigation_choice

    from vitrine.paper_reflection_menu import _paper_packet_api

    def say(line: str) -> None:
        print(line, file=output)

    def read(prompt: str) -> str:
        try:
            return input_fn(prompt).strip()
        except (KeyboardInterrupt, EOFError):
            return ""

    teacher_handoff.begin_screen(output, clear_fn, "Class reflections")
    revision, ready, skipped = preview(root, class_id, year, visible)
    say(f"{class_id} · {year} · {len(ready)} available · {len(skipped)} set aside")
    for line in skipped:
        say(line)
    for n, target in enumerate(ready, 1):
        say(f"{n}. {target.label}")
    if not ready:
        read("Press Enter to return to the class. ")
        return previous
    raw = read("Student numbers (1,3), ALL listed numbers, or Enter to cancel: ")
    if not raw or parse_navigation_choice(
        raw, allow_back=True, allow_main_menu=True, allow_quit=True
    ):
        return previous
    chosen = select(raw, ready)
    if not chosen:
        read("Choose each listed number once. Nothing was issued. Press Enter. ")
        return previous
    if previous:
        say(f"Last class prompt: {previous}")
    say("Use a general question without student names or personal details.")
    prompt = read(
        "Whole-portfolio question (/reuse for last prompt, Enter cancels): "
        if previous
        else "Whole-portfolio question: "
    )
    if not prompt:
        return previous
    if previous and prompt.casefold() == "/reuse":
        prompt = previous

    if (
        len(prompt) > 300
        or not prompt.isprintable()
        or any(len(word) > 42 for word in prompt.split())
    ):
        read(
            "Use a short question of up to 300 characters without long links. Press Enter."
        )
        return previous

    def review() -> None:
        say(f"{class_id} · {year} · {len(chosen)} individual one-page PDFs")
        say(f"Question for everyone: {prompt}")
        for item in chosen:
            say(f"• {item.label} — {item.statement}")
        say(
            "Each student reflects on their own whole portfolio. Check the names and question. Existing work stays unchanged. Nothing is sent or printed."
        )

    if not confirm_exact_phrase(
        expected_phrase="ISSUE REFLECTION",
        input_fn=input_fn,
        output=output,
        clear_fn=clear_fn,
        render_review=review,
    ):
        return previous
    try:
        issue, _ = _paper_packet_api()
    except (ImportError, RuntimeError):
        read("Paper tools are unavailable. Nothing was issued. Press Enter.")
        return previous
    prompt_id = "reflection_" + uuid4().hex
    completed = 0
    locations = []
    for item in chosen:
        try:
            selected = tuple(
                s for s in visible if s.student_id == item.student.student_id
            )
            observed, current, _ = preview(root, class_id, year, selected)
        except (VitrineStorageError, ValueError, RuntimeError, OSError):
            say(
                "Could not refresh the class. Review the remaining students before continuing."
            )
            break
        if observed != revision or item not in current:
            say("The class or portfolios changed. Review the remaining students again.")
            break
        try:
            packet = issue(
                root,
                portfolio_id=item.portfolio,
                reflection_requirement_id=item.requirement,
                prompt_id=prompt_id,
                prompt_version="1",
                prompt_snapshot=prompt,
                subject_link_id=item.link,
                issued_by=actor,
                target_scope="portfolio",
                target_references=(
                    CurationTargetRef(
                        target_kind="portfolio", target_id=item.portfolio
                    ),
                ),
                page_count=1,
                expected_state_revision=revision,
                authority_gate=gate,
                student_display_name=item.name,
            )
        except CurationWorkflowError as exc:
            if exc.code in (
                "curation.authority_denied",
                "curation.authority_unresolved",
            ):
                say(f"{item.name} — permission could not be confirmed. Skipped.")
                continue
            say(f"{item.name} — check Student Reflection before retrying.")
            break
        except (OSError, ValueError, RuntimeError, VitrineStorageError):
            say(
                f"{item.name} — saving could not be confirmed. Check Student Reflection before retrying."
            )
            break
        revision = packet.state_revision
        completed += 1
        say(f"{item.name} (ID {item.student.student_id}) — ready to print")
        locations.append((item, packet.pdf_path))
    say(f"{completed} ready to print · {len(chosen) - completed} still to check")
    if (
        locations
        and read("L. Show PDF locations   Enter. Return to class: ").casefold() == "l"
    ):
        for item, path in locations:
            say(f"{item.name} (ID {item.student.student_id}) — {path}")
        read("Press Enter to return to the class. ")
    elif not locations:
        read("Press Enter to return to the class. ")
    return prompt if completed else previous
