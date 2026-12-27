# Issue #120: required-only Core attention

**Candidate, not a published release.** Baseline Vitrine v0.4.0,
commit `072a1ed653ea2e17932ff72964cb78300abfe5fa`,
tree `833d30945e7e364fd73316914a003f62eaba915f`.
On a real fictional curation fixture with two Portfolios the baseline
registered provider reported 6 candidate reviews and 2 unresolved candidates.
Native v2 actually classified 2 reviews as required, 4 eligible and 2
unresolved as optional. No change to native query/menu or legacy pure
projector. Reuse Core module-operations v1 (declared Core >=0.6.6,<0.7);
its bounded aggregate and opaque owner actions suffice, no Core change.
Recommend a separately approved 0.4.x maintenance release for this correction;
#119 (v0.5.0 dossier milestone) is not implemented or re-scoped here.

## Required-only mapping

All codes below are prefixed `vitrine_`. Exact native labels and opaque
actions for existing categories are the fixed definitions in
`vitrine/attention.py`; the shared projector checks the complete signature,
positive exact count, class and action against those definitions, emits the
code and fixed label, and strips Portfolio identity, reasons and scope.
No totals across categories; aggregates can overlap.

| Code suffix | Unit | Admission proof | Owner action |
|---|---|---|---|
| candidate_review_pending | candidates | eligible/conditionally eligible undisposed candidate can fill a missing section | open_candidate_inbox |
| candidate_evaluation_stale | candidate_entries | selected or eligible for missing section | open_candidate_inbox |
| candidate_evaluation_unresolved | candidate_entries | actively selected, unresolved | open_candidate_inbox |
| selection_decision_pending / selection_follow_up_required | selection_proposals | current undecided / changes-requested proposal | open_candidate_review |
| selection_condition_unresolved / selection_unplaced | selections | current unresolved condition / not placed | open_candidate_review |
| curation_review_required | profile_requirements | unresolved approval requirement | open_candidate_review |
| curation_review_follow_up | curation_reviews | current review requires attention | open_candidate_review |
| working_composition_refresh_needed | portfolios | authoritative create-initial or create-successor disposition | open_working_composition |
| composition_requirement_unresolved / composition_requirement_human_review | profile_requirements | unresolved or required not machine-evaluable | open_working_composition |
| composition_obligation_unresolved | obligation_codes | actual unresolved obligation code | open_working_composition |
| snapshot_recovery_required / snapshot_build_failed / snapshot_durability_uncertain | snapshot_builds | current attempt incomplete, failed, durability uncertain or relevant build lock | inspect_snapshot_recovery |
| snapshot_integrity_problem | snapshot_findings | relevant custody finding, excluding duplicate/current-attempt observations | inspect_snapshot_custody |
| export_pending_after_seal | snapshot_exports | current missing/conflicting planned export | open_build_export_current_portfolio |
| export_verification_problem | snapshot_exports | failed current export verification | verify_snapshot_export |
| snapshot_history_conflict | portfolios | canonical current request/plan/attempt/result conflict or sealed result missing edition, identified by owner operational projection | inspect_snapshot_custody |

The last code is shared-only; the Portfolio conflict unit is deliberately
distinct from the existing Snapshot finding/build units. Do not sum counts.
The existing candidate codes retain their units, with completion-aware
admission predicates narrowed to proved required work.

Excluded: `candidate_optional_*`, `student_presentation_missing`,
`portfolio_*` descriptive status, all `omission_*` historical observations.
An omission alone does not prove present-day review/repair obligation; actual
current curation or integrity findings remain available independently. No
classification by status label or action reference, and no regulated claim.

If preparation or completion cannot be established, withhold legacy candidate
facts before aggregation. If inbox truncates, withhold its candidate and
proposal counts, not other Portfolios' proved facts or independent composition
and recovery. A partial notice means counts represent only proved observations,
not a complete workspace census. Under partial conditions with no valid
summary, unavailable. Invalid/unknown required signature is withheld with
notice, oversized or otherwise malformed Core results unavailable. Missing
namespace remains unavailable, never initialized. Moving revision denies the
report; catch unexpected shared boundary faults without raw diagnostics.
Native v1/v2 and the old projector preserve their historical behavior.

## Scope and safety

The Suite D2 caller must independently confirm workspace-wide consent, use an
explicit valid workspace root and pass neither class nor school year.
Both narrower scopes are refused before native I/O. No mutation, owner action
execution, background scan or production data access.

## Synthetic laboratory (#122)

Stable family [pds-synthetic-lab-v1](https://github.com/Paper-Data-Suite/pds-synthetic-lab/blob/main/manifests/fixture-family.json),
[Suite #72](https://github.com/Paper-Data-Suite/pds-paper-data-suite/issues/72),
[safety contract](https://github.com/Paper-Data-Suite/pds-synthetic-lab/blob/main/SAFETY.md).
The historical Windows x64
[edition receipt](https://github.com/Paper-Data-Suite/pds-synthetic-lab/blob/main/manifests/verified/vitrineedition-7b7c440fe4fce3b8.json)
records 425 files, four selections and placements from native producer
publications, one reflection and review, one sealed edition and verified
export, sealed baseline, clone readback. It is an owner transcript summary,
not independent access to the raw local inventory; no producer bytes copied.
It used the earlier eight-wheel runtime (Vitrine 0.3.0), not this candidate.
The older consumer fixture failure is superseded by registered PASS receipts.

Use the Lab self-service generator/verified fixture only to supply fictional
data. Vitrine owns its tests; Suite owns managed composition qualification.
Do not turn Lab into a per-batch qualification authority. Use fresh isolated
fixtures and test-owned runtime/profile; never copy, enumerate, hash, read
or modify production school materials, even read-only. Never install into
the teacher runtime. For current native module acceptance verify actual local
root/marker and receipt before selecting any fixture. No claims of current
native ARM64 or Windows qualification from historical receipts.

## Qualification boundaries

`tests/test_issue120_required_attention.py` covers real owner-created fictional
multi-Portfolio state, Core dispatch, deterministic no-write readback, year/class
refusal, missing namespace and path, malformed signature, truncated and
failed preparation and moving revision. Existing #101 and Snapshot acceptance
tests exercise real completed/ready and current recovery/integrity state.
Source-test fixture providers are explicit test doubles, not installed real
producer evidence. Exact installed-wheel tests and historical shared Lab
receipts are separate evidence. Native x64/ARM64, actual Lab clone reuse,
maintainer-approved merge and publication, Suite #22/#75 are separate gates.
