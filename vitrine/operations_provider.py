"""Core v1 adapters for Vitrine readiness and teacher attention."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from pds_core.module_operations import (
    ModuleAttentionReport,
    ModuleAttentionSummary,
    ModuleOperationsNotice,
    ModuleOperationsRequest,
    ModuleOwnerActionRef,
    ModuleReadinessReport,
    validate_module_attention_report,
    validate_module_operations_request,
    validate_module_readiness_report,
)
from pds_core.workspace import WorkspaceRootError, inspect_workspace_root

from vitrine.attention import (
    _DEFINITION_BY_CODE,
    _SHARED_CONFLICT_CODE,
    VitrineAttentionNotice,
    VitrineAttentionReport,
    VitrineAttentionSummary,
    VitrineRequiredAttentionReport,
    evaluate_vitrine_required_attention,
)
from vitrine.constants import VITRINE_MODULE_ID
from vitrine.storage import audit_canonical_storage, vitrine_root

VITRINE_READINESS_WORKSPACE_REQUIRED: Final[str] = (
    "vitrine_readiness_workspace_required"
)
VITRINE_READINESS_WORKSPACE_UNAVAILABLE: Final[str] = (
    "vitrine_readiness_workspace_unavailable"
)
VITRINE_READINESS_WORKSPACE_NOT_WRITABLE: Final[str] = (
    "vitrine_readiness_workspace_not_writable"
)
VITRINE_READINESS_STORAGE_BLOCKED: Final[str] = "vitrine_readiness_storage_blocked"
VITRINE_READINESS_UNAVAILABLE: Final[str] = "vitrine_readiness_unavailable"
VITRINE_ATTENTION_WORKSPACE_REQUIRED: Final[str] = (
    "vitrine_attention_workspace_required"
)
VITRINE_ATTENTION_CLASS_SCOPE_UNSUPPORTED: Final[str] = (
    "vitrine_attention_class_scope_unsupported"
)


VITRINE_ATTENTION_YEAR_SCOPE_UNSUPPORTED: Final[str] = (
    "vitrine_attention_year_scope_unsupported"
)


def _validate_readiness(
    report: ModuleReadinessReport,
) -> ModuleReadinessReport:
    return validate_module_readiness_report(
        report,
        expected_module_id=VITRINE_MODULE_ID,
    )


def _validate_attention(
    report: ModuleAttentionReport,
) -> ModuleAttentionReport:
    return validate_module_attention_report(
        report,
        expected_module_id=VITRINE_MODULE_ID,
    )


def _readiness_unavailable(code: str, summary: str) -> ModuleReadinessReport:
    return _validate_readiness(
        ModuleReadinessReport(
            evaluation="unavailable",
            ready=None,
            notices=(ModuleOperationsNotice(code=code, summary=summary),),
        )
    )


def _readiness_blocked(code: str, summary: str) -> ModuleReadinessReport:
    return _validate_readiness(
        ModuleReadinessReport(
            evaluation="evaluated",
            ready=False,
            notices=(ModuleOperationsNotice(code=code, summary=summary),),
        )
    )


def _readiness_ready() -> ModuleReadinessReport:
    return _validate_readiness(
        ModuleReadinessReport(
            evaluation="evaluated",
            ready=True,
            notices=(),
        )
    )


def evaluate_vitrine_readiness(
    request: ModuleOperationsRequest,
    /,
) -> ModuleReadinessReport:
    """Evaluate workspace-level Vitrine operational readiness without mutation."""
    if not isinstance(request, ModuleOperationsRequest):
        raise TypeError("request must be a ModuleOperationsRequest.")
    validate_module_operations_request(request)

    if request.workspace_root is None:
        return _readiness_unavailable(
            VITRINE_READINESS_WORKSPACE_REQUIRED,
            "Vitrine readiness requires an explicit workspace.",
        )

    try:
        workspace = inspect_workspace_root(request.workspace_root)
    except WorkspaceRootError:
        return _readiness_unavailable(
            VITRINE_READINESS_WORKSPACE_UNAVAILABLE,
            "The requested workspace cannot be inspected safely for Vitrine readiness.",
        )

    if not workspace.exists or not workspace.is_dir:
        return _readiness_unavailable(
            VITRINE_READINESS_WORKSPACE_UNAVAILABLE,
            "The requested workspace is not an existing directory.",
        )
    if not workspace.is_writable:
        return _readiness_blocked(
            VITRINE_READINESS_WORKSPACE_NOT_WRITABLE,
            "Vitrine cannot operate normally because the requested workspace is not writable.",
        )

    try:
        namespace = vitrine_root(workspace.root)
        namespace.lstat()
    except FileNotFoundError:
        # A valid workspace in which Vitrine has never created canonical state is
        # ready to begin. Readiness is not a Portfolio-presence check.
        return _readiness_ready()
    except (OSError, WorkspaceRootError):
        return _readiness_unavailable(
            VITRINE_READINESS_UNAVAILABLE,
            "Vitrine readiness could not inspect its workspace namespace safely.",
        )

    try:
        issues = audit_canonical_storage(workspace.root)
    except (OSError, WorkspaceRootError):
        return _readiness_unavailable(
            VITRINE_READINESS_UNAVAILABLE,
            "Vitrine readiness could not inspect canonical state safely.",
        )

    if issues:
        return _readiness_blocked(
            VITRINE_READINESS_STORAGE_BLOCKED,
            "Vitrine canonical state requires owner review before normal operation.",
        )
    return _readiness_ready()


def _attention_unavailable(code: str, summary: str) -> ModuleAttentionReport:
    return _validate_attention(
        ModuleAttentionReport(
            evaluation="unavailable",
            summaries=(),
            notices=(ModuleOperationsNotice(code=code, summary=summary),),
        )
    )


def _map_notice(notice: VitrineAttentionNotice) -> ModuleOperationsNotice:
    return ModuleOperationsNotice(code=notice.code, summary=notice.summary)


def _map_summary(summary: VitrineAttentionSummary) -> ModuleAttentionSummary:
    action = summary.next_action
    return ModuleAttentionSummary(
        code=summary.code,
        label=summary.label,
        count=summary.count,
        class_id=None,
        work_ref=None,
        action=(
            None
            if action is None
            else ModuleOwnerActionRef(
                module_id=VITRINE_MODULE_ID,
                action_id=action.action_id,
            )
        ),
    )


def project_vitrine_attention_to_core(
    report: VitrineAttentionReport,
    /,
) -> ModuleAttentionReport:
    """Purely map one validated native attention report into Core v1."""
    if not isinstance(report, VitrineAttentionReport):
        raise TypeError("report must be a VitrineAttentionReport.")

    notices = tuple(_map_notice(item) for item in report.notices)
    if report.evaluation == "unavailable":
        return _validate_attention(
            ModuleAttentionReport(
                evaluation="unavailable",
                summaries=(),
                notices=notices,
            )
        )

    return _validate_attention(
        ModuleAttentionReport(
            evaluation="evaluated",
            summaries=tuple(_map_summary(item) for item in report.summaries),
            notices=notices,
        )
    )


def project_vitrine_required_attention_to_core(
    report: VitrineRequiredAttentionReport,
    /,
) -> ModuleAttentionReport:
    """Project only trusted owner categories; never copy arbitrary native strings."""
    unavailable = "vitrine_attention_unavailable"
    unavailable_text = "Vitrine attention could not be evaluated safely."
    if not isinstance(report, VitrineRequiredAttentionReport):
        return _attention_unavailable(unavailable, unavailable_text)
    if report.evaluation != "evaluated":
        return _attention_unavailable(unavailable, unavailable_text)

    summaries: list[ModuleAttentionSummary] = []
    partial = bool(report.notices)
    try:
        for item in report.summaries:
            if item.requirement_level != "required":
                continue
            if item.code == _SHARED_CONFLICT_CODE:
                signature = (
                    "Snapshot history requires integrity review",
                    "portfolios", "integrity", "inspect_snapshot_custody",
                )
            else:
                definition = _DEFINITION_BY_CODE.get(item.code)
                if (
                    definition is None
                    or definition.attention_class == "notice"
                    or item.code.startswith("vitrine_omission_")
                ):
                    partial = True
                    continue
                signature = (
                    definition.label, definition.count_unit,
                    definition.attention_class, definition.action_id,
                )
            label, unit, kind, action = signature
            if (
                (item.label, item.count_unit, item.attention_class) != (label, unit, kind)
                or item.next_action is None
                or item.next_action.action_id != action
                or type(item.count) is not int
                or item.count <= 0
            ):
                partial = True
                continue
            summaries.append(ModuleAttentionSummary(
                code=item.code, label=label, count=item.count,
                class_id=None, work_ref=None,
                action=ModuleOwnerActionRef(module_id=VITRINE_MODULE_ID, action_id=action),
            ))
        if partial and not summaries:
            return _attention_unavailable(unavailable, unavailable_text)
        return _validate_attention(ModuleAttentionReport(
            evaluation="evaluated",
            summaries=tuple(sorted(summaries, key=lambda value: value.code)),
            notices=(
                (ModuleOperationsNotice(
                    code="vitrine_attention_partial",
                    summary="Some Vitrine attention sources could not be evaluated safely.",
                ),)
                if partial else ()
            ),
        ))
    except (TypeError, ValueError):
        return _attention_unavailable(unavailable, unavailable_text)


def evaluate_vitrine_attention_for_core(
    request: ModuleOperationsRequest,
    /,
) -> ModuleAttentionReport:
    """Evaluate Vitrine attention under the deliberately bounded Core v1 scope."""
    if not isinstance(request, ModuleOperationsRequest):
        raise TypeError("request must be a ModuleOperationsRequest.")
    validate_module_operations_request(request)

    if request.class_id is not None:
        return _attention_unavailable(
            VITRINE_ATTENTION_CLASS_SCOPE_UNSUPPORTED,
            (
                "Vitrine Portfolio attention may span classes and cannot be safely "
                "reduced to the requested class; use unfiltered Vitrine attention."
            ),
        )
    if request.active_school_year is not None:
        return _attention_unavailable(
            VITRINE_ATTENTION_YEAR_SCOPE_UNSUPPORTED,
            "Vitrine Portfolio attention spans years; request unfiltered workspace attention.",
        )
    if request.workspace_root is None:
        return _attention_unavailable(
            VITRINE_ATTENTION_WORKSPACE_REQUIRED,
            "Vitrine attention requires an explicit workspace.",
        )

    try:
        workspace = inspect_workspace_root(request.workspace_root)
        if workspace.exists and workspace.is_dir:
            native = evaluate_vitrine_required_attention(Path(workspace.root))
            return project_vitrine_required_attention_to_core(native)
    except Exception:
        # This registered read-only boundary must not leak native diagnostics
        # or claim absence of required work after an unexpected failure.
        pass
    return _attention_unavailable(
        "vitrine_attention_unavailable",
        "Vitrine attention could not be evaluated safely.",
    )


__all__ = [
    "VITRINE_ATTENTION_CLASS_SCOPE_UNSUPPORTED",
    "VITRINE_ATTENTION_WORKSPACE_REQUIRED",
    "VITRINE_ATTENTION_YEAR_SCOPE_UNSUPPORTED",
    "VITRINE_READINESS_STORAGE_BLOCKED",
    "VITRINE_READINESS_UNAVAILABLE",
    "VITRINE_READINESS_WORKSPACE_NOT_WRITABLE",
    "VITRINE_READINESS_WORKSPACE_REQUIRED",
    "VITRINE_READINESS_WORKSPACE_UNAVAILABLE",
    "evaluate_vitrine_attention_for_core",
    "evaluate_vitrine_readiness",
    "project_vitrine_attention_to_core",
    "project_vitrine_required_attention_to_core",
]
