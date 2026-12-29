# Vitrine #119 — Teacher Evidence Dossier contract, proposed Slice 1

**Historical design input.** See [proposed ADR 0010](../decisions/0010-teacher-evidence-dossiers.md) for the current review choices. This earlier draft reflects v0.4.0 and does not authorize implementation.

## Decision

A Teacher Evidence Dossier is a Portfolio used for preparing evidence for an authorized institutional reviewer. Use a **new purpose** `institutional_evidence`; do not alias it to `improvement`, `showcase`, a parent conference, or `regulated`. Reuse existing Portfolio, exact Profile binding, Subject/identity, curation and Snapshot/Export records. No second Portfolio ID or second snapshot/edition sequence. An evidence dossier is never a regulated Case, finding, institutional approval or submission.

One teacher journey:

1. Select/confirm an exact Core-linked Portfolio Subject and evidence purpose; choose a versioned locally activated institutional-evidence Profile.
2. Gather authorized producer evidence and explicitly registered local-document evidence. Preview originals where authorized. Explicitly select and organize; no automatic best attempt or group authorship.
3. Enter attribution, task/prompt, scoring and rubric context; maintain stated versus source-authoritative values with exact source references.
4. Review advisory evidence inventory and local preparation gaps. Resolve or acknowledge omissions without claiming state eligibility. Preview intended reviewer audience and included files.
5. Freeze exact working curation and evidence context; create technical immutable Snapshot Edition and separately verified human-readable dossier representation.
6. Export a package locally with exact manifest and unresolved-item summary. Reviewer transfer/receipt remain external facts, not effects of export.
7. Revisit earlier immutable edition or create a new superseding edition. Never rewrite sealed evidence or claim a regulatory consequence.

## Existing source touchpoints and explicit gates

| Existing authority | Proposed extension / protected boundary |
|---|---|
| `vitrine/models/profiles.py` `PROFILE_PURPOSE_KINDS`; `ProfileApplicability` | Add only the new purpose enum with explicit schema compatibility decision. Existing `institutional_reviewer` audience class already exists; do not add a false authority or treat audience class as permission. |
| `profile_services.create_profile_revision`, `activate_profile_revision` | Both currently explicitly allow only improvement/showcase. Add a purpose-specific checked activation contract, not a blanket enum expansion. Bind exact active revision; operations refuse unsupported purpose. Existing starter profiles unchanged. |
| `portfolio_services.py`, `portfolio_setup.py`, `portfolio_setup_menu.py` | Reuse Portfolio and exact Core-backed subject; new guided path only after explicit capability and profile checks. No duplicate identity table or surname/ID guessing. |
| `candidate_services.py` and `curation_services.py` context checks | Both limit operational purpose to improvement/showcase. Allow dossier operations individually with explicit scoped authority; no permissive regulated switch. Producer candidates keep exact publication/reader semantics. |
| `models/sources.py`, `models/candidates.py`, producer public readers | Existing structured Core publication reference assumes owner-issued publication. Local evidence must never fabricate a Core publication. Design a tagged local evidence endpoint separately, with no work/score/author claim inferred from path. |
| `working_composition.py`, `curation_state.py`, `models/curation.py` | Keep selection, placement, ordering, exact Profile requirement and revision binding. Distinct advisory preparation findings may not change generic Portfolio completion or create Core required attention solely because context is missing. |
| `snapshot_planning.py`, `snapshot_materialization.py`, `snapshot_sealing.py`, `snapshot_distribution.py` | Add reviewed local-document resolver only for previously registered exact bytes/authorized copy policy; existing immutable technical custody and export verification unchanged. Freeze evidence-context revision and advisory inventory digest with plan. |
| `portfolio_presentation*.py`, `completed_portfolio*.py`, `portfolio_output_opening.py` | A separate reviewed dossier representation contract; no implication that student-portfolio output is institution-ready. Readable context, omissions and captions. Preserve technical export and presentation relationships. |
| `storage/serialization.py`, `storage/store.py`, `models/serialization.py`, graph validators | Establish closed schema registry, exact references, append-only/CAS and recovery before new record persistence. No reinterpretation of old records. Unsupported newer records fail closed in older clients; document migration/rollback limits before enabling purpose. |
| `attention.py`, `operations_provider.py` | Existing Portfolio completion remains; dossiers' preparation inventory is advisory unless a current owner-backed explicit teacher decision requires action. Do not silently promote advisory status to shared required attention. |

ADRs 0003–0008 govern Profile binding, Candidate/Selection, custody and disclosure. ADR 0009 remains accepted and separate; this draft does not implement its Case/Component/Pathway or external submission records. No legal policy is inferred from earlier research; no NJ cohort rules are activated.

## Minimal new canonical record families (proposed, freeze in Slice 2 before implementation)

These are conceptual identities, not already supported record types. Prefer existing exact revision references and authority models instead of duplicate fields.

- **Dossier preparation revision:** keyed by Portfolio and exact active Profile Binding; purpose, teacher-provided preparation context and human-readable scope, actor/time, predecessor and digest. Avoid institutional case identifiers as identity. Bind subject to existing Portfolio. Clarify scope/evidence purpose without claiming eligibility.
- **Local evidence source revision:** stable local evidence ID, exact revision, registered SHA-256 and byte length, bounded media kind, controlled local custody locator, collector/source attribution, relationship assertion with exact Portfolio Subject, registration authority and access policy. Optional predecessor/supersession. No external path in reviewer output. Register only supported PDF/image/text formats after size/type review. Explicitly separate original versus authorized derivative; each has own digest and provenance.
- **Evidence context revision:** exact selected evidence reference (producer Candidate source revision or local evidence revision), teacher-supplied task/assessment/prompt description, content area, requested criteria, rubric identity/version and optional rubric artifact reference, scorer and time as attributed statements, original/given/possible points or rubric ratings if actually known. For producer fields carry exact source semantics plus provenance; teacher annotation cannot overwrite authoritative producer values. No score scale conversion or aggregate grade.
- **Preparation review revision:** exact inventory inputs and profile requirement identities, advisory statuses with attributable reasons and optional teacher note; exact predecessor, actor/time and observed state. Distinguish teacher-reviewed gaps from machine observations. A return to unknown is preserved, never upgraded based on file existence.
- **Local handoff fact:** optional event referencing exact sealed Edition and local export digest and independently attributable transfer or acknowledgment evidence, decision authority, event type and event time; never fabricate from generation. No institutional case outcome, delivery service or approval model. Defer this record until Slice 11 after precise semantics.

