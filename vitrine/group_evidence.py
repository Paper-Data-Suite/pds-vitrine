"""Shared evidence choices and read-only next steps for authenticated classes."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from typing import TextIO

from vitrine.class_batch import Batch, ReviewChanged, same_roster
from vitrine.class_edits import Edit, _Gate
from vitrine.class_readiness import inspect_context
from vitrine.class_reflections import select
from vitrine.curation_services import (
    CurationWorkflowError,
    _Context,
    _direct_selection_records,
    _placement_records,
    _pointer_for_section,
    _portfolio_context,
    _require_current_placement_target,
    _require_current_source,
    _require_fresh_selection_intent,
    _validated_projections,
)
from vitrine.group_editions import BuildChoice, build_group, prepare_choice
from vitrine.group_packets import PacketItem, packet_item, prepare_packets
from vitrine.identity_state import collect_identity_state_issues, project_identity_state
from vitrine.menu_interactions import confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import (
    ActorAttribution,
    ClassQualifiedStudentRef,
    PortfolioCandidate,
    VitrineRecord,
)
from vitrine.portfolio_setup import PortfolioSetupProfileChoice, _choices
from vitrine.storage import VitrineStorageError, load_current_records_with_state
from vitrine.subject_services import list_roster_students
from vitrine.teacher_session import TeacherSession
from vitrine.workflow_context import VitrineWorkflowDependencies


@dataclass(frozen=True)
class Option:
    ref: ClassQualifiedStudentRef
    context: _Context
    candidate: PortfolioCandidate
    edit: Edit
    label: str
    single: bool


def review_group(
    session: TeacherSession,
    group: tuple[tuple[str, str], ...],
    profile: PortfolioSetupProfileChoice,
    *,
    packing: bool = False,
    building: bool = False,
    dependencies: VitrineWorkflowDependencies | None = None,
    readiness: bool,
    placing: bool,
    read: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
    def say(line: str) -> None:
        print(line, file=output)

    root = session._root
    login = session._login
    if login is None:
        raise ReviewChanged
    actor = ActorAttribution(
        actor_kind="authorized_adult",
        actor_id=login.principal,
        owning_system="local",
        role_snapshot="teacher",
    )
    operation = "place_evidence" if placing else "select_evidence"
    preview = "preview_" + operation
    section = ""
    heading = "Build or update student editions" if building else "Portfolio readiness"
    if building and (dependencies is None or not dependencies.snapshot_gate_configured):
        say(
            "Building is unavailable. Check portfolio permissions. Choose 5 to review readiness."
        )
        return
    packets: list[PacketItem] = []
    if packing:
        heading = "Prepare class print packets"
        if session._packet_directory is None:
            say("A private print folder is required. Choose 5 to check readiness.")
            return
    editions: list[BuildChoice] = []
    if not readiness:
        sections = tuple(s for s in profile.sections if s.obligation != "prohibited")
        for i, s in enumerate(sections, 1):
            say(f"{i}. {s.label}")
        picked = select(read("Choose a section or press Enter to cancel: "), sections)
        if len(picked) != 1:
            return
        section = picked[0].section_id
        heading = (
            "Place selected work · " if placing else "Select evidence · "
        ) + picked[0].label
    state, records = load_current_records_with_state(root)
    revision = state.state_revision
    profiles, curation = _validated_projections(records)
    if profile not in _choices(profiles):
        raise ReviewChanged
    identity = project_identity_state(records)
    if collect_identity_state_issues(identity):
        raise ReviewChanged
    rosters = {
        (c, y): list_roster_students(root, class_id=c, school_year=y) for c, y in group
    }
    window: list[tuple[int, int]] = []
    batch = session._batch(window)

    def unchanged() -> bool:
        return all(same_roster(root, c, y, rows) for (c, y), rows in rosters.items())

    def scope(at: int = revision) -> bool:
        for (c, y), rows in rosters.items():
            if not session._decision(c, y, "list_class", at, window=window):
                return False
            if not session._decision(
                c, y, "list_setup", at, profile=profile, window=window
            ):
                return False
            if not session._decision(
                c,
                y,
                "review_readiness" if readiness else "review_" + operation,
                at,
                tuple(r.student_id for r in rows),
                profile=profile,
                window=window,
            ):
                return False
            if (building or packing) and not session._decision(
                c,
                y,
                "review_packets" if packing else "review_editions",
                at,
                tuple(r.student_id for r in rows),
                profile=profile,
                window=window,
            ):
                return False
        return True

    def permit(
        ref: ClassQualifiedStudentRef, action: str, edit: Edit, at: int = revision
    ) -> str | None:
        return session._decision(
            ref.class_id,
            ref.school_year,
            action,
            at,
            (ref.student_id,),
            edit=edit,
            profile=profile,
            window=window,
        )

    if not scope():
        raise ReviewChanged
    visible: list[tuple[ClassQualifiedStudentRef, str, Edit]] = []
    options: list[Option] = []
    report = []
    active = {a.candidate_id: a for a in curation.active_selections()}
    placed = {p.selection_id for p in curation.active_placements()}
    # A piece can fit both Baseline and Later Work. Follow the accepted intent.
    intended = {
        proposal.selection_proposal_id
        for proposal in curation.proposals
        if proposal.proposed_section_ids == (section,)
    }
    targets = {
        decision.resulting_selection_id
        for decision in curation.decisions
        if decision.decision == "accepted"
        and decision.selection_proposal_id in intended
    }
    for (course, year), rows in rosters.items():
        reasons: dict[str, list[str]] = defaultdict(list)
        counts = Counter(r.student_id for r in rows)
        for row in rows:
            sid = row.student_id
            ref = ClassQualifiedStudentRef(
                class_id=course, school_year=year, student_id=sid
            )
            name = f"{row.first_name} {row.last_name} ({sid})"
            subject = identity.current_subject_for_reference(ref)
            if (
                row.class_id != course
                or counts[sid] != 1
                or not subject
                or len(identity.current_links(subject)) != 1
            ):
                reasons["Check student links"].append(name)
                continue
            owned = [
                p for p in profiles.portfolios if p.portfolio_subject_id == subject
            ]
            matches = [
                (p, b)
                for p in owned
                if (b := profiles.active_binding(p.portfolio_id))
                and b.profile_revision == profile.reference
            ]
            if len(matches) != 1:
                reasons[
                    "Check portfolio setup" if owned else "Create portfolio"
                ].append(name)
                continue
            p, b = matches[0]
            pid = p.portfolio_id
            ctx = _portfolio_context(records, revision, profiles, curation, pid)
            if readiness:
                detail = Edit(
                    "portfolio_readiness",
                    sid,
                    subject,
                    pid,
                    b.profile_binding_id,
                    "",
                    None,
                    None,
                    None,
                    None,
                )
                if not permit(ref, "portfolio_readiness", detail):
                    reasons["Access unavailable"].append("")
                    continue
                visible.append((ref, "portfolio_readiness", detail))
                try:
                    status, completion = inspect_context(root, ctx)
                    if packing and status.complete:
                        packet = packet_item(
                            session._packet_directory,
                            ref,
                            name,
                            detail,
                            completion,
                            records,
                        )
                        if packet is None:
                            reasons["Check student copy individually"].append(name)
                            continue
                        if not permit(ref, "preview_packet", packet.edit):
                            reasons["Access unavailable"].append("")
                            continue
                        visible.append((ref, "preview_packet", packet.edit))
                        packet.checked_pdf(root)
                        packets.append(packet)
                        reasons["Ready for packet"].append(name)
                        continue
                    if building and dependencies and status.buildable:
                        choice = prepare_choice(
                            root,
                            ref,
                            row,
                            detail,
                            status,
                            revision,
                            dependencies,
                            permit,
                        )
                        if choice is None:
                            reasons["Review build options individually"].append(name)
                            continue
                        editions.append(choice)
                        visible.append((ref, "preview_edition", choice.edit))
                    reasons[status.action].append(name)
                except (ValueError, RuntimeError, OSError, VitrineStorageError):
                    reasons["Check portfolio individually"].append(name)
                continue
            items = [
                item
                for item in curation.candidates
                if item.portfolio_id == pid
                and item.portfolio_subject_id == subject
                and item.profile_binding_id == b.profile_binding_id
                and item.profile_revision == profile.reference
                and section in item.eligible_section_ids
            ]
            if placing:
                selected_items = [
                    item
                    for item in items
                    if item.candidate_id in active
                    and active[item.candidate_id].selection_id in targets
                ]
                items = [
                    item
                    for item in selected_items
                    if active[item.candidate_id].selection_id not in placed
                ]
                if not items:
                    reasons[
                        "Already placed"
                        if selected_items
                        else "No selected work for this section"
                    ].append(name)
                    continue
            if not items:
                reasons["No matching work"].append(name)
                continue
            choices = []
            for item in items:
                pointer = _pointer_for_section(ctx, section) if placing else None
                edit = Edit(
                    operation,
                    sid,
                    subject,
                    pid,
                    b.profile_binding_id,
                    section,
                    item.candidate_id,
                    None,
                    pointer.pointer_revision if pointer else None,
                    None,
                    active[item.candidate_id].selection_id if placing else None,
                )
                if not permit(ref, preview, edit):
                    break
                choices.append(
                    Option(
                        ref,
                        ctx,
                        item,
                        edit,
                        f"{course} · {year} · {name} — {item.display_snapshot}",
                        len(items) == 1,
                    )
                )
            if len(choices) != len(items):
                reasons["Access unavailable"].append("")
                continue
            visible.extend((ref, preview, opt.edit) for opt in choices)
            if not placing and any(item.candidate_id in active for item in items):
                reasons["Already selected"].append(name)
                continue
            if any(
                item.condition_state != "ready_for_consideration" for item in items
            ) or len(
                {item.display_snapshot.strip().casefold() for item in items}
            ) != len(items):
                reasons["Review individually"].append(name)
                continue
            try:
                for item in items:
                    _require_current_source(root, item)
                    if placing:
                        _require_current_placement_target(
                            ctx,
                            item,
                            active[item.candidate_id],
                            section,
                            stage="placement",
                        )
                        continue
                    _require_fresh_selection_intent(
                        ctx, item, (section,), (), stage="direct_selection"
                    )
            except CurationWorkflowError:
                reasons["Check source or section"].append(name)
                continue
            options.extend(choices)
            reasons["One match" if len(items) == 1 else "Choose one"].append(name)
        report.append((course, year, reasons))

    def current() -> bool:
        return (
            scope()
            and all(permit(ref, action, edit) for ref, action, edit in visible)
            and unchanged()
            and batch.valid()
        )

    def refresh() -> None:
        batch.begin()
        if load_current_records_with_state(root)[0] != state or not current():
            raise ReviewChanged

    refresh()
    say(heading + " · " + profile.label)
    for c, y, groups in report:
        say(f"{c} · {y}")
        for reason, names in groups.items():
            say(f"  {len(names)} · {reason}")
            if (readiness or placing) and reason not in (
                "One match",
                "Choose one",
                "Already placed",
                "Ready for packet",
                "Complete",
                "Ready to build",
                "Ready to update",
                "Access unavailable",
            ):
                say("    " + ", ".join(names))
    if packing:

        def authorize_packets(items: tuple[PacketItem, ...]) -> None:
            refresh()
            if (
                not all(permit(i.ref, "prepare_packet", i.edit) for i in items)
                or not batch.valid()
                or not unchanged()
                or load_current_records_with_state(root)[0] != state
            ):
                raise ReviewChanged

        prepare_packets(
            root, tuple(packets), refresh, authorize_packets, read, output, clear_fn
        )
        return
    if building and dependencies:

        def authorize(choice: BuildChoice, at: int, preview_only: bool) -> bool:
            ref = choice.ref
            if not scope(at) or not permit(
                ref, "portfolio_readiness", choice.detail, at
            ):
                return False
            if preview_only:
                edit = replace(
                    choice.edit, operation="preview_edition", content_sha256=None
                )
                if not permit(ref, "preview_edition", edit, at):
                    return False
            elif not (
                permit(ref, "preview_edition", choice.edit, at)
                and permit(ref, "build_edition", choice.edit, at)
            ):
                return False
            return unchanged() and batch.valid()

        build_group(
            root,
            tuple(editions),
            revision,
            actor,
            dependencies,
            refresh,
            authorize,
            batch.begin,
            read,
            output,
            clear_fn,
        )
        return
    if readiness:
        say(
            "Read only. Selected work still needs placement before it can appear in a portfolio."
        )
        return
    if not options:
        say("No new items available for this section.")
        return
    for i, opt in enumerate(options, 1):
        say(f"{i}. {'Single' if opt.single else 'Choose'} · {opt.label}")
    raw = read(
        "ALL for single matches only, or item numbers (1,3). Enter cancels: "
    ).strip()
    chosen = (
        tuple(o for o in options if o.single)
        if raw.casefold() == "all"
        else select(raw, tuple(options))
    )
    if not chosen or len({o.ref for o in chosen}) != len(chosen):
        say("Nothing saved. Choose at most one item per student by number.")
        return

    details = False

    def toggle(response: str) -> bool:
        nonlocal details
        if response.strip().casefold() != "d":
            return False
        details = not details
        return True

    def review() -> None:
        refresh()
        say(f"{heading} · {len(chosen)} items")
        say(profile.label)
        for c, y in group:
            selected = [
                o for o in chosen if (o.ref.class_id, o.ref.school_year) == (c, y)
            ]
            say(
                f"{c} · {y} · {len(selected)} selected of {len(rosters[c, y])} students"
            )
            if details:
                for option in selected:
                    say(option.label)
        say("D. Hide details" if details else "D. Review students and work")
        if placing:
            say("Adds work to the end of this section. Nothing is published or shared.")
            return
        say("This selects work for review. Nothing is placed or shared.")

    if not confirm_exact_phrase(
        expected_phrase="PLACE WORK" if placing else "SELECT EVIDENCE",
        input_fn=read,
        output=output,
        clear_fn=clear_fn,
        render_review=review,
        handle_review_action=toggle,
    ):
        return
    refresh()
    additions: list[VitrineRecord] = []
    for opt in chosen:

        def check(
            action: str,
            rev: int,
            ids: tuple[str, ...],
            item: Edit | None,
            choice: Option = opt,
        ) -> str | None:
            if (
                rev != revision
                or ids != (choice.ref.student_id,)
                or item != choice.edit
            ):
                return None
            return permit(choice.ref, action, choice.edit)

        gate = _Gate(opt.edit, actor, revision, check)
        if placing:
            selection = active[opt.candidate.candidate_id]
            additions.extend(
                _placement_records(
                    opt.context,
                    selection.selection_id,
                    section,
                    actor,
                    opt.edit.prior_revision,
                    gate,
                )
            )
            continue
        additions.extend(
            _direct_selection_records(
                root,
                opt.context,
                opt.candidate.candidate_id,
                actor,
                (section,),
                gate,
            )
        )

    def final_check() -> bool:
        if not scope():
            return False
        for option in chosen:
            if not permit(option.ref, preview, option.edit):
                return False
        for option in chosen:
            if not permit(option.ref, operation, option.edit):
                return False
        for option in chosen:
            _require_current_source(root, option.candidate)
        return True

    # Preserve the validity windows for the authority references in the prepared records.
    Batch(lambda: None, batch.valid).save(
        root, state, tuple(additions), final_check, unchanged
    )
    verb = "Placed" if placing else "Selected"
    noun = "item" if len(chosen) == 1 else "items"
    say(f"{verb} {len(chosen)} {noun}. Choose 5 to check readiness.")
