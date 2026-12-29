# B5 record and custody contract for ADR 0010

Accepted design, implementation pending. Scope is #124. The [examples](dossier-b1-examples.json)
are projections for review, never installable records. Where this contract
differs from the earlier drafts, including their optional local reference-only
path, B5 specifies the following single interpretation.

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
  previewing or installing never migrates. Before upgrade require coordinated
  access, quiescent writers, clean audit, verified restorable backup, expected
  revision/digest and confirmation that old clients cannot follow the new current state for
  **all Vitrine Portfolios in this workspace**. Other PDS namespaces stay unchanged.
- Managed in-place mode only. Under the existing write lock persist an upgrade intent with old marker and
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
- For managed in-place upgrades old clients must reject v2 marker, current pointer or state before mutation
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

## B3 requirements for independent review

These requirements refine the preceding steps. Filenames retain the original
B1 links. The contract revision inside each document controls.

### B2-01 — Export and reuse (D34–D37)

In snapshot_distribution.create_snapshot_directory_export, authorize before
lookup or reading material. Derive the allowed file set from the exact sealed
edition and reviewed projection. Independently compare each staged file's
length and digest to the sealed entry, including generated entries. Reject
extras and missing entries. Equality between two copies alone is insufficient.

Stage and publish only inside restricted custody. Immediately before atomic
no-replace publication recheck current authority, withdrawal, review binding
and expected state. Verify final bytes and persist the artifact before any
disclosure. Until then even a durable directory is inaccessible to recipients.
Revalidate the exact artifact and current representation grant immediately
before every path return, including cache hits, recovery and re-export.
If any gate fails, disclose no path or existence signal. Quarantine uncommitted
output for explicit reconciliation. Preserve prior committed history.
If custody cannot enforce that separation, disable dossier export.

### B2-02 — Managed in-place upgrade reconciliation (D38–D42)

Only for managed in-place upgrades apply this table before normal reads, writes, catalog rebuild, export and
historical access by upgraded clients. Require exclusive external exclusion
of legacy clients throughout transition and crash recovery. The writer lock
alone cannot fence legacy readers. If exclusion is unavailable defer upgrade.

| Marker / pointer | State and permitted action |
|---|---|
| 1 / 1 | Normal only with valid legacy history and no pending intent. With exact pending intent and unchanged preconditions resume or explicitly cancel before marker replacement |
| 2 / 1 | Recovery only. Check exact intent and old pointer. Create the intended successor if absent or verify its exact bytes if present. Advance pointer once under lock |
| 1 / 2 | Impossible ordering. Isolate for integrity investigation |
| 2 / 2 | Validate complete chain and transition receipt. With pending intent verify exact target and readback before completing receipt. Never append a second boundary |

Missing, unknown or inconsistent components in an existing store, unexplained
successors and conflicting intents stop recovery. Preserve evidence. Recheck
upgrade authority and backup before resuming. Release exclusion only after
verified completion or verified pre-marker cancellation. Old clients must
also be excluded from direct historical access where they cannot enforce policy.

### B2-03 — Single writer (D43–D45)

Refactor commit_record_batch to own lock acquisition, protected preparation,
publication, pointer advance and readback in one transaction. All helpers
require the same live transaction handle. No caller acquires a second lock.
Bounded private staging may precede acquisition. Under lock validate expected
revision, retry identity, source stability and grants before durable intent
and object publication. Recheck grants before pointer publication. Never
expose a registration through an object listing. On failure after object
publication preserve intent and quarantine until reconciliation under the
same writer protocol. A stale lock requires explicit inspected recovery.
A failed lock cleanup after pointer success requires readback, never replay.

### B2-04 — Preparation review binding (D46–D49)

Add required review_input and review_input_sha256 to preparation_review.
Hash canonical UTF-8 JSON of review_input alone using the existing canonical
serializer. Require exactly these keys, with explicit null for absent values
only where allowed by the underlying record.

