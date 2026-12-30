"""Shared dependency context for direct and teacher-facing workflows."""

from __future__ import annotations

from dataclasses import dataclass, field

from pds_core.publication_compatibility import (
    PublicationProducerRegistry,
    build_publication_producer_registry,
)

from vitrine.candidate_evidence_preview import (
    CandidateEvidencePreviewAuthorizationDecision,
    CandidateEvidencePreviewAuthorizationGate,
    CandidateEvidencePreviewAuthorizationRequest,
)
from vitrine.candidate_services import (
    SourceReadAuthorizationDecision,
    SourceReadAuthorizationGate,
    SourceReadAuthorizationRequest,
)
from vitrine.curation_services import (
    CurationAuthorityDecision,
    CurationAuthorityGate,
    CurationAuthorityRequest,
)
from vitrine.producer_adapters import ProducerProjectionAdapterRegistry
from vitrine.snapshot_materialization import (
    SnapshotBuildAuthorityDecision,
    SnapshotBuildAuthorityGate,
    SnapshotBuildAuthorityRequest,
    SnapshotRendererRegistry,
    SnapshotSourceProviderRegistry,
)
from vitrine.snapshot_planning import (
    SnapshotPlanningProvider,
    UnconfiguredSnapshotPlanningProvider,
)


class _UnresolvedSourceGate:
    def authorize(
        self, request: SourceReadAuthorizationRequest
    ) -> SourceReadAuthorizationDecision:
        return SourceReadAuthorizationDecision(
            outcome="unresolved", reason_codes=("integration_unconfigured",)
        )


class _UnresolvedCandidateEvidencePreviewGate:
    def authorize(
        self,
        request: CandidateEvidencePreviewAuthorizationRequest,
    ) -> CandidateEvidencePreviewAuthorizationDecision:
        return CandidateEvidencePreviewAuthorizationDecision(
            outcome="unresolved",
            reason_codes=("integration_unconfigured",),
        )


class _UnresolvedCurationGate:
    def authorize(self, request: CurationAuthorityRequest) -> CurationAuthorityDecision:
        return CurationAuthorityDecision(
            outcome="unresolved", reason_codes=("integration_unconfigured",)
        )


class _UnresolvedSnapshotGate:
    def authorize(
        self, request: SnapshotBuildAuthorityRequest
    ) -> SnapshotBuildAuthorityDecision:
        return SnapshotBuildAuthorityDecision(
            outcome="unresolved", reason_codes=("integration_unconfigured",)
        )


@dataclass(frozen=True, slots=True)
class VitrineWorkflowDependencies:
    """One explicit provider set shared by every presentation surface."""

    producer_registry: PublicationProducerRegistry
    adapter_registry: ProducerProjectionAdapterRegistry
    source_read_authorization_gate: SourceReadAuthorizationGate
    curation_authority_gate: CurationAuthorityGate
    snapshot_build_authority_gate: SnapshotBuildAuthorityGate
    snapshot_source_providers: SnapshotSourceProviderRegistry
    snapshot_renderers: SnapshotRendererRegistry
    candidate_evidence_preview_authorization_gate: (
        CandidateEvidencePreviewAuthorizationGate
    ) = field(default_factory=_UnresolvedCandidateEvidencePreviewGate)
    snapshot_planning_provider: SnapshotPlanningProvider = (
        UnconfiguredSnapshotPlanningProvider()
    )
    development_fixture_mode: bool = False

    @property
    def curation_gate_configured(self) -> bool:
        """Availability only. Each operation still needs a fresh decision."""
        return self.curation_authority_gate is not None and not isinstance(
            self.curation_authority_gate, _UnresolvedCurationGate
        )

    @property
    def snapshot_gate_configured(self) -> bool:
        """The default unresolved gate cannot authorize a build."""
        return snapshot_gate_available(self.snapshot_build_authority_gate)


def snapshot_gate_available(gate: SnapshotBuildAuthorityGate) -> bool:
    """Avoid creating a build plan when authorization is known to be unavailable."""
    return gate is not None and not isinstance(gate, _UnresolvedSnapshotGate)



def build_installed_producer_registry() -> PublicationProducerRegistry:
    """Explicitly discover installed producer Profiles through Core."""

    return build_publication_producer_registry(
        explicit_profiles=(),
        discover_installed=True,
    )


def default_workflow_dependencies() -> VitrineWorkflowDependencies:
    """Return a fail-closed production context with no implicit integrations."""
    return VitrineWorkflowDependencies(
        producer_registry=PublicationProducerRegistry(profiles=()),
        adapter_registry=ProducerProjectionAdapterRegistry(),
        source_read_authorization_gate=_UnresolvedSourceGate(),
        curation_authority_gate=_UnresolvedCurationGate(),
        snapshot_build_authority_gate=_UnresolvedSnapshotGate(),
        snapshot_source_providers=SnapshotSourceProviderRegistry(),
        snapshot_renderers=SnapshotRendererRegistry(),
        candidate_evidence_preview_authorization_gate=(
            _UnresolvedCandidateEvidencePreviewGate()
        ),
        snapshot_planning_provider=UnconfiguredSnapshotPlanningProvider(),
    )


__all__ = [
    "VitrineWorkflowDependencies",
    "build_installed_producer_registry",
    "default_workflow_dependencies",
]
