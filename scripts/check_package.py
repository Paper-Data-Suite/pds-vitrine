"""Inspect built Vitrine distributions for metadata and content boundaries."""

from __future__ import annotations

import argparse
import email
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

ALLOWED_RUNTIME_FILES = {
    "vitrine/__init__.py",
    "vitrine/__main__.py",
    "vitrine/_version.py",
    "vitrine/adapter_cli.py",
    "vitrine/artifact_diagnostics.py",
    "vitrine/attention.py",
    "vitrine/attention_cli.py",
    "vitrine/attention_menu.py",
    "vitrine/operations_provider.py",
    "vitrine/path_policy.py",
    "vitrine/pds_operations.py",
    "vitrine/audience_services.py",
    "vitrine/cli.py",
    "vitrine/compatibility_cli.py",
    "vitrine/compatibility_diagnostics.py",
    "vitrine/candidate_discovery_presentation.py",
    "vitrine/candidate_evidence_artifact_preview.py",
    "vitrine/candidate_evidence_presentation.py",
    "vitrine/candidate_evidence_preview.py",
    "vitrine/candidate_evidence_preview_menu.py",
    "vitrine/candidate_inbox.py",
    "vitrine/candidate_inbox_menu.py",
    "vitrine/candidate_review.py",
    "vitrine/selection_placement_guidance.py",
    "vitrine/candidate_review_menu.py",
    "vitrine/candidate_review_cli.py",
    "vitrine/candidate_state.py",
    "vitrine/candidate_services.py",
    "vitrine/constants.py",
    "vitrine/curation_services.py",
    "vitrine/curation_state.py",
    "vitrine/current_portfolio_build.py",
    "vitrine/current_portfolio_reflection.py",
    "vitrine/current_portfolio_execution.py",
    "vitrine/current_portfolio_surface.py",
    "vitrine/current_portfolio_cli.py",
    "vitrine/current_portfolio_menu.py",
    "vitrine/snapshot_state.py",
    "vitrine/snapshot_custody.py",
    "vitrine/snapshot_distribution.py",
    "vitrine/snapshot_materialization.py",
    "vitrine/snapshot_planning.py",
    "vitrine/snapshot_sealing.py",
    "vitrine/snapshot_services.py",
    "vitrine/development_adapters.py",
    "vitrine/development_candidate_fixtures.py",
    "vitrine/menu.py",
    "vitrine/teacher_handoff.py",
    "vitrine/menu_interactions.py",
    "vitrine/identity_state.py",
    "vitrine/profile_state.py",
    "vitrine/profile_services.py",
    "vitrine/starter_profiles.py",
    "vitrine/starter_profile_data/__init__.py",
    "vitrine/starter_profile_data/catalog.json",
    "vitrine/starter_profile_data/improvement_portfolio_v1.json",
    "vitrine/starter_profile_data/showcase_portfolio_v1.json",
    "vitrine/profile_cli.py",
    "vitrine/profile_menu.py",
    "vitrine/menu_types.py",
    "vitrine/portfolio_menu.py",
    "vitrine/completed_portfolio.py",
    "vitrine/completed_portfolio_actions.py",
    "vitrine/completed_portfolio_menu.py",
    "vitrine/portfolio_output_opening.py",
    "vitrine/portfolio_services.py",
    "vitrine/portfolio_setup.py",
    "vitrine/portfolio_setup_menu.py",
    "vitrine/publication_diagnostics.py",
    "vitrine/producer_adapters.py",
    "vitrine/producer_reader_services.py",
    "vitrine/producer_reader_compatibility.py",
    "vitrine/portfolio_completion.py",
    "vitrine/scoreform_adapter.py",
    "vitrine/concord_adapter.py",
    "vitrine/concord_artifact_context.py",
    "vitrine/concord_artifact_source.py",
    "vitrine/quillan_adapter.py",
    "vitrine/quillan_contract.py",
    "vitrine/quillan_artifact_context.py",
    "vitrine/quillan_artifact_source.py",
    "vitrine/released_producer_contracts.py",
    "vitrine/released_producer_schema_audit.py",
    "vitrine/subject_cli.py",
    "vitrine/subject_menu.py",
    "vitrine/subject_services.py",
    "vitrine/teacher_presentation.py",
    "vitrine/models/__init__.py",
    "vitrine/models/audiences.py",
    "vitrine/models/candidates.py",
    "vitrine/models/common.py",
    "vitrine/models/conversion.py",
    "vitrine/models/curation.py",
    "vitrine/models/curation_workflow.py",
    "vitrine/models/errors.py",
    "vitrine/models/graph.py",
    "vitrine/models/identity.py",
    "vitrine/models/manual_reflection.py",
    "vitrine/models/paper_reflection_authorship.py",
    "vitrine/models/presentations.py",
    "vitrine/models/profiles.py",
    "vitrine/models/serialization.py",
    "vitrine/models/snapshot_workflow.py",
    "vitrine/models/snapshots.py",
    "vitrine/models/sources.py",
    "vitrine/record_registry.py",
    "vitrine/storage/__init__.py",
    "vitrine/storage/catalog.py",
    "vitrine/storage/diagnostics.py",
    "vitrine/storage/errors.py",
    "vitrine/storage/models.py",
    "vitrine/storage/paths.py",
    "vitrine/storage/serialization.py",
    "vitrine/storage/store.py",
    "vitrine/py.typed",
    "vitrine/workflow_cli.py",
    "vitrine/workflow_context.py",
    "vitrine/workflow_views.py",
    "vitrine/working_composition.py",
    "vitrine/working_composition_menu.py",
    "vitrine/working_composition_cli.py",
    "vitrine/workspace.py",
    "vitrine/manual_reflection_services.py",
    "vitrine/models/paper_reflection.py",
    "vitrine/paper_reflection_authorship.py",
    "vitrine/paper_reflection_evidence.py",
    "vitrine/paper_reflection_materialization.py",
    "vitrine/paper_reflection_menu.py",
    "vitrine/paper_reflection_packet.py",
    "vitrine/paper_reflection_pdf.py",
    "vitrine/paper_reflection_printing.py",
    "vitrine/paper_reflection_review.py",
    "vitrine/paper_reflection_route_handler.py",
    "vitrine/paper_reflection_routes.py",
    "vitrine/paper_reflection_services.py",
    "vitrine/paper_reflection_workflow.py",
    "vitrine/portfolio_presentation.py",
    "vitrine/portfolio_presentation_contract.py",
    "vitrine/portfolio_presentation_html.py",
    "vitrine/portfolio_presentation_package.py",
    "vitrine/portfolio_presentation_pdf.py",
    "vitrine/portfolio_presentation_services.py",
    "vitrine/portfolio_presentation_verification.py",
    "vitrine/pds_module.py",
}
REQUIRED_SDIST_FILES = {
    "CHANGELOG.md",
    "MANIFEST.in",
    "RELEASE_NOTES_v0.2.0.md",
    "RELEASE_NOTES_v0.3.0.md",
    "RELEASE_NOTES_v0.4.0.md",
    "README.md",
    "Security.md",
    "docs/release_checklist.md",
    "docs/v0.2.0-release-audit.md",
    "docs/v0.3.0-release-audit.md",
    "docs/v0.2.0-release-compatibility.md",
    "docs/v0.3.0-release-compatibility.md",
    "docs/v0.4.0-release-compatibility.md",
    "docs/validation/issue117-slice4-release-wheel-authentication.md",
    "docs/validation/issue117-slice5-installed-release-qualification.md",
    "docs/validation/issue117-slice7-core066-adoption.md",
    "docs/validation/issue117-slice6-windows-viewer-handoff.md",
    "docs/v0.4.0-release-audit.md",
    "docs/v0.4.0-release-checklist.md",
    "docs/contracts/foundational-runtime-models-v1.md",
    "docs/contracts/canonical-storage-v1.md",
    "docs/contracts/portfolio-subject-workflows-v1.md",
    "docs/contracts/portfolio-profile-workflows-v1.md",
    "docs/contracts/starter-portfolio-profiles-v1.md",
    "docs/contracts/producer-projection-adapters-v1.md",
    "docs/contracts/installed-producer-reader-services-v1.md",
    "docs/contracts/cross-producer-compatibility-diagnostics-v1.md",
    "docs/contracts/candidate-discovery-evaluation-v1.md",
    "docs/contracts/candidate-inbox-v1.md",
    "docs/contracts/guided-candidate-review-selection-v1.md",
    "docs/contracts/selection-placement-guidance-v1.md",
    "docs/contracts/guided-menu-interactions-v1.md",
    "docs/contracts/guided-working-composition-v1.md",
    "docs/contracts/guided-working-composition-v2.md",
    "docs/contracts/build-export-current-portfolio-v1.md",
    "docs/contracts/student-portfolio-presentation-v1.md",
    "docs/contracts/completed-portfolio-navigation-v1.md",
    "docs/contracts/attention-next-actions-v1.md",
    "docs/contracts/teacher-information-architecture-v1.md",
    "docs/contracts/candidate-evidence-review-v1.md",
    "docs/contracts/suite-operations-integration-v1.md",
    "docs/contracts/create-portfolio-for-student-v1.md",
    "docs/contracts/curation-workflows-v1.md",
    "docs/contracts/snapshot-build-workflows-v1.md",
    "docs/development/runtime-models.md",
    "docs/development/canonical-storage.md",
    "docs/development/portfolio-subject-workflows.md",
    "docs/development/portfolio-profile-workflows.md",
    "docs/development/starter-portfolio-profiles.md",
    "docs/development/producer-adapters.md",
    "docs/development/cross-producer-compatibility-diagnostics.md",
    "docs/development/candidate-discovery.md",
    "docs/development/candidate-inbox.md",
    "docs/development/guided-candidate-review-selection.md",
    "docs/development/selection-placement-guidance.md",
    "docs/development/guided-menu-interactions.md",
    "docs/development/guided-working-composition.md",
    "docs/development/build-export-current-portfolio.md",
    "docs/development/student-portfolio-presentation.md",
    "docs/development/completed-portfolio-navigation.md",
    "docs/development/attention-next-actions.md",
    "docs/development/teacher-information-architecture.md",
    "docs/development/candidate-evidence-review.md",
    "docs/development/suite-operations-integration.md",
    "docs/development/create-portfolio-for-student.md",
    "docs/development/curation-workflows.md",
    "docs/development/snapshot-build-workflows.md",
    "docs/development/improvement-portfolio-vertical-slice.md",
    "docs/development/issue117-v040-release-baseline.md",
    "docs/development/issue117-v040-release-baseline.json",
    "docs/development/interface-workflows.md",
    "docs/development/showcase-portfolio-vertical-slice.md",
    "docs/validation/issue-97-selection-placement-guidance-validation.md",
    "docs/validation/issue-98-guided-menu-interactions-validation.md",
    "docs/validation/issue-101-student-portfolio-presentation-validation.md",
    "docs/validation/issue-102-completed-portfolio-navigation-validation.md",
    "docs/development/installed-end-to-end-acceptance.md",
    "fixtures/producer-adapters/README.md",
    "fixtures/producer-adapters/scoreform/manifest.json",
    "fixtures/producer-adapters/quillan/manifest.json",
    "fixtures/producer-adapters/concord/manifest.json",
    "fixtures/installed-acceptance/scoreform-manifest.json",
    "fixtures/installed-acceptance/source-root/artifacts/baseline-argument.txt",
    "fixtures/installed-acceptance/source-root/artifacts/revised-argument.txt",
    "fixtures/installed-acceptance/source-root/artifacts/revised-feedback.txt",
    "fixtures/installed-acceptance/source-root/artifacts/polished-literary-analysis.txt",
    "fixtures/installed-acceptance/source-root/artifacts/group-artifact.txt",
    "fixtures/snapshot-workflows/README.md",
    "fixtures/snapshot-workflows/fixture-index.json",
    "fixtures/snapshot-workflows/source-root/artifacts/selected-analysis.txt",
    "fixtures/snapshot-workflows/source-root/artifacts/approved-paragraph.txt",
    "fixtures/snapshot-workflows/source-root/artifacts/student-feedback.md",
    "fixtures/snapshot-workflows/structured/scoreform-attempt-1.json",
    "fixtures/snapshot-workflows/expected/scoreform-attempt-1.md",
    "fixtures/snapshot-workflows/expected/reflection.md",
    "pyproject.toml",
    "run_tests.ps1",
    "scripts/check_documentation.py",
    "scripts/check_package.py",
    "scripts/smoke_test_wheel.py",
    "scripts/smoke_test_starter_profiles_wheel.py",
    "scripts/smoke_test_adapter_wheel.py",
    "scripts/smoke_test_compatibility_wheel.py",
    "scripts/smoke_test_candidate_wheel.py",
    "scripts/smoke_test_candidate_inbox_wheel.py",
    "scripts/smoke_test_candidate_review_selection_wheel.py",
    "scripts/smoke_test_working_composition_wheel.py",
    "scripts/smoke_test_current_portfolio_build_export_wheel.py",
    "scripts/validate_portfolio_presentation.py",
    "scripts/validate_student_portfolio_presentation_end_to_end.py",
    "scripts/smoke_test_portfolio_presentation_wheel.py",
    "scripts/validate_completed_portfolio_navigation.py",
    "scripts/smoke_test_completed_portfolio_navigation_wheel.py",
    "scripts/smoke_test_attention_next_actions_wheel.py",
    "scripts/smoke_test_teacher_information_architecture_wheel.py",
    "scripts/smoke_test_operations_wheel.py",
    "scripts/smoke_test_portfolio_setup_wheel.py",
    "scripts/smoke_test_curation_wheel.py",
    "scripts/smoke_test_snapshot_wheel.py",
    "scripts/smoke_test_end_to_end_wheel.py",
    "scripts/verify_installed_end_to_end.py",
    "scripts/verify_installed_end_to_end_reload.py",
    "scripts/validate_portfolio_foundation.py",
    "scripts/validate_repository.py",
    "scripts/validate_release_contract.py",
    "scripts/validate_representative_portfolios.py",
    "scripts/validate_runtime_models.py",
    "scripts/validate_canonical_storage.py",
    "scripts/validate_subject_workflows.py",
    "scripts/validate_profile_workflows.py",
    "scripts/validate_starter_profiles.py",
    "scripts/validate_producer_adapters.py",
    "scripts/validate_producer_reader_services.py",
    "scripts/validate_issue103_acceptance.py",
    "scripts/validate_issue104_acceptance.py",
    "scripts/validate_issue117_release_baseline.py",
    "scripts/validate_issue117_release_documents.py",
    "scripts/validate_issue117_release_wheels.py",
    "scripts/qualify_issue117_installed_release.py",
    "scripts/validate_issue117_windows_viewer_acceptance.py",
    "scripts/issue104_synthetic_producer_wheels.py",
    "scripts/issue104_installed_reader_probe.py",
    "scripts/smoke_test_issue104_reader_resilience_wheel.py",
    "scripts/validate_compatibility_diagnostics.py",
    "scripts/validate_scoreform_adapter.py",
    "scripts/validate_concord_adapter.py",
    "scripts/validate_quillan_adapter.py",
    "scripts/qualify_installed_producer_readers.py",
    "scripts/qualify_concord_artifact_source.py",
    "scripts/qualify_quillan_artifact_source.py",
    "scripts/validate_candidate_discovery.py",
    "scripts/validate_candidate_inbox.py",
    "scripts/validate_candidate_review_selection.py",
    "scripts/validate_selection_placement_guidance.py",
    "scripts/smoke_test_selection_placement_guidance_wheel.py",
    "scripts/validate_guided_menu_interactions.py",
    "scripts/smoke_test_guided_menu_interactions_wheel.py",
    "scripts/validate_working_composition.py",
    "scripts/validate_current_portfolio_build_export.py",
    "scripts/validate_attention_next_actions.py",
    "scripts/validate_teacher_information_architecture.py",
    "scripts/validate_candidate_evidence_review.py",
    "scripts/live_installed_candidate_evidence_review.py",
    "scripts/smoke_test_candidate_evidence_review_wheel.py",
    "scripts/validate_suite_operations_integration.py",
    "scripts/validate_portfolio_setup.py",
    "scripts/validate_curation_workflows.py",
    "scripts/validate_snapshot_workflows.py",
    "scripts/validate_workspace_relocation.py",
    "scripts/validate_improvement_portfolio.py",
    "scripts/validate_interface_workflows.py",
    "scripts/validate_showcase_portfolio.py",
    "scripts/candidate_fixture_support.py",
    "scripts/curation_fixture_support.py",
    "scripts/snapshot_fixture_support.py",
    "scripts/improvement_portfolio_fixture_support.py",
    "scripts/showcase_portfolio_fixture_support.py",
    "scripts/verify_core_wheel.py",
    "tests/fixtures/runtime-models/improvement-foundational-records-v1.json",
    "tests/fixtures/runtime-models/showcase-foundational-records-v1.json",
    "tests/runtime_fixture_factory.py",
    "tests/test_validate_selection_placement_guidance.py",
    "tests/test_validate_guided_menu_interactions.py",
    "tests/test_cli.py",
    "tests/test_adapter_cli.py",
    "tests/test_compatibility_cli.py",
    "tests/test_compatibility_diagnostics.py",
    "tests/test_compatibility_publication_diagnostics.py",
    "tests/test_artifact_diagnostics.py",
    "tests/test_validate_compatibility_diagnostics.py",
    "tests/test_runtime_graph.py",
    "tests/test_runtime_models.py",
    "tests/test_runtime_serialization.py",
    "tests/test_validate_runtime_models.py",
    "tests/storage_helpers.py",
    "tests/test_storage_models.py",
    "tests/test_storage_paths.py",
    "tests/test_storage_commits.py",
    "tests/test_storage_reads.py",
    "tests/test_storage_serialization.py",
    "tests/test_storage_catalog.py",
    "tests/test_storage_diagnostics.py",
    "tests/subject_helpers.py",
    "tests/test_subject_identity_models.py",
    "tests/test_subject_services.py",
    "tests/test_subject_cli.py",
    "tests/test_subject_menu.py",
    "tests/test_validate_subject_workflows.py",
    "tests/profile_helpers.py",
    "tests/test_profile_models.py",
    "tests/test_profile_services.py",
    "tests/test_starter_profiles.py",
    "vitrine/starter_profiles.py",
    "vitrine/starter_profile_data/__init__.py",
    "vitrine/starter_profile_data/catalog.json",
    "vitrine/starter_profile_data/improvement_portfolio_v1.json",
    "vitrine/starter_profile_data/showcase_portfolio_v1.json",
    "tests/test_profile_cli.py",
    "tests/test_profile_menu.py",
    "tests/test_validate_profile_workflows.py",
    "tests/test_producer_adapters.py",
    "tests/test_producer_reader_services.py",
    "tests/test_issue103_reader_contract_compatibility.py",
    "tests/test_issue103_release_baseline.py",
    "tests/test_portfolio_completion_issue103.py",
    "tests/test_attention_completion_issue103.py",
    "tests/test_validate_issue103_acceptance.py",
    "tests/test_validate_issue104_acceptance.py",
    "tests/test_validate_issue117_release_baseline.py",
    "tests/test_validate_issue117_release_documents.py",
    "tests/test_validate_issue117_release_wheels.py",
    "tests/test_qualify_issue117_installed_release.py",
    "tests/test_validate_issue117_windows_viewer_acceptance.py",
    "tests/test_smoke_issue104_reader_resilience_wheel.py",
    "tests/test_scoreform_adapter.py",
    "tests/test_concord_adapter.py",
    "tests/test_concord_artifact_context.py",
    "tests/test_concord_artifact_source.py",
    "tests/test_quillan_adapter.py",
    "tests/test_quillan_artifact_context.py",
    "tests/test_quillan_artifact_source.py",
    "tests/test_snapshot_deferred_media.py",
    "tests/test_validate_quillan_adapter.py",
    "tests/test_validate_producer_adapters.py",
    "tests/test_candidate_services.py",
    "tests/test_workflow_context.py",
    "tests/test_candidate_discovery.py",
    "tests/test_candidate_current_evaluation.py",
    "tests/test_candidate_inbox.py",
    "tests/test_candidate_inbox_status.py",
    "tests/test_candidate_inbox_acceptance.py",
    "tests/test_candidate_inbox_cli.py",
    "tests/test_candidate_inbox_menu.py",
    "tests/test_validate_candidate_discovery.py",
    "tests/test_validate_candidate_inbox.py",
    "tests/test_candidate_review.py",
    "tests/test_candidate_review_actions.py",
    "tests/test_candidate_review_selection_management.py",
    "tests/test_candidate_review_curation_content.py",
    "tests/test_candidate_review_menu.py",
    "tests/test_candidate_review_cli.py",
    "tests/test_candidate_review_acceptance_matrix.py",
    "tests/test_validate_candidate_review_selection.py",
    "tests/test_working_composition.py",
    "tests/test_working_composition_menu.py",
    "tests/test_working_composition_cli.py",
    "tests/test_working_composition_acceptance_matrix.py",
    "tests/test_validate_working_composition.py",
    "tests/test_current_portfolio_build.py",
    "tests/test_current_portfolio_build_planning.py",
    "tests/test_current_portfolio_reflection.py",
    "tests/test_current_portfolio_execution.py",
    "tests/test_current_portfolio_surface.py",
    "tests/test_current_portfolio_cli.py",
    "tests/test_current_portfolio_menu.py",
    "tests/test_current_portfolio_routing.py",
    "tests/test_current_portfolio_acceptance_matrix.py",
    "tests/test_portfolio_presentation_issue101.py",
    "tests/test_portfolio_presentation_package_issue101.py",
    "tests/test_portfolio_presentation_html_issue101.py",
    "tests/test_portfolio_presentation_pdf_issue101.py",
    "tests/test_portfolio_presentation_workflow_issue101.py",
    "tests/test_portfolio_presentation_verification_issue101.py",
    "tests/test_current_portfolio_presentation_issue101.py",
    "tests/test_portfolio_presentation_end_to_end_issue101.py",
    "tests/test_validate_completed_portfolio_navigation_issue102.py",
    "tests/test_completed_portfolio_build_updated_issue102.py",
    "tests/test_validate_portfolio_presentation_issue101.py",
    "tests/test_validate_current_portfolio_build_export.py",
    "tests/test_attention.py",
    "tests/test_attention_snapshot.py",
    "tests/test_attention_cli.py",
    "tests/test_attention_menu.py",
    "tests/test_attention_acceptance_matrix.py",
    "tests/test_validate_attention_next_actions.py",
    "tests/test_teacher_presentation.py",
    "tests/test_teacher_information_architecture_acceptance.py",
    "tests/test_candidate_evidence_review_acceptance.py",
    "tests/test_candidate_evidence_review_installed_acceptance.py",
    "tests/test_validate_candidate_evidence_review.py",
    "tests/test_validate_teacher_information_architecture.py",
    "tests/test_pds_operations.py",
    "tests/test_operations_package_contract.py",
    "tests/test_validate_suite_operations_integration.py",
    "tests/test_portfolio_setup_planner.py",
    "tests/test_portfolio_setup_atomic.py",
    "tests/test_portfolio_setup_menu.py",
    "tests/test_portfolio_setup_cli.py",
    "tests/test_portfolio_setup_acceptance.py",
    "tests/test_validate_portfolio_setup.py",
    "tests/test_curation_models.py",
    "tests/test_curation_state.py",
    "tests/test_curation_services.py",
    "tests/test_curation_workflows.py",
    "tests/test_validate_curation_workflows.py",
    "tests/test_snapshot_workflow_models.py",
    "tests/test_snapshot_state.py",
    "tests/test_snapshot_persistence_wiring.py",
    "tests/test_snapshot_custody.py",
    "tests/test_snapshot_materialization.py",
    "tests/test_snapshot_sealing.py",
    "tests/test_snapshot_services.py",
    "tests/test_validate_snapshot_workflows.py",
    "tests/test_validate_workspace_relocation.py",
    "tests/test_improvement_portfolio_vertical_slice.py",
    "tests/test_portfolio_menu.py",
    "tests/test_portfolio_services.py",
    "tests/test_workflow_cli.py",
    "tests/test_workflow_views.py",
    "tests/test_validate_improvement_portfolio.py",
    "tests/test_showcase_portfolio_vertical_slice.py",
    "tests/test_validate_showcase_portfolio.py",
    "tests/test_installed_end_to_end_acceptance.py",
    "tests/test_validate_release_contract.py",
    "fixtures/representative-portfolios/improvement/runtime/baseline-manifest.json",
    "fixtures/representative-portfolios/improvement/runtime/later-manifest.json",
    "fixtures/representative-portfolios/showcase/runtime/polished-manifest.json",
    "fixtures/representative-portfolios/showcase/runtime/concord-manifest.json",
    "vitrine/py.typed",
    "docs/contracts/live-scoreform-projection-adapter-v1.md",
    "docs/contracts/live-concord-projection-artifact-adapter-v1.md",
    "docs/contracts/quillan-live-adapter-v1.md",
    "docs/contracts/quillan-artifact-source-provider-v1.md",
    "docs/contracts/live-quillan-projection-artifact-adapter-v1.md",
    "docs/validation/issue-60-live-quillan-adapter-validation.md",
    "docs/validation/issue-62-cross-producer-compatibility-validation.md",
    "docs/validation/issue-63-starter-profile-validation.md",
    "docs/validation/issue-64-candidate-inbox-validation.md",
    "docs/validation/issue-65-create-portfolio-for-student-validation.md",
    "docs/validation/issue-66-guided-candidate-review-selection-validation.md",
    "docs/validation/issue-67-guided-working-composition-validation.md",
    "docs/validation/issue-100-working-composition-requirement-content-validation.md",
    "docs/validation/issue-68-build-export-current-portfolio-validation.md",
    "docs/validation/issue-69-attention-next-actions-validation.md",
    "docs/validation/issue-70-suite-operations-integration-validation.md",
    "docs/validation/issue-95-teacher-information-architecture-validation.md",
    "docs/validation/issue-96-candidate-evidence-review-validation.md",
    "docs/contracts/paper-native-reflection-v1.md",
    "docs/development/paper-native-reflection.md",
    "docs/validation/issue-99-paper-native-reflection-validation.md",
    "scripts/smoke_test_paper_reflection_wheel.py",
    "scripts/validate_paper_reflection.py",
    "tests/test_paper_reflection_authorship.py",
    "tests/test_paper_reflection_evidence.py",
    "tests/test_paper_reflection_menu.py",
    "tests/test_paper_reflection_models.py",
    "tests/test_paper_reflection_packet.py",
    "tests/test_paper_reflection_printing.py",
    "tests/test_paper_reflection_returned_menu.py",
    "tests/test_paper_reflection_review.py",
    "tests/test_paper_reflection_routes.py",
    "tests/test_paper_reflection_services.py",
    "tests/test_paper_reflection_workflow.py",
    "tests/test_validate_paper_reflection.py",
    "vitrine/manual_reflection_services.py",
    "vitrine/models/paper_reflection.py",
    "vitrine/paper_reflection_authorship.py",
    "vitrine/paper_reflection_evidence.py",
    "vitrine/paper_reflection_materialization.py",
    "vitrine/paper_reflection_menu.py",
    "vitrine/paper_reflection_packet.py",
    "vitrine/paper_reflection_pdf.py",
    "vitrine/paper_reflection_printing.py",
    "vitrine/paper_reflection_review.py",
    "vitrine/paper_reflection_route_handler.py",
    "vitrine/paper_reflection_routes.py",
    "vitrine/paper_reflection_services.py",
    "vitrine/paper_reflection_workflow.py",
    "vitrine/pds_module.py",
    "vitrine/models/presentations.py",
    "vitrine/portfolio_presentation.py",
    "vitrine/portfolio_presentation_contract.py",
    "vitrine/portfolio_presentation_html.py",
    "vitrine/portfolio_presentation_package.py",
    "vitrine/portfolio_presentation_pdf.py",
    "vitrine/portfolio_presentation_services.py",
    "vitrine/portfolio_presentation_verification.py",
    "scripts/smoke_test_paper_reflection_end_to_end_wheel.py",
    "tests/test_paper_reflection_installed_acceptance.py",
    "docs/contracts/vitrine-path-output-naming-v1.md",
    "docs/development/vitrine-path-surface-audit.md",
    "docs/validation/issue-111-path-output-naming-validation.md",
    "scripts/validate_path_output_naming.py",
    "scripts/smoke_test_path_output_naming_wheel.py",
    "tests/test_path_policy_issue111.py",
    "tests/test_storage_bounded_paths_issue111.py",
    "tests/test_snapshot_bounded_custody_issue111.py",
    "tests/test_path_regressions_issue111.py",
    "tests/test_presentation_path_policy_issue111.py",
    "tests/test_validate_path_output_naming.py",
}