- domain = "vitrine.dossier.review.v1", scope, identity (confirmed decision
  ref and exact year, class and student links), purpose, profile_digest
- sections (ordered section IDs and ordered ItemRefs with resolved revision
  refs and content digests, including reference-only publication digests)
- contexts (exact refs and digests in item order), observations (Profile slot
  order then item order, including acknowledgment actor, time and reason)
- audience (recipient scope, representation, policy revision, ordered
  disclosure decisions and allowed fields), decision (prepare or revise)

Use the same observations and decision as the review body. Exclude review ID,
digest, downstream Composition and later export grants to avoid cycles.
Reconstruct independently at confirmation, freeze, build and seal. Refuse
any mismatch and require a new review. Bind the digest into plan and manifest.
For re-export verify the sealed inputs and current authorization independently.
Later draft edits never retarget historical packets. A renewed execution grant
alone cannot change reviewed disclosure terms. An unchanged hash conveys no
authority. An unrelated workspace write requires fresh state validation but
does not by itself invalidate the reviewed content.

## B5 clarifications for #124

### F2 — Default desktop copy (D50–D57)

Scope is one trusted user on local storage with durable same-volume atomic
publication, enough free space and no sync or concurrent users. No service,
volume dismount or elevation required. Refuse if these guarantees or continued
authorized retention of v1 cannot be established. This protects against
accidental divergence within supported clients. It cannot prevent an older
binary or the same OS user from accessing the old files.

1. Resolve the Core workspace once. Source is `vitrine`, target `vitrine-v2`,
   private staging `vitrine-v2-stage-T`, control `vitrine-transition` beside
   both. Reject redirected, aliased or conflicting paths. Close old apps.
   Acquire the existing source writer lock and exclusive transition ownership
   in that order. Record a durable no-replace `vitrine-transition/intent.json`
   before staging. Bind T, workspace and source identities, expected marker,
   pointer and history digests, complete owned inventory, backup verification,
   target, actor and authorization. Never alter legacy records or pointers.
2. Copy only verified canonical history and required owned custody, including
   sealed snapshots and exports. Preserve keys, relative paths and exact bytes.
   Exclude locks, transient files and derived caches. Reject unexplained
   custody or unresolved work. Never clone the Core workspace, class trees
   or producer stores. Check shared external references separately, including
   class-scoped reflection templates. Block dependent use on drift and never
   overwrite a legacy template. Require separate versioned output paths before
   enabling shared writes.
3. Build the single forward state boundary, v2 marker and v2 pointer entirely
   in staging. Independently validate the chain, inventory and reopen there.
   Under lock recheck grants, backup, source identity and full inventory.
   Publish the complete directory atomically without replacement. Reopen it
   and durably publish `vitrine-transition/active.json` last, binding intent
   digest, source baseline, target identity and initial v2 state digest.
   Flush files and parent directories or require equivalent durability.
   Only then permit ordinary v2 operations and release locks. No caller sees
   a mixed marker and pointer in the published target.
4. Route every upgraded entry point through a common resolver before using
   storage/paths.py:vitrine_root, including direct state, historical, catalog,
   repair and export paths. With no transition evidence or sibling, follow
   ordinary marker rules. With valid active record require the exact v2 root,
   initial boundary and validated descendants. Never choose by timestamp,
   merge histories or fall back. A missing active record with any transition
   evidence requires recovery. Unsupported control data blocks access.
5. Pending intent without target permits authorized restart or cancellation
   after exact reconciliation of staging and unchanged source. Remove only
   verified transaction-owned staging on cancellation and archive the intent
   outside live control paths. A published target without activation permits
   completion only after exact verification of intent, source and destination.
   A lost success response after activation requires readback, never recopy.
   Preserve conflicting states for review. Never automatically clear stale locks.
6. Revalidate legacy baseline before each upgraded session, protected write
   and disclosure. On new legacy history, changed shared dependencies or
   missing baseline, halt affected use and preserve both histories for explicit
   owner reconciliation. Continue checking current authority independently.
   A legacy lock in use defers the check. No automatic reverse copy. This
   detection cannot enforce revocation against a legacy client. Qualify
   with a real old wheel proving it stays on v1 and cannot alter v2 through
   supported paths. Include backup and restore of both roots and control data.

