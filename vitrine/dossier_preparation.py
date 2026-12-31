"""Teacher preparation screen for the isolated desktop lab only."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import TextIO

from vitrine.class_reflections import select
from vitrine.models import ActorAttribution, ClassQualifiedStudentRef
from vitrine.storage.desktop_lab import DesktopLab, Policy
from vitrine.storage.dossier_records import (
    FIELDS,
    Body,
    Change,
    Draft,
    check,
    digest,
    identity,
    link,
    project,
    text,
)
from vitrine.storage.serialization import canonical_json_bytes as encode
from vitrine.storage.store import load_current_records
from vitrine.subject_services import resolve_roster_student


@dataclass(frozen=True)
class Preparation:
    lab: DesktopLab
    actor: ActorAttribution
    now: datetime
    authority_id: str
    authority_revision: int
    policy: Policy


@dataclass(frozen=True)
class Work:
    draft: Draft
    course: str
    name: str
    item: str
    context: Body | None
    attention: str

    def value(self, field: str) -> str:
        return str(self.context[field].get("value", "")) if self.context else ""

    def edit(self, changes: dict[str, str]) -> Body | None:
        fields = {
            k: (
                {
                    name: v
                    for name, v in self.context[k].items()
                    if name in ("state", "value")
                }
                if self.context
                else dict(state="unknown")
            )
            for k in FIELDS
        }
        updates = {k: v for k, v in changes.items() if v != self.value(k)}
        if not updates:
            return None
        check(set(updates) <= {"task", "content_area", "scale", "score"})
        if "scale" in updates and self.value("score"):
            raise ValueError("Review existing score first.")
        for key, value in updates.items():
            fields[key] = dict(state="known", value=text(value))
        key = (
            self.context["id"]
            if self.context
            else "ctx_" + digest([self.draft.scope, self.item])[:32]
        )
        return self.draft.assess(key, self.item, fields).row()


def _load(session: Preparation) -> tuple[tuple[int, str], tuple[Work, ...]]:
    lab = session.lab
    work = []
    with lab.locked():
        history = lab._verified_history()
        lab._audit(history)
        expected = lab._verify(history)
        records = load_current_records(lab.root)
        state = project(records, history)
        for (kind, _), binding in state.heads.items():
            if kind != "institutional_binding":
                continue
            scope = binding["scope"]
            draft = Draft(
                state,
                scope,
                session.actor,
                session.now,
                session.authority_id,
                session.authority_revision,
            )
            ident = binding["identity"]
            for key, item in state.included(scope).items():
                if item["role"] != "student_response":
                    continue
                contexts = [
                    c
                    for c in state.rows("assessment_context", scope)
                    if c["item_ref"] == link(item)
                ]
                context = contexts[0] if contexts else None
                request = encode(
                    dict(
                        workspace=lab.transaction,
                        actor=asdict(session.actor),
                        authority_id=session.authority_id,
                        authority_revision=session.authority_revision,
                        purpose="institutional_evidence",
                        state_revision=expected[0],
                        state_sha256=expected[1],
                        scope=scope,
                        item=link(item),
                        context=link(context) if context else None,
                    )
                )
                if session.policy("inspect_assessment", request) is not True:
                    continue
                try:
                    check(identity(records, scope, lab.root) == ident)
                    state.resolve(item)
                    if context:
                        state.context(context, context)
                except (KeyError, ValueError):
                    raise ValueError("Recheck student or evidence.") from None
                ref = ClassQualifiedStudentRef(
                    class_id=ident["class_link"]["id"],
                    school_year=ident["year"]["id"],
                    student_id=ident["student"]["id"],
                )
                student = resolve_roster_student(lab.root, ref).student
                if student is None:
                    raise ValueError
                name = text(
                    f"{student.first_name} {student.last_name} ({student.student_id})"
                )
                course = text(f"{ref.class_id} · {ref.school_year}")
                reviews = state.rows("preparation_review", scope)
                if not context or context["task"]["state"] != "known":
                    reason = "Add assignment"
                elif not reviews:
                    reason = "Needs review"
                elif not state.is_current(scope, reviews[0]["review_input_sha256"]):
                    reason = "Review changes"
                else:
                    try:
                        lab._authorize_record(
                            session.policy,
                            "check_review",
                            Change(encode(reviews[0])),
                            expected,
                        )
                        lab._authorize_items(session.policy, reviews[0], expected)
                        reason = ""
                    except PermissionError:
                        reason = "Check permissions"
                work.append(Work(draft, course, name, key, context, reason))
    return expected, tuple(work)


def _line(value: str) -> str:
    return value.replace("\n", " / ")


def run_preparation(
    session: Preparation, *, read: Callable[[str], str], output: TextIO
) -> None:
    """One preview and one explicit save. Return to the caller on cancel."""

    def say(message: str) -> None:
        print(message, file=output)

    try:
        expected, work = _load(session)
        courses = tuple(sorted({w.course for w in work}))
        say("Prepare portfolios")
        if not courses:
            say("No student work available for editing.")
            return
        chosen = courses
        if len(courses) > 1:
            for i, course in enumerate(courses, 1):
                say(f"{i}. {_line(course)}")
            chosen = select(read("Classes (1,3 or ALL, Enter to go back): "), courses)
            if not chosen:
                return
        group = tuple(w for w in work if w.course in chosen)
        attention = tuple(w for w in group if w.attention)
        say(f"{len(group)} responses · {len(attention)} need attention")
        if len(attention) != len(group):
            mode = read("1. Needs attention   2. All work   Enter to go back: ").strip()
            if mode not in ("1", "2"):
                return
            if mode == "1":
                group = attention
        if not group:
            say("Nothing needs attention.")
            return
        labels = []
        for i, w in enumerate(group, 1):
            label = _line(f"{w.course} · {w.name} · {w.value('task') or 'Untitled'}")
            labels.append(label)
            say(f"{i}. {label} · {w.attention or 'Reviewed'}")
        selected = select(read("Choose work (1,3 or ALL, Enter to go back): "), group)
        if not selected:
            return
        if any(labels.count(labels[group.index(w)]) > 1 for w in selected):
            say("Two responses look alike. Check the originals before editing.")
            return
        if len(selected) > 250:
            say("Choose up to 250 responses per save.")
            return
        options = {
            "1": ("task", "Assignment"),
            "2": ("content_area", "Subject"),
            "3": ("scale", "Scoring scale"),
        }
        if len(selected) == 1:
            options["4"] = ("score", "Score")
        choice = read(
            "   ".join(f"{n}. {label}" for n, (_, label) in options.items())
            + "   A. Assignment, subject and scale   Enter to go back: "
        ).strip()
        together = choice.casefold() == "a"
        if not together and choice not in options:
            return
        changes = {}
        titles = {}
        for field, title in (
            list(options.values())[:3] if together else [options[choice]]
        ):
            hint = "keep existing" if together else "cancel"
            new = read(f"{title} (Enter to {hint}): ").strip()
            if new:
                if not new.isprintable() or len(new) > 4096:
                    say("Use a single line of plain text. Nothing saved.")
                    return
                changes[field] = new
                titles[field] = title
        if not changes:
            return
        rows = []
        for w in selected:
            if (
                "scale" in changes
                and w.value("score")
                and w.value("scale") != changes["scale"]
            ):
                say(
                    "A response already has a score. Keep its scale or deselect it. Nothing saved."
                )
                return
            row = w.edit(changes)
            if row:
                rows.append(row)
                say(labels[group.index(w)])
                for field, new in changes.items():
                    if w.value(field) != new:
                        say(
                            f"  {titles[field]} · {_line(w.value(field)) or 'Not entered'} → {new}"
                        )
        if not rows:
            say("Already up to date. Nothing saved.")
            return
        event = Change.group(rows)
        if len(event.raw) > 1000000:
            say("Select fewer responses or shorten the text. Nothing saved.")
            return
        say(
            f"Change {len(rows)} · Unchanged {len(selected) - len(rows)}. Updated portfolios will need review."
        )
        if read("Save these changes? [y/N] ").strip().casefold() not in ("y", "yes"):
            say("Cancelled. Nothing saved.")
            return
        # Recheck the displayed roster and selection after the teacher's pause.
        current, fresh = _load(session)

        def signature(items: tuple[Work, ...]) -> list[tuple[str, str, str]]:
            return [(w.item, w.course, w.name) for w in items]

        check(current == expected and signature(fresh) == signature(work))
        session.lab.commit_dossier(event, expected, session.policy)
        say(f"Saved {len(rows)}. Review updated portfolios before sharing.")
    except (PermissionError, ValueError, KeyError):
        say(
            "Check access, student details and work, then reopen preparation before retrying."
        )
    except OSError:
        say(
            "Save status uncertain. Reopen portfolios and check changes before retrying."
        )
