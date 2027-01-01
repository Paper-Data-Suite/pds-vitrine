"""Select a local packet format once per reviewed revision."""

from types import MappingProxyType

from . import dossier_packet_v1 as v1
from .dossier_records import Body, Projection, check, digest, link

# Keep teacher-facing preview labels independent of frozen renderer tables.
FIELDS = v1.FIELDS.copy()
LABELS = v1.LABELS.copy()
DEFAULT_RENDERER = v1.RENDERER
_RENDERERS = MappingProxyType({v1.RENDERER: v1.render})


def _pinned(state: Projection, scope: Body) -> str | None:
    reviews = state.rows("preparation_review", scope)
    check(len(reviews) == 1)
    ref = link(reviews[0])
    previous = [
        row["plan"]
        for row in state.rows("packet_export", scope)
        if row["plan"]["companion"]["review_ref"] == ref
    ]
    check(len(previous) <= 1)
    return previous[0]["renderer"] if previous else None


def _render(
    state: Projection, scope: Body, version: str
) -> tuple[Body, dict[str, bytes]]:
    if not isinstance(version, str) or version not in _RENDERERS:
        raise ValueError("Unsupported dossier packet format.")
    plan, pages = _RENDERERS[version](state, scope)
    check(plan["renderer"] == version)
    return plan, pages


def render(state: Projection, scope: Body) -> tuple[Body, dict[str, bytes]]:
    version = _pinned(state, scope)
    return _render(state, scope, DEFAULT_RENDERER if version is None else version)


def receipt(state: Projection, scope: Body, version: str) -> Body:
    # Replay receives the projection immediately before this export. Never
    # accept a second format for the same review or consult today's default.
    check(_pinned(state, scope) is None)
    plan, _ = _render(state, scope, version)
    return dict(plan=plan, seal_sha256=digest(plan))
