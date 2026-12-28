"""Presentation-independent wrappers over the released Core workspace API."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

from pds_core.workspace import (
    WorkspaceRootError,
    WorkspaceStatus,
    clear_saved_workspace_root,
    ensure_workspace_root,
    inspect_workspace_root,
    load_workspace_config,
    save_workspace_root,
)


@dataclass(frozen=True, slots=True)
class WorkspaceMutationResult:
    """Result of one explicit workspace mutation."""

    root: Path
    created: bool
    saved: bool


def show_workspace(explicit_root: str | Path | None = None) -> WorkspaceStatus:
    """Inspect the Core-owned workspace without creating or changing it."""
    return inspect_workspace_root(explicit_root)


def validate_workspace(
    explicit_root: str | Path | None = None,
) -> WorkspaceMutationResult:
    """Validate or create the resolved Core workspace without saving a preference."""
    before = inspect_workspace_root(explicit_root)
    root = ensure_workspace_root(before.root, create=True)
    return WorkspaceMutationResult(root=root, created=not before.exists, saved=False)


def set_workspace(path: str | Path) -> WorkspaceMutationResult:
    """Validate/create and save a Core-owned workspace root."""
    before = inspect_workspace_root(path)
    root = ensure_workspace_root(before.root, create=True)
    saved_root = save_workspace_root(root)
    return WorkspaceMutationResult(
        root=saved_root,
        created=not before.exists,
        saved=True,
    )


def reset_workspace() -> bool:
    """Clear only the saved Core workspace preference."""
    return clear_saved_workspace_root()


__all__ = [
    "WorkspaceMutationResult",
    "WorkspaceReview",
    "WorkspaceRootError",
    "WorkspaceStatus",
    "reset_workspace",
    "set_workspace",
    "show_workspace",
    "validate_workspace",
]


@dataclass(frozen=True)
class WorkspaceReview:
    """State displayed before a literal SET, RESET or CREATE confirmation."""

    action: str
    path: str | None
    current: WorkspaceStatus
    saved: Path | None
    target: WorkspaceStatus | None
    guarded: tuple[str, str] | None

    @classmethod
    def capture(cls, action: str, path: str | None = None) -> WorkspaceReview:
        if action not in {"create", "set", "reset"} or (action == "set") != (
            path is not None
        ):
            raise WorkspaceRootError("Invalid workspace review request.")
        current = show_workspace()
        saved = load_workspace_config().workspace_root
        target = show_workspace(path) if path is not None else None
        guarded = None
        if action in {"set", "reset"}:
            try:
                commit = import_module("pds_core.classroom_workspace_commit")
            except ModuleNotFoundError as exc:
                if (
                    exc.name != "pds_core.classroom_workspace_commit"
                    or version("pds-core") != "0.6.6"
                ):
                    raise WorkspaceRootError(
                        "Core workspace protection is unavailable. No changes made."
                    ) from exc
                # Pre-guard Core uses the explicit snapshot comparison below.
            else:
                prefs = import_module("pds_core.classroom_workspace_preference")
                change = prefs.WorkspacePreferenceChange(action, path)
                try:
                    plan = commit.plan_guarded_workspace_preference_change(change)
                    guarded = (plan.current_state_token, plan.candidate_state_token)
                except prefs.WorkspacePreferencePlanError as exc:
                    raise WorkspaceRootError(
                        "Cannot safely review this preference."
                    ) from exc
        return cls(action, path, current, saved, target, guarded)

    def apply(self) -> str:
        action, path = self.action, self.path
        if self != self.capture(action, path):
            raise WorkspaceRootError("Workspace changed. Review the selection again.")
        if action == "create":
            result = validate_workspace(self.current.root)
            label = "Created" if result.created else "Validated"
            return f"{label}: {result.root}"
        if self.guarded is not None:
            commit = import_module("pds_core.classroom_workspace_commit")
            prefs = import_module("pds_core.classroom_workspace_preference")
            try:
                receipt = commit.commit_guarded_workspace_preference_change(
                    prefs.WorkspacePreferenceChange(action, path),
                    expected_current_state_token=self.guarded[0],
                    expected_candidate_state_token=self.guarded[1],
                    confirmed=True,
                )
            except commit.WorkspacePreferenceCommitError as exc:
                raise WorkspaceRootError(
                    "Workspace change could not be confirmed. Inspect settings before retrying."
                ) from exc
            if receipt.outcome == "no_change":
                return "Saved workspace preference unchanged."
        elif action == "set" and self.target is not None:
            set_workspace(self.target.root)
        elif action == "reset":
            if not reset_workspace():
                return "No saved workspace preference was set."
        else:
            raise WorkspaceRootError("Unrecognized workspace operation.")
        if self.target is not None:
            return f"Saved: {self.target.root}"
        return "Cleared saved workspace preference."