def _metadata_findings(metadata_bytes: bytes) -> list[str]:
    findings: list[str] = []
    metadata = email.message_from_bytes(metadata_bytes)
    if metadata.get("Name") != "pds-vitrine":
        findings.append(f"unexpected distribution name: {metadata.get('Name')}")
    if metadata.get("Version") != "0.4.0":
        findings.append(f"unexpected version: {metadata.get('Version')}")
    if metadata.get("Requires-Python") != ">=3.11":
        findings.append(
            f"unexpected Requires-Python: {metadata.get('Requires-Python')}"
        )
    requirements = metadata.get_all("Requires-Dist", [])
    normalized = [item.replace(" ", "") for item in requirements]
    if not any("pds-core<0.7,>=0.6.6" in item for item in normalized):
        findings.append(f"missing Core dependency range: {requirements}")
    extras = tuple(metadata.get_all("Provides-Extra", ()))
    if "paper" not in extras:
        findings.append(f"missing paper extra metadata: {extras}")
    if not any(
        "pypdfium2<6,>=5.13" in item.lower()
        and 'extra=="paper"' in item.lower()
        for item in normalized
    ):
        findings.append(
            f"missing pypdfium2 paper-extra dependency: {requirements}"
        )
    if not any(
        item.lower().startswith("qrcode[pil]") and 'extra=="paper"' in item.lower()
        for item in normalized
    ):
        findings.append(f"missing qrcode paper-extra dependency: {requirements}")
    if not any(
        item.lower().startswith("reportlab") and 'extra=="paper"' in item.lower()
        for item in normalized
    ):
        findings.append(f"missing reportlab paper-extra dependency: {requirements}")
    sibling_names = (
        "pds-scoreform",
        "pds-quillan",
        "pds-concord",
        "pds-portia",
        "pds-meridian",
    )
    if any(
        any(name in item.lower() for name in sibling_names) for item in requirements
    ):
        findings.append(f"forbidden producer runtime dependency: {requirements}")
    return findings


