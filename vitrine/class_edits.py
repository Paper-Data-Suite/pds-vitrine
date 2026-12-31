"""Review a shared change once, then authorize each portfolio independently."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import TextIO

from vitrine.class_batch import Batch, ReviewChanged, interrupted_message, same_roster
from vitrine.class_reflections import select
from vitrine.curation_services import (
    CurationAuthorityDecision,
    CurationAuthorityRequest,
    CurationWorkflowError,
    _authority,
    _clock,
    _id,
    _portfolio_context,
    _validate_targets,
    _validated_projections,
    create_annotation,
    revise_annotation,
    select_candidate_directly,
)
from vitrine.curation_state import project_curation_state
from vitrine.identity_state import project_identity_state
from vitrine.menu_interactions import confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import (
    ActorAttribution,
    ClassQualifiedStudentRef,
    CurationAnnotation,
    CurationTargetRef,
    Portfolio,
    PortfolioCandidate,
)
from vitrine.portfolio_setup import (
    PortfolioSetupProfileChoice,
    list_portfolio_setup_profiles,
)
from vitrine.profile_state import project_profile_state
from vitrine.storage import (
    VitrineStorageError,
    VitrineStoragePartialSuccessError,
    load_current_records_with_state,
)
from vitrine.subject_services import (
    list_linkable_classes,
    list_roster_students,
    observe_state_revision,
)


@dataclass(frozen=True)
class Edit:
    operation: str
    student: str
    subject: str
    portfolio: str
    binding: str
    section: str
    candidate: str | None
    annotation: str | None
    prior_revision: int | None
    content_sha256: str | None
    selection: str | None = None


Check = Callable[[str, int, tuple[str, ...], Edit | None], str | None]


@dataclass
class _Gate:
    edit: Edit
    actor: ActorAttribution
    revision: int
    check: Check

    def authorize(self, request: CurationAuthorityRequest) -> CurationAuthorityDecision:
        e = self.edit
        evidence = e.operation == "select_evidence"
        placing = e.operation == "place_evidence"
        operation = "place_selection" if placing else "direct_select" if evidence else "annotate"
        ok = (
            request.actor == self.actor
            and request.portfolio_id == e.portfolio
            and request.portfolio_subject_id == e.subject
            and request.profile_binding_id == e.binding
            and request.observed_state_revision == self.revision
            and request.operation == operation
            and request.selection_id == e.selection
            and placing == (e.selection is not None)
            and request.placement_id is None
            and request.candidate_id == (None if placing else e.candidate)
            and request.target_references
            == (
                ()
                if evidence
                else (CurationTargetRef(target_kind="section", target_id=e.section),)
            )
            and self.check(e.operation, self.revision, (e.student,), e)
        )
        return CurationAuthorityDecision(
            outcome="allowed" if ok else "denied", authority_reference=ok or None
        )


class _Changed(Exception):
    pass


def review_edits(
    root: Path,
    course: str,
    year: str,
    profile: PortfolioSetupProfileChoice,
    operation: str,
    actor: ActorAttribution,
    check: Check,
    shared: dict[tuple[PortfolioSetupProfileChoice, str], str],
    *,
    alternatives: bool = False,
    batch: Batch | None = None,
    input_fn: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
    def say(line: str) -> None:
        print(line, file=output)

    def read(prompt: str) -> str:
        try:
            return input_fn(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            return ""

    actions = {
        "add_guidance": "ADD GUIDANCE",
        "edit_guidance": "UPDATE GUIDANCE",
        "select_evidence": "SELECT EVIDENCE",
    }
    phrase = actions[operation]
    evidence = operation == "select_evidence"
    rows = list_roster_students(root, class_id=course, school_year=year)
    ids = tuple(r.student_id for r in rows)
    counts = Counter(ids)
    state, records = load_current_records_with_state(root)
    revision = state.state_revision

    def visible() -> bool:
        return (
            check("review_" + operation, revision, ids, None) is not None
            and observe_state_revision(root) == revision
            and (course, year) in list_linkable_classes(root)
            and list_roster_students(root, class_id=course, school_year=year) == rows
        )

    stop = "Access or class details changed. Reopen this class to continue."
    if not visible() or profile not in list_portfolio_setup_profiles(
        root, purpose_kind=profile.purpose_kind
    ):
        say(stop)
        return
    sections = tuple(s for s in profile.sections if s.obligation != "prohibited")
    for i, s in enumerate(sections, 1):
        say(f"{i}. {s.label}")
    chosen = select(read("Choose a section or press Enter to cancel: "), sections)
    if len(chosen) != 1:
        return
    section = chosen[0]
    targets = (CurationTargetRef(target_kind="section", target_id=section.section_id),)
    old = content = ""
    if not evidence:
        say(
            "Use general instructions only. Leave out names, grades and personal feedback."
        )
        if operation == "edit_guidance":
            old = read("Current shared instructions to replace (exact text): ")
            if not old or not old.isprintable():
                return
        key = (profile, section.section_id)
        if key in shared:
            say("Type /reuse to review your last instructions for this section.")
        content = read("New instructions (Enter cancels): ")
        if content.casefold() == "/reuse":
            content = shared.get(key, "")
        if not content or content == old:
            return
        if not content.isprintable() or len(content) > 1200:
            say("Use one line of up to 1,200 characters.")
            return
    if not visible():
        say(stop)
        return
    identity = project_identity_state(records)
    profiles = project_profile_state(records)
    curation = project_curation_state(records)
    available = []
    for row in rows:
        sid = row.student_id
        ref = ClassQualifiedStudentRef(
            class_id=course, school_year=year, student_id=sid
        )
        subjects = identity.current_subjects_for_reference(ref)
        if (
            row.class_id != course
            or counts[sid] != 1
            or len(subjects) != 1
            or len(identity.current_links(subjects[0])) != 1
        ):
            continue
        subject = subjects[0]
        portfolios = [
            p
            for p in records
            if isinstance(p, Portfolio)
            and p.portfolio_subject_id == subject
            and (active := profiles.active_binding(p.portfolio_id)) is not None
            and active.profile_revision == profile.reference
        ]
        if len(portfolios) != 1:
            continue
        p = portfolios[0]
        pid = p.portfolio_id
        binding = profiles.active_binding(pid)
        if not binding or binding.profile_revision != profile.reference:
            continue
        bid = binding.profile_binding_id
        candidate = None
        prior = None
        if evidence:
            matches = [
                c
                for c in records
                if isinstance(c, PortfolioCandidate)
                and c.portfolio_id == pid
                and c.portfolio_subject_id == subject
                and c.profile_binding_id == bid
                and section.section_id in c.eligible_section_ids
            ]
            if not matches or (len(matches) > 1) != alternatives:
                continue
            if any(c.condition_state != "ready_for_consideration" for c in matches):
                continue
            if any(
                a.candidate_id in {c.candidate_id for c in matches}
                for a in curation.active_selections(portfolio_id=pid)
            ):
                continue
            if len({c.display_snapshot.strip().casefold() for c in matches}) != len(
                matches
            ):
                continue
            candidate = matches[0]
        else:
            notes = [
                n
                for n in curation.annotations
                if n.portfolio_id == pid
                and n.profile_binding_id == bid
                and n.target_references == targets
                and n.purpose == "curator_context"
                and n.target_scope == "section"
                and curation.annotation_heads(n.annotation_id) == (n,)
            ]
            if any(n.content == content for n in notes):
                continue
            if old:
                same = [
                    n
                    for n in notes
                    if n.content == old
                    and n.author == actor
                    and n.content_format == "plain_text"
                    and n.intended_presentation_class is None
                ]
                if len(same) != 1:
                    continue
                prior = same[0]
        edit = Edit(
            operation,
            sid,
            subject,
            pid,
            bid,
            section.section_id,
            candidate.candidate_id if candidate else None,
            prior.annotation_id if prior else None,
            prior.annotation_revision if prior else None,
            sha256(content.encode()).hexdigest() if content else None,
        )
        label = f"{row.first_name} {row.last_name} ({sid}) · {p.title_snapshot or 'Untitled'}"
        if candidate:
            group = []
            for item in matches:
                choice = replace(edit, candidate=item.candidate_id)
                if check("preview_" + operation, revision, (sid,), choice):
                    group.append((choice, label + " · " + item.display_snapshot))
            if len(group) == len(matches):
                available.extend(group)
        elif check("preview_" + operation, revision, (sid,), edit):
            available.append((edit, label))

    def current(items: tuple[tuple[Edit, str], ...]) -> bool:
        return (
            all(
                check("preview_" + operation, revision, (e.student,), e)
                for e, _ in items
            )
            and visible()
        )

    if not current(tuple(available)):
        say(stop)
        return
    if alternatives:
        say("Choose one item per student. Leave out anyone you want to revisit.")
    elif len(rows) != len(available):
        say("Only matching students are listed. Check other portfolios individually.")
    if not available:
        say("No matching changes to make.")
        return
    for i, (_, label) in enumerate(available, 1):
        say(f"{i}. {label}")
    raw = read(
        "Item numbers (1,3) or Enter to cancel: "
        if alternatives
        else "Numbers (1,3), ALL listed students, or Enter to cancel: "
    )
    changes = select(raw, tuple(available))
    if alternatives and (
        raw.casefold() == "all" or len({e.student for e, _ in changes}) != len(changes)
    ):
        say("Nothing saved. Choose just one item per student by number.")
        return
    if not changes:
        return

    def review() -> None:
        if not current(changes):
            raise _Changed
        if batch is not None and not evidence:
            say("These changes will be saved together for the selected students.")
        say(f"{course} · {year} · {profile.label} · {section.label}")
        if old:
            say(f"Replace only this text — {old}")
        say(
            content
            or "Select these items for review. Nothing will be placed or shared."
        )
        for _, label in changes:
            say(label)

    try:
        if not confirm_exact_phrase(
            expected_phrase=phrase,
            input_fn=input_fn,
            output=output,
            clear_fn=clear_fn,
            render_review=review,
        ):
            return
    except _Changed:
        say(stop)
        return
    if batch is not None and not evidence:
        try:
            checked_profiles, checked_curation = _validated_projections(records)
            contexts = []
            additions = []
            for edit, _ in changes:
                ctx = _portfolio_context(
                    records,
                    revision,
                    checked_profiles,
                    checked_curation,
                    edit.portfolio,
                )
                _validate_targets(ctx, targets)
                contexts.append((ctx, edit))
                if edit.annotation:
                    heads = checked_curation.annotation_heads(edit.annotation)
                    if (
                        len(heads) != 1
                        or heads[0].annotation_revision != edit.prior_revision
                        or heads[0].author != actor
                        or heads[0].content != old
                    ):
                        raise ReviewChanged
                    prior_note = heads[0]
                    note = replace(
                        prior_note,
                        annotation_revision=prior_note.annotation_revision + 1,
                        predecessor_annotation_revision=prior_note.annotation_revision,
                        content=content,
                        created_at=_clock(),
                    )
                else:
                    note = CurationAnnotation(
                        annotation_id=_id("annotation"),
                        annotation_revision=1,
                        portfolio_id=edit.portfolio,
                        portfolio_subject_id=edit.subject,
                        profile_binding_id=edit.binding,
                        profile_revision=profile.reference,
                        purpose="curator_context",
                        target_scope="section",
                        target_references=targets,
                        author=actor,
                        created_at=_clock(),
                        language="en",
                        content_format="plain_text",
                        content=content,
                    )
                additions.append(note)
            _validated_projections((*records, *additions))

            def allowed() -> bool:
                if not current(changes):
                    return False
                for context, item in contexts:
                    _authority(
                        _Gate(item, actor, revision, check),
                        context,
                        actor,
                        "annotate",
                        targets=targets,
                    )
                return True

            batch.save(
                root,
                state,
                tuple(additions),
                allowed,
                lambda: same_roster(root, course, year, rows),
            )
        except (ReviewChanged, CurationWorkflowError):
            say(
                "Nothing saved for this class. Check access and the class list, then review again."
            )
        except VitrineStoragePartialSuccessError as error:
            say(interrupted_message(error))
        except (ValueError, RuntimeError, OSError, VitrineStorageError):
            say("Save could not be verified. Check this class before retrying.")
        else:
            shared[key] = content
            say(f"{len(changes)} saved · 0 still to check")
        return
    saved = 0
    for edit, _ in changes:
        if not current(((edit, ""),)):
            say(stop)
            break
        gate = _Gate(edit, actor, revision, check)
        try:
            if edit.candidate:
                result = select_candidate_directly(
                    root,
                    portfolio_id=edit.portfolio,
                    candidate_id=edit.candidate,
                    selected_by=actor,
                    proposed_section_ids=(edit.section,),
                    expected_state_revision=revision,
                    authority_gate=gate,
                )
            elif edit.annotation and edit.prior_revision:
                result = revise_annotation(
                    root,
                    portfolio_id=edit.portfolio,
                    annotation_id=edit.annotation,
                    expected_annotation_revision=edit.prior_revision,
                    author=actor,
                    content=content,
                    expected_state_revision=revision,
                    authority_gate=gate,
                )
            else:
                result = create_annotation(
                    root,
                    portfolio_id=edit.portfolio,
                    purpose="curator_context",
                    target_scope="section",
                    target_references=targets,
                    author=actor,
                    content=content,
                    expected_state_revision=revision,
                    authority_gate=gate,
                )
        except (
            CurationWorkflowError,
            VitrineStorageError,
            ValueError,
            RuntimeError,
            OSError,
        ):
            say("Stopped. Check the remaining portfolios before retrying.")
            break
        revision = result.state_revision
        saved += 1
        if not evidence:
            shared[key] = content
    say(f"{saved} saved · {len(changes) - saved} still to check")
