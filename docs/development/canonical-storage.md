# Canonical Storage Development Guide

Vitrine canonical storage is available from:

```python
from vitrine.storage import ...
```

It persists the immutable `vitrine.models` records beneath one existing Core
workspace. It does not create a workspace implicitly.

## Bootstrap

```python
from vitrine.storage import commit_record_batch

result = commit_record_batch(
    workspace_root,
    records,
    expected_state_revision=None,
)
```

The complete candidate graph must pass existing runtime graph validation.

## Later commits

```python
result = commit_record_batch(
    workspace_root,
    new_records,
    expected_state_revision=current_revision,
)
```

A stale expected revision raises `VitrineStorageConflictError`. Exact replay at
the correct expected revision returns `no_op=True` without advancing state.
Existing semantic keys cannot be rewritten with different bodies.

## Reads

```python
from vitrine.storage import (
    load_current_record_graph,
    load_state_revision,
)

current = load_current_record_graph(workspace_root)
historical_state, digest, historical_graph = load_state_revision(workspace_root, 1)
```

Current and historical reads use canonical JSON only. They do not require or
create SQLite.

Issue #111 preserves historical direct-identity record paths while new record
identities use bounded custody. Use `resolve_record_revision_path(...)` when a
caller needs the exact canonical file for a semantic key. The historical
`record_revision_path(...)` helper continues to describe the legacy layout and
must not be used to reconstruct the current writer path.

## Audit

```python
from vitrine.storage import audit_canonical_storage

issues = audit_canonical_storage(workspace_root)
```

The audit is read-only. Do not treat an audit failure as permission to repair or
select another revision automatically.

## Derived catalog

```python
from vitrine.storage import rebuild_catalog, query_catalog_records

rebuild_catalog(workspace_root)
rows = query_catalog_records(workspace_root, state="current")
```

Catalog rows are discovery metadata, not canonical authority. A missing, stale,
incompatible, or corrupt catalog must be rebuilt explicitly after canonical state
validates.

## Locks

Ordinary commits and catalog rebuilds use separate exclusive locks.

```python
from vitrine.storage import inspect_write_lock, clear_write_lock

inspection = inspect_write_lock(workspace_root)
clear_write_lock(workspace_root, expected_sha256=inspection.sha256)
```

Clearing is a recovery primitive. Do not clear a lock based on age alone.

## Validation

Focused persistence validation:

```powershell
python scripts\validate_canonical_storage.py
```

Focused tests:

```powershell
python -m pytest `
  tests\test_storage_models.py `
  tests\test_storage_paths.py `
  tests\test_storage_commits.py `
  tests\test_storage_reads.py `
  tests\test_storage_catalog.py `
  tests\test_storage_diagnostics.py `
  -q
