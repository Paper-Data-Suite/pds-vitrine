# B1 record and custody contract for ADR 0010

Proposed, design only. Scope is #124. The [examples](dossier-b1-examples.json)
are projections for review, never installable records. Where this contract
differs from the earlier drafts, including their optional local reference-only
path, B1 proposes the following single interpretation.

## Source reconciliation

Reviewed Vitrine tree `7eb98a2a599ae78b6e5e111f9d2c5a1fee8f4cb9` and draft
`76db00d3a7db43f7c1141d399830bcd44f4c309e`. Keep these changes in the
owning services when implementation is authorized.

| Current boundary | Required change |
|---|---|
| `portfolio_setup.py:66`, `candidate_services.py:503`, `curation_services.py:438` | Explicitly admit the new purpose with validated Profile and gates at setup, discovery and mutation. Never broaden all purposes |
| `models/candidates.py:CandidateSourceEndpoint`, `models/curation.py:PortfolioSelection` | Preserve exact publication, producer, Candidate and Evaluation. Local documents enter only through the typed join below |
| `models/curation.py:207`, `models/curation_workflow.py:983` | Use the existing Composition and pointer. Validate both halves together, including local-only work where producer arrays may be empty |
| `models/snapshot_workflow.py:135`, `models/snapshots.py:322`, `snapshot_distribution.py` | Extend the plan, entry, inventory and verifier together. Keep one series, attempt, seal and export path |
| `models/sources.py:29`, `candidate_services.py:562`, `concord_artifact_context.py:177` | Current scored routing cannot safely accept future academic evidence. Require a separate registered reader and registration checks before opt-in |
| `storage/models.py:85,119,143,179`, `storage/serialization.py:236`, `storage/store.py:685,753,1066,1293` | Version marker, record dispatch, state history and current pointer coherently. Validate the entire graph before publication |
| `teacher_handoff.py`, `operations_provider.py` | Respect session invalidation and required-only, privacy-minimal attention |

## Wire choices

Use existing canonical JSON rules, identifier validation, ActorAttribution,
ProfileRevisionRef and DigestReference. Reject duplicate keys, extra fields,
unknown tags, Boolean revisions, negative lengths, malformed UTF-8 and naive
timestamps. Use positive integer revisions, UTC instants, lowercase SHA-256
over exact bytes, bounded text (4,096 Unicode characters per description,
256 per label), no executable markup. A ref always includes kind, immutable
identity and exact revision where revisioned. A digest supplements identity.

Scope = (portfolio_id, portfolio_subject_id, profile_binding_id,
profile_revision {portfolio_profile_id, profile_revision}). Require exact
agreement with the existing Portfolio and confirmed Subject, year/class
links and identity decision at the observed state. Reject unresolved
transitions. A new binding requires a new association and review.

Require separate administrator decisions for Profile activation and store
upgrade. Bind activation to the workspace, exact template revision and purpose.
Bind upgrade to the store identity, old state digest and target schema. Neither
authorizes reading an item. For local-only presentations check the same
audience and representation grants even when the producer list is empty.

Each new revision has exactly schema_version "2", record_type, id, revision,
predecessor_ref, scope, actor, recorded_at, authority_ref and the following
kind-specific fields. Revision 1 has null predecessor. Later revisions
reference the previous head of the same identity and scope, increment by one
and retain all older revisions. No forks, cycles, ambiguous heads or dangling
references. Operation receipts additionally bind request_id, canonical intent
digest, observed state revision and resulting revision/digest. A receipt never
renews a grant.

| record_type | Additional fields and constraints |
|---|---|
| local_evidence | media_type, byte_length, sha256, origin_kind (paper_scan or supplied_document), creator_assertion (unknown, teacher_asserted or producer_confirmed with exact supporting reference for confirmed), attributed_subject_ref, custody_token, registration_intent_id, disposition (active or withdrawn). Collector is actor. No external locator. A replacement gets new custody. Withdrawal references prior bytes without recopying them |
| local_association | evidence_ref, evidence_sha256, section_id, role, decision (include or remove). One active join per evidence revision, role and scope. Reuse a document in another scope only through independent authority and registration |
| assessment_context | item_ref, task, content_area, score, scale, scorer, scored_at, rubric_refs, feedback_refs. Each field is tagged unknown, missing, unavailable or known. Known requires value, origin and exact attribution. Teacher values bind actor/time. Producer values bind publication, source revision and field path. Preserve raw scale and attempt. No cross-source totals. Artifact links resolve to authorized item refs |
| preparation_review | ordered_item_refs, context_refs, observations, decision (revise or prepare). Each observation binds Profile slot, exact item ref or null for absent slot, state from ADR 0010, reason_code, acknowledgment or null. An acknowledgment binds actor, time and reason. One observation per expected slot and separately per included item. Require context coverage for every item, including explicit unknowns |
| handoff_fact | edition_ref, seal_id, manifest_digest, logical_inventory_digest, export_artifact_id, directory_inventory_digest, event_kind (transfer_reported or receipt_reported), occurred_at, external_evidence_ref, external_evidence_digest, reporting_party_ref. Require verified correspondence and an attributable independent receipt or transfer record. Corrections append a superseding fact. No automatic event from exporting |

### Joining producer and local evidence

ItemRef is a closed union. Producer holds selection_id, placement_id,
candidate_id and candidate_evaluation_id. Resolve these through the existing
Selection, Placement and Candidate endpoint, including exact publication and
artifact revisions. Local holds only local_association_ref. Resolve to the
exact registration. Do not create an empty producer stub. Repeated use of
identical bytes with different attribution remains distinct.