def _unsafe_path(name: str) -> bool:
    path = PurePosixPath(name)
    return path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts)


def validate_wheel(path: Path) -> list[str]:
    findings: list[str] = []
    with zipfile.ZipFile(path) as archive:
        corrupt_member = archive.testzip()
        if corrupt_member is not None:
            return [f"corrupt wheel member: {corrupt_member}"]
        names = set(archive.namelist())
        dist_info_roots = {
            PurePosixPath(name).parts[0]
            for name in names
            if PurePosixPath(name).parts
            and PurePosixPath(name).parts[0].endswith(".dist-info")
        }
        if len(dist_info_roots) != 1:
            findings.append(
                f"expected exactly one dist-info directory: {sorted(dist_info_roots)}"
            )
        allowed_metadata_root = next(iter(dist_info_roots), None)
        runtime = {name for name in names if name.startswith("vitrine/")}
        unexpected = sorted(runtime - ALLOWED_RUNTIME_FILES)
        missing = sorted(ALLOWED_RUNTIME_FILES - runtime)
        if unexpected:
            findings.append(f"unexpected runtime files: {unexpected}")
        if missing:
            findings.append(f"missing runtime files: {missing}")
        forbidden_prefixes = (
            ".github/",
            "docs/",
            "fixtures/",
            "scripts/",
            "tests/",
        )
        for name in sorted(names):
            if name.startswith(forbidden_prefixes):
                findings.append(f"forbidden wheel content: {name}")
            if "__pycache__/" in name or name.endswith((".pyc", ".pyo")):
                findings.append(f"forbidden wheel cache content: {name}")
            if _unsafe_path(name):
                findings.append(f"unsafe wheel path: {name}")
            is_runtime = name in ALLOWED_RUNTIME_FILES
            is_metadata = allowed_metadata_root is not None and name.startswith(
                f"{allowed_metadata_root}/"
            )
            if not is_runtime and not is_metadata:
                findings.append(f"unexpected top-level wheel content: {name}")
        metadata_names = [
            name for name in names if name.endswith(".dist-info/METADATA")
        ]
        entry_names = [
            name for name in names if name.endswith(".dist-info/entry_points.txt")
        ]
        if len(metadata_names) != 1:
            findings.append("expected exactly one METADATA file")
        else:
            findings.extend(_metadata_findings(archive.read(metadata_names[0])))
        if len(entry_names) != 1:
            findings.append("expected exactly one entry_points.txt")
        else:
            entries = archive.read(entry_names[0]).decode("utf-8")
            if "vitrine = vitrine.cli:main" not in entries:
                findings.append("missing vitrine console entry point")
            if "[paper_data_suite.module_operations]" not in entries:
                findings.append("missing Core module-operations entry-point group")
            if (
                "vitrine = vitrine.pds_operations:get_module_operations_profile"
                not in entries
            ):
                findings.append("missing Vitrine module-operations entry point")
            if "[paper_data_suite.modules]" not in entries:
                findings.append(
                    "missing Vitrine routing module-profile entry point"
                )
            if "vitrine = vitrine.pds_module:get_module_profile" not in entries:
                findings.append(
                    "missing exact Vitrine routing module-profile provider"
                )
            if "paper_data_suite.publication_producers" in entries:
                findings.append("publication-producer entry point must not be declared")
    return findings