```

Complete repository validation remains:

```powershell
.\run_tests.ps1 -CoreWheel C:\path\to\pds_core-0.6.0-py3-none-any.whl
```

All persistence tests and validation scripts use disposable workspaces and must
leave the configured user workspace untouched.

## Identity-history records

Canonical storage may contain registered records that do not belong to a required
`VitrineRecordGraph` collection. Portfolio Subject identity-history records are
validated through the identity-state projection in addition to ordinary graph
validation.

A duplicate active exact roster reference is preserved as a diagnosable identity
conflict so explicit merge/split/invalidation can resolve it. Other malformed
identity history remains a fatal guarded-write/storage-integrity error.

Use `load_current_records()` when a caller requires both graph records and
identity-history records. `load_current_record_graph()` remains the exact
foundational graph view.

## Portfolio Profile policy state

Canonical storage validates the supplemental Profile policy projection in addition to the foundational graph and Portfolio Subject identity state. Profile lifecycle, Binding, overlay, and migration decisions therefore receive the same expected-state and append-preserving guarantees as other Vitrine canonical records.

## C23 · Correcting and withdrawing local dossier evidence

The [B5 contract](../design/dossier-b1-records.md) governs this experiment.
Only the private Linux desktop lab supports the following lifecycle. It requires
a marked fictional workspace, trusted private directories, a verified baseline
and a quiescent writer. No production menu, v1 registry or deployment migration
uses these methods.

| Operation | Durable effect | Subsequent use |
|---|---|---|
| Register | Revision 1, an independent owned original and receipt | The exact active revision may be read with fresh permission. |
| Correct | A new revision with its own original and immediate predecessor | Earlier originals remain available to internal integrity checks. A stale request cannot silently follow a correction. |
| Withdraw | A new disposition referencing the preceding original's custody token | All revisions of the identity are blocked from new content reads. No bytes are copied or deleted. |
| Retry | Read back an exact committed receipt | No new revision or permission. |
| Recover a missing receipt | Reconstruct the receipt from verified reachable history and owned bytes under the writer lock | A conflicting receipt is preserved and requires investigation. |

### Writer and recovery boundaries

The writer and replay both enforce a single contiguous chain per evidence ID.
Every successor keeps its portfolio, subject, binding and profile revision.
Withdrawal also preserves origin, media type, length and digest. In this lab a
withdrawal is terminal. Register any subsequently authorized evidence under a
fresh identity. The source and all prior originals remain unchanged.

Before publishing a staged original, the adapter checks permission and source
stability and the writer checks the expected state again. Final permission
precedes allocating the immutable state revision. A late permission denial
after publication records a hold against the exact intent, object identity and
digest. A hold restricts the object in place. Never infer a registration from
a file, even if writing the hold itself failed.

Use `DesktopLab.audit()` for strict inventory and receipt checks. Unexplained
entries, redirects, leftover staged files, missing receipts or quarantine
require review before new writes or ordinary reads. `reconstruct()` is an
internal chain inspection used during recovery and does not grant content
access. `read_current()` checks exact context and intent, active head, live
permission, history, inventory and bytes. Receipt recovery does not reactivate
withdrawn work. A leftover lock requires separate inspection. There is no
automatic stale lock removal or orphan adoption.

### Remaining integration

The lab checks scope continuity, not live institutional enrollment or initial
profile admission. Its grant and media-inspection callbacks are synthetic.
The operational record registry, institutional profile and identity checks,
independent bounded media validation, association and review invalidation,
downstream export enforcement, native Windows custody and administrative
repair remain separate work. Existing external copies cannot be revoked by
this lab.

Run `python -m pytest tests/test_desktop_lab.py tests/test_dossier_registration.py tests/test_local_custody.py tests/test_registration_commit.py` in a disposable Linux development environment.

## C24 — Local dossier records in the synthetic desktop store

The Linux lab now keeps profile activation, evidence inclusion and removal,
assessment context and preparation reviews in the same revision history as
local evidence. The original v1 store remains unchanged. A new institutional
binding needs an existing unbound portfolio, one confirmed student link and
a matching current roster entry. This deliberately excludes ambiguous and
multi-link identities until a selection workflow exists.

A teacher can correct a score without editing an original document.
Known teacher entries, unknown, missing and unavailable values stay distinct.
Rubric and feedback references must resolve to included items of the right
role in the same dossier. Removing an association keeps its history.
Preparing a review requires an acknowledgment for each missing required
role. The review records item order, assessment revisions, audience and
disclosures. Changing a score, removing work, replacing its original or
withdrawing it invalidates the old preparation. Unrelated evidence does
not require another review.

The internal Draft builder is for trusted fixtures. DesktopLab.commit_dossier
checks the proposed change and expected state under the writer lock.
Review publication and freshness checks require individual disclosure
approval. The policy callback is synthetic. Freshness alone never grants
permission to distribute work. Interrupted writes with surplus files require
inspection and cannot be silently adopted on retry.

Run `python -m pytest tests/test_dossier_records.py` alongside the C23 tests.
This does not enable application routing, teacher menus, cross-class batches,
producer imports, freeze, export or native Windows operation.

## C25 — Prepare portfolios across classes

The private Linux lab screen `vitrine.dossier_preparation.run_preparation`
uses a trusted Preparation session and an existing set of bound student
responses. It is deliberately separate from the operational Home menu.
The session supplies the actor, timestamp, authority and live policy for
one interaction. The inspect_assessment decision covers the roster label,
current assessment details and review status for that response.

1. Choose one or several classes, or ALL. A single class opens directly.
2. Choose work needing attention or all work. Select responses by number
   or use ALL within the displayed list.
3. Choose A to enter the assignment, subject and scoring scale together.
   Leave a field blank to keep each student's existing value. A score can
   be changed only with one response selected.
4. Check the proposed changes by student. Enter confirms nothing by
   default. Answer Y to save once. Only changed dossiers need fresh review.

A saved group uses one pointer update with up to 250 assessment records
within the existing size limits. The lab rechecks selection, state, roster
and permissions. A denied member stops the group. Replay rejects duplicate
contexts, differing shared edits, individual field changes and changes to
an existing score's scale. Unchanged fields retain their original attribution.
The screen never prepares, approves or shares a dossier automatically.

This version requires distinguishable work labels and valid evidence links.
Resolve ambiguous responses or broken references before editing. It does
not yet provide an original viewer, a reusable template library or Windows
qualification. Run `python -m pytest tests/test_dossier_preparation.py`.

## C26 — Reuse an assessment in another class

On the synthetic preparation screen, select one response with an assignment
and choose **S. Save template**. Give it a name and check that the wording
is suitable for every student. The saved text is a snapshot of the assignment
(including any prompt text), subject and scoring scale. It excludes student
scores, scorer details and feedback. Names belong to one teacher within this
workspace. Saving a new name leaves existing templates and reviews unchanged.

When there is one included prompt or rubric document in the source portfolio,
the teacher can require an exact match. Multiple candidates are never picked
automatically. Choose **T. Use template** after selecting responses across
classes. Check the proposed changes and skipped responses before saving.
A required original must already be included under the same role in each
destination. A prompt match is a prerequisite. A rubric match links the
destination's own rubric to the response. No document is copied between
students. Missing or ambiguous matches, conflicting rubrics and changes to
an existing score's scale are skipped. A permission failure stops the save.

The internal assessment_template record retains its source context revision,
selected associations and content digests. The template is immutable.
The lab checks ownership, current roster identity, active originals and
policy for reuse. The match_template decision covers the selected response
and permission to compare the specified evidence within that portfolio.
The assessment revision retains the applied template reference. Replay
validates the local links and preserves individual fields. Later changes
to a template source do not rewrite past assessments.

Tests use fictional classes and local originals. Run
`python -m pytest tests/test_dossier_preparation.py`. This screen does not
import missing files, approve disclosure, or enable operational deployment.

## C27 — Add a shared prompt or rubric

Select responses across one or more classes and choose **D. Add shared
prompt or rubric**. Select a blank assignment prompt, a blank rubric or
both by number. Check the list before confirming. This adds originals at
the portfolio level, once per portfolio even for several selected responses.
Use **T. Use template** afterward to link a matching rubric to a response.
Student scores, feedback and response files stay unchanged.

- Matching originals need no action. Different originals are never replaced.
- With conflicts, Y skips affected portfolios. K keeps the differing
  originals and adds the missing documents explicitly listed for K.
  Unresolved permission or ambiguous evidence cases stay excluded.
- Enter cancels. No sharing or review approval occurs. Changed portfolios
  require another review. A save accepts up to 250 new documents.

The synthetic desktop caller supplies an Intake with a finite list of
fictional-inputs paths and a trusted media inspector. Without that dependency
the menu stays unchanged. The inspector must admit only reviewed common
materials. A file extension or matching digest cannot establish suitability
for classroom reuse. No production file picker or scanner is enabled.

The distribute_original policy decision covers the teacher, workspace,
destination, document digest, role and stage. Each destination gets its
own registration. The selection and originals are checked again after
confirmation. Only after registration does a single revision include the
approved links. If interrupted between completed registrations, select the
same files again. Matching verified registrations can be reused without
duplicating the originals. Unfinished custody transactions, missing receipts
and stale locks still require separate recovery. The workflow never adopts
an unverified file. This is not a single transaction over the file copies.

Run `python -m pytest tests/test_dossier_preparation.py -k distribute`
in the isolated Linux environment.

## C28 — Portfolio readiness across classes

The trusted synthetic desktop caller can open
`vitrine.dossier_dashboard.run_dashboard(session, read=..., output=...)`
with the same Preparation session used by the response editor.
Select one or several classes, then choose a list. The class selection
stays in place after a save. Each bound portfolio counts once, including
portfolios with no student responses. Students without an institutional
portfolio binding are outside this view.

| List | What the teacher sees |
| --- | --- |
| N | Everything needing attention, including portfolios ready for review |
| W, P, R, S | Missing student work, prompt, rubric or scoring information |
| D | An included item lacks assessment details, or a response needs an assignment |
| C | An earlier review needs another look or revisions were requested |
| V | All required evidence roles and assessment records are present for review |
| X | Roster, access, size or linked evidence needs individual attention |
| A | All visible portfolios, including current reviews with acknowledged gaps |

Lists can overlap. A changed portfolio can be ready for another review.
Reviewed means the preparation decision is current and permissions were
checked. Neither status approves sharing. Previously acknowledged gaps
stay visible on the reviewed row without triggering repeated tasks.

Select portfolio numbers or ALL to edit responses, apply a template or
save a template from one response. Select specific responses when prompted.
With trusted intake enabled, B adds shared originals even before the first
response arrives. F assigns common task text to supporting documents with
no assessment record. Other fields start as unknown. Existing assessment
records are left alone. Review the selection before saving.

The inspect_dashboard decision covers visibility of a portfolio and
its class and student label. Denied portfolios are omitted from counts.
Individual assessment and review checks still apply. Exceptions cannot
be edited through this screen and do not prevent edits elsewhere.
Preview refresh checks the state and displayed identities before save.
The lab does not expose its internal projection through the operational
Home menu. Review decisions, disclosure and export remain separate.

Run `python -m pytest tests/test_dossier_dashboard.py tests/test_dossier_preparation.py`
in the synthetic Linux environment.

## C29 — Guided review

In the synthetic desktop dashboard, choose classes, open a readiness list
and press **G**. The queue includes accessible, unreviewed portfolios in
that list with at least one included item. It does not expand to other
classes or new portfolios as the teacher works.

- **I** opens inspection. Accept the order or give all item numbers,
  keeping each section together. The teacher sees the intended audience,
  originals in order and permitted assessment details. The preceding
  preparation screen is private to the teacher.
- **E** edits details without leaving the queue. After an edit, inspect
  the current version again. Missing context must be supplied before review.
- **P** marks preparation complete after inspection. Give a separate
  explanation for each missing expected original. Leaving a reason blank
  defers the portfolio. **R** records a request for revision.
- Confirm the individual decision to save it and advance. **S** skips
  the portfolio. Enter at the action menu stops the queue. Earlier saves
  remain in place. The summary lists pending portfolios still visible.

The lab host passes `review=ReviewTools(resolve, inspect)` to
`run_dashboard`. Without both services the caller should omit review.
The resolver receives canonical request bytes identifying the workspace,
actor, state, portfolio and ordered revisions. It supplies a readable
recipient label and the exact authorized audience vector, including
per-item disclosure decisions. It must be read-only and safe to call
under the writer lock. No default grants are generated.

The inspection callback receives a title, media type and verified bytes.
It must show the original in full and return True only after inspection.
The policy must authorize inspect_review_original for preview, read and
confirmation. The dashboard rechecks the roster, state, audience and
permissions before saving. Reasons cannot bypass missing permissions or
invalid evidence. A review decision does not freeze, share or export work.

Run `python -m pytest tests/test_dossier_review.py` in the Linux lab.
Tests use a synthetic resolver and byte-checking viewer. Interactive native
viewing and operational audience resolution are separate integration work.

## C30 — Local portfolio packets

In the Linux synthetic dashboard, select the classes, then **E. Preview
and export reviewed portfolios**. Pick one, several or ALL of the listed
portfolios. Each gets its own directory. Check the intended audience,
document order and allowed fields before confirming the contents, seal
and local export separately. A class selection never grants access across
students. Only use locations marked verified. No transfer or receipt by
an external party is implied.

Open `00-cover.html` in the verified folder. The print-friendly cover links
to `01-index.html`, which links to the original documents in reviewed order.
The generated pages omit roster identity, source paths, private review
observations and decision identifiers. Original bytes are unchanged.
Permitted text and originals can themselves identify a student. The
teacher-facing screen maps each verified folder to its student.

The trusted lab uses the current ReviewTools resolver and a separate policy
decision at each packet stage. The packet_item decision covers each exact
original and its allowed fields. The packet-level decision covers the whole
plan including the generated pages. Denial stops the remaining work. Earlier
verified results stay committed. A retry revalidates the current grants,
exact review, inventory and bytes before returning a previous location.
A revised review produces a new directory and retains the prior record.

The local-only plan embeds the working composition, pointer, ordered
dossier companion, renderer version, reviewed inputs and exact inventory.
Freeze and seal confirmations are session-scoped. The seal is a content
digest. The v2 lab persists the complete plan and seal in a single
packet_export revision after verifying the published output. It does not
create a production Snapshot Edition or change v1 snapshot routing.

Publication uses the private synthetic workspace's vitrine-v2-packets
directory. It requires an isolated teacher-owned account with no recipient
access. Directory publication refuses replacement. Pending directories and
unrecorded output are restricted to the lab and require inspection after
interruption. Never distribute the parent directory. Do not use this lab
for real student data or shared storage.

Run `python -m pytest tests/test_dossier_export.py` with synthetic fixtures.

See the [C31 integration audit](c31-integration-audit.md) for reproduced blockers and the remaining teacher handoff checks.

## C32 — Review again when sharing rules change

In the synthetic dashboard, choose your classes. If the audience or what
it may see has changed, choose **U. Review again**. Only affected students
appear in this queue. Inspect each item in the previously reviewed order,
check the audience and allowed details, and confirm a new decision. Skip
a student to leave that portfolio pending. Your classes stay selected.
Other current portfolios remain available under **E**.

A new decision preserves the student’s work and earlier packets. It does
not recall copies already exported. If sharing permissions cannot be
checked, look under **X. Exceptions** and restore access before trying
again. A further change during confirmation stops the save.

The trusted review host must resolve current terms locally during dashboard
refresh under the lab lock. The resolver must not prompt or re-enter the
store. A dashboard without ReviewTools shows recorded preparation status
only and cannot export. Export always checks permissions independently.

## C33 — Keep earlier review copies readable

Exporting a previously exported review checks the original folder in its
original format. No extra teacher action is required. A later review can
use a newer format without replacing the earlier copy. The application
still checks permissions and the files before returning a location.

If the application cannot recognize a recorded format, preserve the
workspace and use a version that supports its history. Do not rename,
rebuild or overwrite earlier copies to make them open.

For maintainers, keep the complete local HTML v1 plan and page generator
in dossier_packet_v1 unchanged. Add future formats under distinct IDs in
dossier_packet. Replay selects the recorded ID and reconstructs the exact
plan, inventory and seal against the historical projection. The default
applies only to an unexported review. Reopening validates record history.
Verification of the external folder occurs during authorized export reuse.
The only shipped lab format here is vitrine-local-html-v1. The second
format in tests/test_dossier_packet_history.py is a simulated upgrade.

See [C34 classroom measurements](c34-classroom-performance.md) for synthetic timings, read counts and remaining performance limits.

See [C35 individual review and export](c35-individual-performance.md) for the session boundaries, measurements and remaining work.

See [C36 dashboard performance](c36-dashboard-performance.md) for replay validation, queue return and timing boundaries.

See [C37 sustained queue](c37-sustained-queue.md) for a full class, repeat export and interrupted review.

## C38 — Review with shared explanations

In the synthetic dashboard, choose one or more classes and open **Needs
attention** or **All**. Check which students are listed.

1. If you have the assignment prompt or blank rubric, use **B. Attach a
   shared prompt or rubric** when document intake is available. Select
   the students and check the preview before saving. Never distribute
   marked work as a common document.
2. If materials are genuinely unavailable for the same reason, choose
   **H. Review with shared explanations**. It appears when at least two
   portfolios in the review queue lack the same prompt, rubric or scoring
   information. Use **G. Guided review** for entirely individual answers.
3. Enter a reason once for each shared gap. For example, “The prompt was
   given orally during the discussion.” Keep names and private details
   out of shared text. Press Enter to answer individually for that gap.
4. Inspect the student's work and choose **P. Prepare**. Check the
   explanations shown. Type a number to change one for this student
   only. Press Enter when asked for a replacement to defer this review.
   Confirm only when the explanations fit this student and audience.

Suggestions expire when you leave the queue. A confirmed review keeps
its own explanation. Student work always needs an individual explanation
if missing. Changes to the student's included work or assessment context
during the queue require individual answers. A student with a document
already attached receives no explanation for its absence.

### Classroom measurement

Run `python -B -m scripts.measure_dossier_queue --shared` for the shared
workflow. Omit the flag for the [C37 individual baseline](c37-sustained-queue.md).
The Linux fixture uses 30 students out of 90, each missing the same three
supporting materials.

| Measure | Individual | Shared |
| --- | ---: | ---: |
| Free-text explanations | 90 | 3 |
| Inspections and explicit confirmations | 30 each | 30 each |
| Dashboard answers including two exports and exit | 194 | 107 |
| Median per review | 2.71 s | 2.61 s |
| Slowest review | 3.52 s | 3.72 s |
| Review queue processing | 81.32 s | 79.92 s |
| Class export | 80.40 s | 65.63 s |
| Repeat export | 16.91 s | 19.21 s |

The 87 fewer answers come entirely from reduced typing. This count excludes
the initial seven-answer assessment setup and separate recovery exercise.
The shared run verified the correct original in all 30 packets, unchanged
files on repeat export and reopening an interrupted individual decision in
another class. Timings are single scripted observations on a shared executor.
They exclude teacher reading and typing. Export code was unchanged.

## C39 — Create missing portfolios from class rosters

In the synthetic desktop dashboard, choose **M** even when no portfolios
are visible. Pick class numbers separated by commas or type **ALL**.
Check the school years and names, then confirm once. Enter cancels.
Open **Missing work** to start adding evidence.

- **Create** starts a separate portfolio for that class, year and student.
  Matching names or student numbers across classes never merge students.
- **Keep** preserves an existing portfolio, including an older portfolio
  without an institutional profile. Setup does not activate older portfolios.
- **Check student links** leaves uncertain matches for individual attention.
  Students outside the setup permission are skipped without showing names.

A single confirmation covers up to 250 new portfolios within the existing
one-million-byte command limit. Select fewer classes if the list is too large.
A changed selection, stale revision or denied creation stops the batch.
Reopen and preview again if the save result is uncertain.

The v2 lab records creation data in each new institutional binding. Replay
derives the subject, teacher-confirmed class link and portfolio from the
exact reference and creating actor and time. A roster fingerprint guards the
confirmed student details at write time. The writer checks creation and
activation permissions twice and publishes the group in one revision.
The original store and Core rosters remain unchanged. Older lab readers
cannot interpret the new binding fields. This is synthetic development
work only and does not enable operational migration or teacher deployment.

Run `python -B -m pytest tests/test_dossier_setup.py` on Linux. The three-class
exercise repeats the same 30 student numbers across three rosters, creates
90 separate portfolios, reopens the dashboard and repeats setup without
adding a revision.

## C40 — Add student work by assessment

In the synthetic dashboard, select one or more classes and choose **I. Add
student work by assessment**. Choose an assessment, check the list and
confirm once. If several attempts match one student, choose a labeled
attempt or press Enter to skip that student. An existing response stays
in place, even for a different assessment. Use **M** first if portfolios
are missing.

The lab supplies a trusted list of assessments. Each submission has a
class, school year, student number, attempt label, original file and
expected SHA-256. The teacher never types a path or digest. This workflow
does not discover files or read live producer workspaces. It relies on the
supplier to associate each document with the correct student. Names and
filenames are never matching criteria.

A missing submission, unclear attempt label, conflicting ownership, failed
file check or unavailable permission can leave a student out of the preview.
Select fewer classes if more than 125 additions are ready. The shared
materials picker refuses listed student originals and copies with the same
digest. Keep blank class materials separate from student submissions.

Each original is retained separately. One subsequent revision links all
selected responses and records their common task title. Other assessment
fields remain unknown. The teacher still reviews the portfolios before
sharing. If interrupted, reopen and check what was saved. The same assessment
can reuse completed registrations without duplicating links. An incomplete
storage transaction may require recovery before retrying.

Run `python -B -m pytest tests/test_dossier_responses.py` on Linux.
The multi-class regression uses 30 fictional PDFs, three classes and ten
repeated student numbers. It checks the title and original digest after
reopening and verifies that repeating intake creates no revision.

## C41 — Add another assignment without replacing earlier work

Choose **I. Add student work by assessment**, then choose the next
assignment. The preview shows which submissions will be added and which
students already have work for this assignment. Confirm once for the
selected classes. No teacher-entered identifiers are needed.

- **Already added** means the same work is on file. Another attempt for
  that assignment leaves the earlier attempt in place. An item previously
  removed stays removed.
- **Check matching assignment titles** means a current or original title
  overlaps. Check the assignment list before retrying. Case and repeated
  spaces do not distinguish titles.
- **Review again** means the expanded portfolio needs a new review.
  Earlier originals, scores, review history and exported packets remain
  intact. Review all included items before creating a new packet.

This extends C40 within the synthetic desktop lab. The trusted assessment
list must provide a stable, unique `assessment_id` for later assignments.
Keep that ID unchanged across attempts and title changes. Older lists
without IDs still support initial intake. For older responses without
an ID, Vitrine can check titles but cannot recognize a renamed attempt
by identity. The supplier must distinguish new assignments from retries.

Each new association carries its assignment ID. The evidence key binds
that ID, the original title, student portfolio scope and document digest.
Replay checks the same assignment across the group and rejects collisions
with earlier work. Title edits never reassign an item to another assignment.
The existing limits of 100 included items per portfolio and 125 new
submissions per operation still apply. A later assignment does not
automatically replace supporting materials or copy prior scores.

Run `python -B -m pytest tests/test_dossier_assignments.py tests/test_dossier_responses.py`
on Linux. These exercises cover multiple classes, retries, cancellation,
modified assignment IDs, title edits, removal, preservation of prior
packets and fresh review of both assignments.
