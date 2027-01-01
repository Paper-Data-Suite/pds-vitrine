"""One teacher decision at a time in the isolated desktop lab."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from vitrine.class_reflections import select
from vitrine.dossier_preparation import Preparation, Work, edit_selected
from vitrine.storage.dossier import RegistrationIntent
from vitrine.storage.dossier_records import (
    REQUIRED,
    ROLES,
    Body,
    Change,
    Draft,
    check,
    digest,
    identity,
    link,
    text,
)
from vitrine.storage.local_evidence import EvidenceContext
from vitrine.storage.serialization import canonical_json_bytes as encode

if TYPE_CHECKING:
    from vitrine.dossier_dashboard import PortfolioRow, State

LABELS = {
    "assessment_prompt": "Assignment prompt",
    "student_response": "Student work",
    "scoring_context": "Scoring information",
    "rubric": "Rubric",
    "supporting_cover_sheet": "Cover sheet",
    "producer_feedback": "Feedback",
    "teacher_context": "Teacher notes",
    "other_authorized_support": "Supporting document",
}
FIELDS = {
    "task": "Assignment",
    "content_area": "Subject",
    "score": "Score",
    "scale": "Scale",
    "scorer": "Scorer",
    "scored_at": "Scored",
    "rubric_refs": "Rubric",
    "feedback_refs": "Feedback",
}


@dataclass(frozen=True)
class ReviewTools:
    # Trusted host resolves an exact audience and opens verified bytes in memory.
    resolve: Callable[[bytes], tuple[str, Body]]
    inspect: Callable[[str, str, bytes], bool]


def _describe(
    context: Body, order: list[str], allowed: list[str], say: Callable[[str], None]
) -> None:
    say(
        "Included · Original"
        + "".join(" · " + FIELDS[key] for key in allowed if key != "original")
    )
    for field, title in FIELDS.items():
        if field not in allowed:
            continue
        part = context[field]
        if part["state"] != "known":
            say(f"{title} · {part['state']}")
            continue
        value = part["value"]
        if field.endswith("_refs"):
            value = ", ".join(f"Item {order.index(ref['id']) + 1}" for ref in value)
        say(
            f"{title} · {str(value).replace(chr(10), ' / ')} · Teacher entry · {part['recorded_at'][:10]}"
        )


def _audience(
    session: Preparation,
    tools: ReviewTools,
    draft: Draft,
    expected: State,
    key: str,
    order: list[str],
    contexts: dict[str, Body],
) -> tuple[bytes, str, Body]:
    items = draft.state.included(draft.scope)
    request = encode(
        dict(
            workspace=session.lab.transaction,
            state=expected,
            scope=draft.scope,
            actor=asdict(draft.actor),
            authority_id=draft.authority_id,
            authority_revision=draft.authority_revision,
            purpose="institutional_evidence",
            items=[
                dict(
                    association=link(items[k]),
                    context=link(contexts[k]),
                    original=items[k]["evidence_ref"],
                    content_digest=items[k]["evidence_sha256"],
                )
                for k in order
            ],
        )
    )
    label, raw = tools.resolve(request)
    check(len(text(label)) <= 200 and label.isprintable() and isinstance(raw, dict))
    frozen = encode(raw)
    audience = json.loads(frozen)
    # Validate the complete ordered disclosure vector without saving anything.
    try:
        draft.review(key, order, audience, {}, "revise")
    except (TypeError, IndexError, AttributeError) as exc:
        raise ValueError("Incomplete audience decision.") from exc
    return request, label, audience


def _saved_order(review: Body) -> list[str]:
    return [ref["local_association_ref"]["id"] for ref in review["ordered_item_refs"]]


def audience_matches(
    session: Preparation,
    tools: ReviewTools,
    draft: Draft,
    expected: State,
    review: Body,
    contexts: dict[str, Body],
) -> bool:
    order = _saved_order(review)
    _, _, audience = _audience(
        session, tools, draft, expected, review["id"], order, contexts
    )
    return encode(audience) == encode(review["review_input"]["audience"])


def _missing(draft: Draft) -> tuple[str, ...]:
    roles = {item["role"] for item in draft.state.included(draft.scope).values()}
    return tuple(role for role in REQUIRED if role not in roles)


def shared_gaps(queue: tuple[PortfolioRow, ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in queue:
        if row.destination:
            for role in _missing(row.destination.draft):
                if role != "student_response":
                    counts[role] = counts.get(role, 0) + 1
    return {role: counts[role] for role in REQUIRED if counts.get(role, 0) >= 2}


def _same_work(initial: PortfolioRow, draft: Draft) -> bool:
    if not initial.destination:
        return False
    old = initial.destination.draft
    return (
        old.scope == draft.scope
        and old.state.included(old.scope) == draft.state.included(draft.scope)
        and old.state.rows("assessment_context", old.scope)
        == draft.state.rows("assessment_context", draft.scope)
    )


def _inspect(
    session: Preparation,
    tools: ReviewTools,
    draft: Draft,
    expected: State,
    order: list[str],
    contexts: dict[str, Body],
    read: Callable[[str], str],
    say: Callable[[str], None],
    refresh: Callable[[], None],
    suggestions: dict[str, str],
) -> str:
    state = draft.state
    items = state.included(draft.scope)
    lab = session.lab
    previous = state.rows("preparation_review", draft.scope)
    key = previous[0]["id"] if previous else "review_" + digest(draft.scope)[:32]
    request, label, audience = _audience(
        session, tools, draft, expected, key, order, contexts
    )
    frozen = encode(audience)
    say(f"Prepared for {label} · Review only. Nothing will be shared.")
    # read_current independently verifies the live head and grants before viewing.
    entries = state.registrations

    def current() -> None:
        name, latest = tools.resolve(request)
        check(name == label and encode(latest) == frozen)

    inspected: list[bytes] = []
    for index, k in enumerate(order, 1):
        association = items[k]
        role = LABELS[association["role"]]
        disclosure = audience["disclosures"][index - 1]
        ctx, intent = entries[association["evidence_ref"]["id"]]
        check(encode(ctx.body(intent)) == encode(state.resolve(association)))

        def grant(
            source: EvidenceContext, entry: RegistrationIntent, phase: str
        ) -> bool:
            current()
            check(
                identity(state.records, draft.scope, lab.root)
                == state.binding(draft.scope)["identity"]
            )
            return (
                session.policy(
                    "inspect_review_original",
                    encode(
                        dict(
                            review=json.loads(request),
                            audience=audience,
                            disclosure=disclosure,
                            item_id=k,
                            phase=phase,
                            registration=source.body(entry),
                        )
                    ),
                )
                is True
            )

        refresh()
        content = lab.read_current(ctx, intent, grant)
        title = f"Item {index} of {len(order)} · {role}"
        say(title)
        say(
            ("Paper scan" if ctx.origin_kind == "paper_scan" else "Supplied document")
            + " · "
            + state.resolve(association)["recorded_at"][:10]
        )
        _describe(contexts[k], order, disclosure["allowed_fields"], say)
        if tools.inspect(title, intent.media_type, content) is not True:
            say("Inspection incomplete. No review saved.")
            return "skip"
        inspected.append(
            encode(
                dict(
                    review=json.loads(request),
                    audience=audience,
                    disclosure=disclosure,
                    item_id=k,
                    phase="confirm",
                    registration=ctx.body(intent),
                )
            )
        )
    choice = (
        read("P. Prepare   R. Request revision   E. Edit   S. Skip   Enter to stop: ")
        .strip()
        .lower()
    )
    if choice in ("s", "e"):
        return "skip" if choice == "s" else "edit"
    if choice not in ("p", "r"):
        return "stop"
    reasons = {}
    if choice == "p":
        for role in _missing(draft):
            if role in suggestions:
                reasons[role] = suggestions[role]
                continue
            reason = read(
                f"{LABELS[role]} missing. Why can review proceed? (Enter to defer): "
            ).strip()
            if not reason:
                say("Deferred. No review saved.")
                return "skip"
            check(reason.isprintable())
            reasons[role] = text(reason)
    decision = "prepare" if choice == "p" else "revise"
    action = (
        "Confirm inspection and mark prepared"
        if choice == "p"
        else "Confirm inspection and request revision"
    )
    editable = bool(reasons.keys() & suggestions.keys())
    while True:
        for number, (role, reason) in enumerate(reasons.items(), 1):
            prefix = f"{number}. " if editable else ""
            say(f"{prefix}{LABELS[role]} · {reason}")
        if editable:
            say(
                "Check these explanations. Type a number to change one for this student only."
            )
        answer = read(f"{action} for {label}? [y/N] ").strip().lower()
        if answer in ("yes", "y"):
            break
        if editable and answer in {str(n) for n in range(1, len(reasons) + 1)}:
            role = tuple(reasons)[int(answer) - 1]
            replacement = read(
                f"{LABELS[role]} · New explanation (Enter to defer): "
            ).strip()
            if replacement:
                check(replacement.isprintable())
                reasons[role] = text(replacement)
                continue
        say("No review saved.")
        return "skip"
    change = draft.review(key, order, audience, reasons, decision)
    refresh()
    current()

    def authorize(action: str, body: bytes) -> bool:
        if action == "review_dossier" and not all(
            session.policy("inspect_review_original", receipt) is True
            for receipt in inspected
        ):
            return False
        result = session.policy(action, body)
        current()
        return result is True

    lab.commit_dossier(change, expected, authorize)
    say("Prepared. Nothing shared." if choice == "p" else "Revision requested.")
    return "saved"


def guided(
    session: Preparation,
    tools: ReviewTools,
    queue: tuple[PortfolioRow, ...],
    load: Callable[[str | None], tuple[State, tuple[PortfolioRow, ...]]],
    read: Callable[[str], str],
    say: Callable[[str], None],
    *,
    shared: bool = False,
) -> set[str]:
    suggestions = {}
    if shared:
        say(
            "For this list only. Leave out student names and private details. Each student still needs your approval."
        )
        for role, count in shared_gaps(queue).items():
            reason = read(
                f"{LABELS[role]} missing for {count}. Why can review proceed? (Enter to ask individually): "
            ).strip()
            if reason:
                check(reason.isprintable())
                suggestions[role] = text(reason)
    completed: set[str] = set()

    def summary() -> set[str]:
        say(f"Saved {len(completed)}. Left for later {len(queue) - len(completed)}.")
        return {r.key for r in queue} - completed

    for pos, initial in enumerate(queue, 1):
        while True:
            expected, rows = load(initial.key)
            row = next((r for r in rows if r.key == initial.key), None)
            if (
                not row
                or not row.destination
                or (row.name, row.course) != (initial.name, initial.course)
            ):
                say("Portfolio unavailable. Skipped.")
                break
            if row.status == "Reviewed":
                say("Already reviewed. Skipped.")
                break
            draft = row.destination.draft
            state = draft.state
            items = state.included(draft.scope)
            order = [
                k
                for section in ROLES
                for k, item in items.items()
                if item["section_id"] == section
            ]
            if "U" in row.queues:
                order = _saved_order(state.rows("preparation_review", draft.scope)[0])
                say(
                    "Sharing rules changed. Check who can see each item before confirming."
                )
            contexts = {
                c["item_ref"]["id"]: c
                for c in state.rows("assessment_context", draft.scope)
            }
            say(f"Review {pos} of {len(queue)} · {row.course} · {row.name}")
            for note in row.notes:
                say(note)
            if not order:
                say("Add evidence before review.")
                break

            def refresh() -> None:
                latest, all_rows = load(initial.key)
                check(
                    latest == expected
                    and any(r.signature() == row.signature() for r in all_rows)
                )

            for n, k in enumerate(order, 1):
                task = contexts.get(k, {}).get("task", {}).get("value", "Add details")
                say(f"{n}. {LABELS[items[k]['role']]} · " + task.replace("\n", " / "))
            choice = (
                read("I. Inspect   E. Edit details   S. Skip   Enter to stop: ")
                .strip()
                .lower()
            )
            if choice == "s":
                break
            if choice not in ("i", "e"):
                return summary()
            if choice == "i":
                if any(k not in contexts for k in order):
                    say("Add details to each item before inspection.")
                    continue
                if len(order) > 1:
                    numbers = read(
                        "Item order (Enter to accept, or list all numbers within section order): "
                    ).strip()
                    if numbers:
                        changed = select(numbers, tuple(order))
                        if len(changed) != len(order) or [
                            items[k]["section_id"] for k in changed
                        ] != [items[k]["section_id"] for k in order]:
                            say("Keep all items in their sections.")
                            continue
                        order = list(changed)
                use = suggestions if suggestions and _same_work(initial, draft) else {}
                if suggestions and not use:
                    say(
                        "Work changed. Enter explanations individually for this student."
                    )
                result = _inspect(
                    session,
                    tools,
                    draft,
                    expected,
                    order,
                    contexts,
                    read,
                    say,
                    refresh,
                    use,
                )
                if result == "stop":
                    return summary()
                if result != "edit":
                    if result == "saved":
                        completed.add(row.key)
                    break
            chosen = select(read("Item number to correct: "), tuple(order))
            if len(chosen) != 1:
                continue
            k = chosen[0]
            work = Work(draft, row.course, row.name, k, contexts.get(k), "")
            if items[k]["role"] == "student_response":
                edit_selected(session, expected, (work,), read, say, refresh)
            else:
                task = read("Assignment text (Enter to cancel): ").strip()
                if task and task.isprintable():
                    update = work.edit({"task": task})
                    if update and read(f"Save {task}? [y/N] ").strip().lower() in (
                        "yes",
                        "y",
                    ):
                        refresh()
                        session.lab.commit_dossier(
                            Change(encode(update)), expected, session.policy
                        )
            say("Review the current version before confirming.")
    return summary()