def validate_sdist(path: Path) -> list[str]:
    findings: list[str] = []
    with tarfile.open(path, mode="r:gz") as archive:
        members = archive.getmembers()
        for member in members:
            if _unsafe_path(member.name):
                findings.append(f"unsafe sdist path: {member.name}")
            if member.issym() or member.islnk():
                findings.append(f"sdist link member is not allowed: {member.name}")
        file_names = [member.name for member in members if member.isfile()]
        roots = {PurePosixPath(name).parts[0] for name in file_names if name}
        if len(roots) != 1:
            findings.append(f"sdist must have one root directory: {sorted(roots)}")
            return findings
        root_name = next(iter(roots))
        relative_names = {
            PurePosixPath(name).relative_to(root_name).as_posix() for name in file_names
        }
        for name in file_names:
            if "/.git/" in f"/{name}/" or "__pycache__/" in name:
                findings.append(f"forbidden sdist content: {name}")
        missing = sorted(REQUIRED_SDIST_FILES - relative_names)
        if missing:
            findings.append(f"missing required sdist files: {missing}")
        try:
            metadata_member = archive.getmember(f"{root_name}/PKG-INFO")
        except KeyError:
            findings.append("sdist PKG-INFO is missing")
        else:
            metadata_handle = archive.extractfile(metadata_member)
            if metadata_handle is None:
                findings.append("sdist PKG-INFO is unreadable")
            else:
                findings.extend(_metadata_findings(metadata_handle.read()))
    return findings


def validate_artifact(path: Path) -> list[str]:
    if path.suffix == ".whl":
        return validate_wheel(path)
    if path.name.endswith(".tar.gz"):
        return validate_sdist(path)
    return [f"unsupported distribution artifact: {path}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("artifacts", nargs="+", type=Path)
    args = parser.parse_args(argv)
    findings: list[str] = []
    for artifact in args.artifacts:
        findings.extend(
            f"{artifact}: {finding}" for finding in validate_artifact(artifact)
        )
    if findings:
        print("\n".join(findings), file=sys.stderr)
        return 1
    print("PASS distribution content validation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
