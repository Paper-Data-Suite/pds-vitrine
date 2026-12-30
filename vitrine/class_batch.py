"""Single reviewed class transaction. Keep preparation separate from authorization."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pds_core.rosters import StudentRecord

from vitrine.identity_state import project_identity_state
from vitrine.models import (
    ActorAttribution,
    Portfolio,
    PortfolioProfileBinding,
    VitrineRecord,
)
from vitrine.portfolio_setup import (
    CreatePortfolioForStudentRequest,
    PortfolioSetupLinkPreview,
    PortfolioSetupPlan,
    PortfolioSetupSubjectResolution,
    _assemble_plan,
    _clock,
    _student_snapshot,
    _validate_plan_shape,
    _validate_prospective_setup_state,
)
from vitrine.profile_state import project_profile_state
from vitrine.storage import (
    VitrineCurrentState,
    VitrineStoragePartialSuccessError,
    _validate_workflow_records,
)
from vitrine.storage.store import _commit_record_batch
from vitrine.subject_services import list_linkable_classes, list_roster_students


class ReviewChanged(ValueError):
    """No student records have been written."""


@dataclass
class Batch:
    begin: Callable[[], None]
    valid: Callable[[], bool]

    def save(
        self,
        root: Path,
        state: VitrineCurrentState,
        records: tuple[VitrineRecord, ...],
        check: Callable[[], bool],
        roster: Callable[[], bool],
    ) -> None:
        def guard(digest: str, combined: tuple[VitrineRecord, ...]) -> None:
            try:
                _validate_workflow_records(combined)
                verify(digest)
            except KeyboardInterrupt as exc:
                raise ReviewChanged from exc

        def verify(digest: str) -> None:
            self.begin()
            if (
                digest != state.state_sha256
                or not check()
                or not roster()
                or not self.valid()
            ):
                raise ReviewChanged

        _commit_record_batch(
            root,
            records,
            expected_state_revision=state.state_revision,
            registration=None,
            before_write=guard,
        )


def same_roster(
    root: Path, course: str, year: str, rows: tuple[StudentRecord, ...]
) -> bool:
    return (course, year) in list_linkable_classes(root) and list_roster_students(
        root, class_id=course, school_year=year
    ) == rows


def prepare_class(
    root: Path,
    state: VitrineCurrentState,
    records: tuple[VitrineRecord, ...],
    actor: ActorAttribution,
    targets: tuple[tuple[StudentRecord, str, CreatePortfolioForStudentRequest], ...],
) -> tuple[tuple[PortfolioSetupPlan, ...], tuple[VitrineRecord, ...]]:
    identity = project_identity_state(records)
    profiles = project_profile_state(records)
    plans = []
    additions: list[VitrineRecord] = []
    seen: set[str] = set()
    now = _clock()
    for row, subject, request in targets:
        ref = request.student_reference
        links = identity.current_links(subject)
        if (
            subject in seen
            or identity.current_subjects_for_reference(ref) != (subject,)
            or len(links) != 1
            or links[0].student_reference != ref
            or row.student_id != ref.student_id
            or row.class_id != ref.class_id
            or any(p.portfolio_subject_id == subject for p in profiles.portfolios)
        ):
            raise ReviewChanged
        seen.add(subject)
        link = links[0]
        snapshot = identity.latest_display_snapshot(link.subject_link_id)
        student = _student_snapshot(
            ref,
            first_name=row.first_name,
            last_name=row.last_name,
            period=row.period,
            preferred_name=row.extra_fields.get("preferred_name", "").strip() or None,
        )
        preview = PortfolioSetupLinkPreview(
            link.subject_link_id,
            ref,
            snapshot.display_name if snapshot else None,
            "resolvable",
            "existing",
        )
        resolution = PortfolioSetupSubjectResolution(
            ref, "resolvable", student, "resolved", (subject,), (preview,), ()
        )
        plan = _assemble_plan(root, request, state.state_revision, resolution, profiles)
        _validate_plan_shape(plan)
        if plan.subject_action != "reuse_existing" or request.profile_revision is None:
            raise ReviewChanged
        plans.append(plan)
        ids = plan.proposed_ids
        additions.extend(
            (
                Portfolio(
                    portfolio_id=ids.portfolio_id,
                    portfolio_subject_id=subject,
                    created_at=now,
                    created_by=actor,
                    title_snapshot=request.title_snapshot,
                ),
                PortfolioProfileBinding(
                    profile_binding_id=ids.profile_binding_id,
                    portfolio_id=ids.portfolio_id,
                    profile_revision=request.profile_revision,
                    bound_at=now,
                    bound_by=actor,
                    binding_reason="teacher_guided_setup",
                ),
            )
        )
    _validate_prospective_setup_state(records, tuple(additions))
    return tuple(plans), tuple(additions)


def interrupted_message(error: VitrineStoragePartialSuccessError) -> str:
    if error.pointer_published:
        return "The class was saved, but verification stopped. Reopen it and check the changes before continuing."
    return "The save was interrupted. The previous class view is still active. Ask for help recovering the workspace before trying again."