### F2 — Optional managed in-place exclusion

Default to refusal. The optional managed in-place mode is offline
maintenance of a dedicated local store on a volume enforcing access controls.
Before intent creation a trusted maintenance service must first persist a reboot-safe denial policy, then hold an exclusive
volume lock through dismount of the ordinary mount, drain existing opens,
and expose a private maintenance mount solely to its separate service identity.
Require persistent denial of ordinary access across crash and reboot before
releasing the volume lock for private remount. Verify no alternate user mount,
share, sync replica or ordinary account can reach the store. A privileged
probe under each former client identity must fail to open marker, pointer,
records and historical paths. Include the previous wheel's direct state and
record loaders in synthetic qualification. A process list, user checkbox or
write.lock cannot prove exclusion.

Record an authenticated service attestation in the upgrade intent binding
transaction, volume and store identities, old state digest, service principal,
access policy digest, mount identity, boot session, probe outcomes and UTC time.
Verify issuer and live controls before each transition. After interruption
retain denial and require fresh attestation against the same transaction
before recovery. After completion expose v2 through an approved service
identity only, never restore direct legacy access. Shared user credentials,
ordinary system-drive folders or absence of this
service mean upgrade unavailable. This is a deployment prerequisite, not a
claim that the current Claw or Surface provides it.

### F3 — Fixed custody paths

Paths below use the managed workspace layout. In desktop copy mode replace
the leading `vitrine/` with `vitrine-v2/` for all custody paths, including
the original path above. The desktop transition intent and activation record
specified in F2 replace the managed upgrade intent and completion receipt.
Use these exact guarded paths. T is a fresh
32-character lowercase hexadecimal transaction ID. K is the lowercase hex
SHA-256 of the canonical request ID string. H is the custody token.

| Purpose | Path |
|---|---|
| Upgrade intent | `vitrine/dossier/upgrades/T/intent.json` |
| Registration intent | `vitrine/dossier/registrations/T/intent.json` |
| Operation receipt, including upgrade completion | `vitrine/dossier/receipts/K.json` |
| Owned original | `vitrine/dossier/objects/H/original` |
| Private copy | `vitrine/dossier/staging/T/original` |
| Quarantine disposition | `vitrine/dossier/quarantine/T/hold.json` |

Quarantine restricts bytes in place. Bind hold to intent, object identity,
digest and failure stage. A missing hold never makes an orphan accessible.
Keep snapshot packages under existing snapshot paths. Exclude the entire
dossier subtree from list_record_keys and _validate_canonical_write_history.
Do not relax validation under state/records or state/records-bounded-v1.
Canonical dossier records still use the record store. Audit custody separately
under the writer lock against reachable records and intents. Reject unknown
entries, redirects and collisions. Receipts are derived witnesses only.
Recover a missing receipt from verified committed intent and exact history
before retry, never from file existence alone.

### F4 — Exact review projection

The independent two-item review_vector in the examples defines all required
keys recursively. Reject extras. Use storage.serialization.canonical_json_bytes
(sorted keys, indent 2, UTF-8, final LF) for both token and review hashes.
Hash only review_input. Its digest fields are lowercase hex projections of
SHA-256 values. Synthetic repeated digits represent assumed upstream digests.
In this projection revisioned links use {id, revision} within their named
kind. Item kind selects the exact producer or local join. The first observations cover required slots, then one per item. Optional slots are omitted. The task is absent in this separate vector. Only reference_only
uses a null content_digest. Every producer carries publication_digest, including
when copied. Local items have null publication_digest and required content_digest.
Absent slot item_id and absent acknowledgment are null. A present acknowledgment
has the illustrated fields. All other keys are non-null. Empty sections remain
in Profile order. The vector is private review material and cannot be exported.