Instead of adding a parallel Selection collection, local evidence should enter the existing curation pipeline through a purpose-limited typed source endpoint, after contract review establishes how identity and provenance stay disjoint. If that would contaminate existing publication-backed Candidate semantics, keep a minimal local-reference association that resolves into the same exact curation/Composition input contract; not an artificial producer. Decide at Slice 2 with graph examples and backward reader tests.

## Authority and evidence roles

Teacher/authorized collector may register provenance, attach explicit evidence, enter context, organize and seal only within granted purpose and subject scope. Student authorship/score is a **source assertion** (or exact producer claim), not implied by teacher collection. Institutional reviewer is a local audience role; verify explicit scope, purpose and permitted representations using existing audience/permission gates before any export. Role names, filename, Core roster membership or teacher access alone do not confer disclosure authority. External authority owns transfer receipt, approval and outcomes.

Evidence roles: `assessment_prompt`, `student_response`, `rubric`, `scoring_context`, `producer_feedback`, `teacher_context`, `supporting_cover_sheet`, `other_authorized_support`. Each role must have precise cardinality and allowed representations in the new Profile. These are local preparation roles, not governing NJDOE CRT categories. Reuse existing section/placement mechanism. Role is not proof of authorship, validity, completion or eligibility.

- Missing, unavailable, unreviewed, defective, and not applicable are distinct from present. A teacher's "not applicable" needs attributable rationale within the local profile, not a policy exemption. Multiple issues for one item must remain visible; do not force a Boolean completion.
- A producer summary/reference-only item may be selected for context if authorized, but cannot satisfy an original-response slot merely by existing. The Profile may describe preparation expectations and optional evidence; it cannot certify validity or legal sufficiency.
- Group work requires documented participant/individual relationship explicitly; group artifact or score is not evidence of individual authorship or individual result. Wrong-subject, denied, withdrawn, suppressed, changed, conflicting or stale sources fail closed. Historical evidence remains immutable and independently scoped.
- Local evidence registration: the first release copies approved exact original bytes into purpose-owned guarded custody, never into a canonical producer directory. No arbitrary persistent external path or automatic intake scan. Open authorized existing source using single-link regular-file/no-traversal/no-reparse checks; read bounded bytes from that opened handle, digest and validate stable source identity, fsync/atomic publication, exact compare/readback. Deny ambiguous changes and duplicate identity conflicts; same bytes can represent two explicitly distinct source assertions, never merge identities by digest alone. Store originals separate from rendered derivatives. A failed registration must not leave visible canonical record or release orphan bytes; reconcile only exact owned recovery target. Do not delete external source.
- Dossier preparation review and sealing are independent from local export; output audiences have current typed authorization. Do not expose suppressed item names, counts, reasons, source paths, existence or payload in ordinary reviewer-facing indexes, filenames, diagnostics or attention. Teacher's own protected preparation view may disclose review state only within scope. Exports include explicit bounded omissions meaningful to that audience, never a suppressed item identity.
- Export content cannot automatically authorize another channel or recipient. No Portia private access, school submissions, email/secure share, institutional authentication, approval or NJDOE upload.

## Exact edition and future regulated linkage

Bind Snapshot Plan to exact Portfolio ID, subject, Profile Binding/Revision, frozen Working Composition, each evidence/source revision and digest, context revisions, preparation review revision and permitted audience decision. Snapshot Seal records technical byte/manifest checks; a reviewer-facing generated representation is linked to the immutable edition and its verified export, not a substitute for either. A later source withdrawal, integrity failure or changed access does not mutate history; future use/re-export requires a fresh authority decision and may be blocked. Corrected dossier creates an exact superseding edition with preserved predecessor.

A future regulated Supporting Record Instance may reference immutable `(snapshot_series_id, edition_number, manifest_digest, export_artifact_id, export_digest)` plus exact proof/authority scope. It must independently evaluate applicable cohort policy and record validity/satisfaction/approval/delivery outcomes; no derived assumption from dossier local preparation. ADR 0009 remains in force.

## Freeze / implementation gate

Before Slice 2: confirm new purpose name, local-copy-first custody policy, separation of local evidence endpoint from producer Candidate source, role/template vocabulary and exact reviewer audience policy. Resolve data retention/correction and old-reader migration strategy, including how older Vitrine refuses only new unsupported record state without corrupting existing portfolios. Then freeze record schema/examples (healthy, wrong subject, withdrawn, reference-only, group ambiguous, stale source, two editions, attempted audience widening) and service authority matrix. Slices 3–13 retain #119's sequence; update requirements and tests without changing Core/producer public contracts absent a proven gap.

Review and acceptance: source contract only, no code changes, no network access to school systems, no production data or regulatory claims. #120 and #122 are part of the consolidated development cycle. There is no intermediate maintenance release. #119's eventual v0.5.0 cannot be declared complete until its entire installed synthetic journey and native release qualification pass.