For dossier purpose only, require one `dossier_composition` companion keyed by
(portfolio_id, composition_revision) in the same commit as the base Composition
and pointer. Fields are schema_version "2", record_type, scope,
composition_revision, sections (ordered section_id and ordered ItemRefs),
context_refs, review_ref and content_digest over the canonical companion
excluding that digest. Base Composition supplies actor, time and predecessor.
Exact ordered flattening must equal the reviewed list. Filtering to producer
items must reproduce the base placement order and exact selections under the
existing arrangements. Derive local positions from the same ordering. Reject
duplicates, mismatches, absent companions or companions on other purposes.
Local-only work needs no producer record. Empty combined work cannot freeze.
Changing any reviewed input invalidates that review for new use.

Version the existing plan and manifest for dossier purpose. Bind scope, exact
Composition and companion digest, review, audience_context_id, decision refs,
source revisions, authorized inventory and output order. Each planned local
entry binds entry_plan_id, plan_position, section_id, ordinal, semantic_role,
content_class, materialization_kind = copied_local_original, association and
evidence refs, media_type, source digest/length, output digest/length and
derived relative output path. Source and output identity of bytes must match.
Producer, renderer and external path fields are forbidden. Existing producer
reference, copied source and generated variants retain their own invariants.
A generated index or preview has its own renderer/version, input refs,
configuration and digest. It cannot substitute for an original. Reviewer
outputs use a fresh contiguous order and safe generated names. Verify the
exact output file set and bytes, including generated material, before success.

## Storage transition and rollback

- Existing stores stay v1 until an authorized explicit upgrade. Reading,
  previewing or installing never migrates. Before upgrade require exclusive
  access, quiescent writers, clean audit, verified restorable backup, expected
  revision/digest and confirmation that old clients will lose current access
  to **all Vitrine Portfolios in this workspace**. Other PDS namespaces stay unchanged.
- Under the existing write lock persist an upgrade intent with old marker and
  pointer digests, target identities and transaction ID. Replace store.json
  with a v2 marker requiring runtime v2. Publish a v2 state revision referencing
  the unchanged v1 records and previous revision digest. Atomically advance
  current.json to that revision with schema_version "2". Read back the full
  chain before marking complete. No dossier write during transition.
- A v2 reader accepts intact v1 history and a single forward boundary. Keep v1
  record bytes and keys untouched. V2 record envelopes dispatch by explicit
  version and kind, including versioned Profile, plan and manifest variants.
  Never reinterpret unknown records as absent. Preserve v1 serializers for
  legacy bodies. Invalidate derived catalogs and rebuild only from validated
  state. Never fall back to an older current pointer.
- Old clients must reject v2 marker, current pointer or state before mutation
  or current export. Marker alone is insufficient because load_current_state
  reads the pointer directly. An explicit historical v1 read does not convey
  current access or re-export authority. Require real old-wheel refusal tests
  before activation. An interrupted upgrade blocks ordinary operations until
  exact transaction reconciliation. Never downgrade in place. Restore a
  verified backup into a separate root after preserving intervening history.

## Registration, crash outcomes and retention

Proposed first limits are 32 MiB per nonempty PDF/PNG/JPEG, 100 pages per
PDF, one frame per image, 40 million decoded pixels per image or rendered
page, 100 items and 256 MiB total original bytes per edition. Reject over-limit
inputs before allocation where possible. Require bounded trusted inspection,
actual type agreement, no encrypted, active, embedded-file or malformed
content. Unsupported validation means unavailable. Preserve exact bytes
including metadata. If the original itself would disclose prohibited content,
withhold it. A later separately reviewed derivative needs its own lineage.

1. Authorize before opening. Require an explicit independent source outside
   managed module stores. Walk guarded components, reject traversal, links,
   reparse points, hardlinks, streams, special files and ambiguous identities.
   Bind the opened handle, identity, size and stability through copy and
   recheck at confirmation. Refuse where guarantees are unavailable.
2. Use exclusive staging in Vitrine custody on the destination volume.
   Derive custody_token as SHA-256 of canonical [local_evidence,id,revision]
   with the literal string "local_evidence". Publish beneath
   `vitrine/dossier/objects/<token>/original`. Verify staged length and digest,
   flush bytes and durable intent before atomic no-replace publication.
   No user filenames in storage keys. Never move or delete the source.
3. Revalidate authority, context and expected state under the protected
   commit sequence. Verify owned bytes again and commit exact records using
   commit_record_batch with expected_state_revision. No nested writer lock.
   Registration and later selection are separate commands. Exact authorized
   retry returns the existing receipt only after full agreement. Changed
   intent under the same ID, stale state or conflicting bytes require review.
4. Before publication discard only verified owned staging. Published bytes
   without a reachable registration remain quarantined. Reconcile only by
   matching the durable intent, bytes and state. Respect orphan record/state
   collisions. No inferred registration or automatic deletion. After pointer
   publication, uncertain readback requires rereading history before retry.
   A reachable record with missing or corrupt bytes blocks dependent use.
   Only verified exact restoration can repair it. Different bytes require
   a new revision. Never repair from an arbitrary external path.
5. Retain registered bytes and history under restricted custody. Withdrawal
   immediately blocks new preview, selection, build, export and re-export,
   including from prior editions. Preserve internal integrity verification
   where authorized, independently of live availability. A correction needs
   new context, review, Composition and successor Edition. Revoke managed
   access where possible and report external copies as outside local control.
   No automatic purge. A binding deletion obligation requires a separately
   authorized retention process, including backups and a minimal disposition
   record. Never report unavailable bytes as verified.

## Before activation

Require synthetic checks for every interruption boundary, equality at each
limit and rejection one unit over, mixed-version reopen, concurrent writers,
failed pointer readback, changed scope, conflicting retries, audience
non-disclosure and producer-independent verification. The design examples
exercise reasoning about those requirements. They provide no runtime proof.
