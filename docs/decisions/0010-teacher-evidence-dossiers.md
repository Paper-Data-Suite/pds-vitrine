# 0010 — Teacher Evidence Dossiers

**Proposed for maintainer ratification · #124 · #119 Slice 1 · revision B5.**
This is a design decision for review. No records, permissions, policy, migration or
release are activated. Accepted ADRs 0001–0009 continue to govern. B5 resolves
the alternatives in the [earlier proposal](../design/teacher-evidence-dossier-proposal.md)
and [source draft](../design/teacher-evidence-dossier-source-contract.md).
The proposed [record contract](../design/dossier-b1-records.md) and
[fictional examples](../design/dossier-b1-examples.json) form part of this decision.

## Decision and teacher experience

Use one existing Portfolio with purpose `institutional_evidence`. A dossier
prepares a packet for a specific permitted audience. It conveys no grade,
eligibility, submission, delivery, consent, authenticity certification or
institutional finding. Leave regulated purposes disabled.

1. **Prepare evidence** from Portfolios. Confirm year, class and student using
   the exact Core student ID and active Subject links. Show distinguishing
   context for duplicate names. Resolve conflicts before proceeding. No match
   by filename, display name, list position or group alone.
2. Confirm purpose and locally activated Profile revision. Start with one
   student. A batch may reuse a prompt or rubric only with independent subject
   confirmation, authority, progress and result for each student. A cancelled
   batch preserves completed items and lists what remains to the authorized teacher.
3. Choose **From PDS** or **Add document**. Explain summary versus original,
   attribution and proposed copy before registration. Registration alone
   creates no Selection. Preview, include, remove and order explicitly.
4. **Add context** and **Review gaps**. Show what is known, who supplied it
   and missing information. Offer resolve, acknowledge with reason, or return.
   A gap acknowledgment cannot cure an authorization or integrity failure.
5. **Preview packet** for one audience, showing only permitted items in final
   order, readable descriptions, dates, source labels, page order, permitted
   context and permitted gap statements. Show which originals are included.
   Review exact contents, then confirm freeze, seal and local export separately.
6. **History** distinguishes draft, frozen, building, recovery required,
   sealed, export verified, and independently recorded handoff events.
   Derive these from existing records. No editable parallel status flag.
   Offer verify, authorized re-export, or correct as a successor.

Use #123 headers, navigation and explicitly safe Notes choices. Never intercept
free text, filenames, review confirmations or pauses. On shared return discard
selected context, re-read current state and reopen from Home. Core Notes never
supply dossier text or evidence. No automatic import from Portia. #120 reports
only genuine required owner work, never an advisory gap, person or item detail.

## Profile and preparation

One explicit binding to an immutable, locally activated Profile revision per
working context. Replacement requires deliberate rebinding and a fresh review.
Keep existing improvement/showcase Profiles unchanged. The first local template
uses these ordered sections. Each role occurs in exactly one section.

| Section | Roles in display order | Initial expectation |
|---|---|---|
| Cover | supporting_cover_sheet | Optional |
| Task | assessment_prompt | One prompt or attributable task description |
| Responses | student_response | At least one authorized original response |
| Evaluation | rubric, scoring_context, producer_feedback | Rubric and scoring context checked separately. Feedback optional |
| Notes for reviewer | teacher_context, other_authorized_support | Optional, explicitly entered and approved |

Use `scoring_context` for a producer assessment summary. Preserve the producer's
native artifact kind. Allow multiple items per role with explicit order, never
rank or merge attempts. An explicit teacher-entered context can describe an
absent original but cannot fill its original-response slot. Require at least
one authorized evidence item, valid identity, an exact review and a complete
audience decision before freezing. Profiles can change preparation expectations
by revision. They cannot broaden authority or introduce regulated criteria.

| Observation | Meaning and next action |
|---|---|
| present | The stated slot has qualifying inspected evidence. No validity finding |
| missing | Expected input is absent. Add or explain |
| unknown | A fact cannot be established. Preserve uncertainty |
| unavailable | A known input cannot currently be obtained. Retry or omit |
| unreviewed | Inspection outstanding. Inspect or explicitly omit |
| defective | An inspected item is unsuitable. Replace or omit |
| not_applicable | Authorized reviewer recorded a scoped reason under this Profile |

Every expected slot gets a decision. Only inspected, permitted material enters
the packet. Unresolved advisory slots need a recorded reason before proceeding.
Do not turn withheld material into a visible gap. A permitted generic template
slot may show missing only when that conclusion can be reached from visible
inputs alone. Rebuild the audience view from allowed data, including counts,
numbering, filenames, index, metadata, diagnostics and print bookmarks. Never
hand a reviewer the internal manifest, authority log, raw IDs or source paths.

## Authorization

Use the existing source-read, curation, build and artifact gates for their
respective owners. Require an explicit decision for each additional action.
Bind the decision to an authenticated principal, action, exact scope, resource
revision or registration intent, purpose, audience, policy revision, decision
ID and validity interval. Validate immediately before each effect. Actor
attribution records who acted. It cannot grant access. A local teacher setting
or fictional allow gate cannot become production authority.

| Action | Required decision and limit |
|---|---|
| Register | Collector may read this chosen file for this subject and retain an exact local copy |
| Inspect or select | Teacher may inspect or curate this exact source. Producer grants remain independently required |
| Context or review | Named staff may supply or review these fields. No change to producer values |
| Freeze, build or seal | Recheck all selected revisions, authority and the reviewed audience inventory at each step |
| Preview, print, export or re-export | Require a separate current grant for that representation, recipient scope and every included field and byte |
| Record external fact | Authorized recorder must supply independent evidence for this event and exact verified output |

Teacher-private preparation and one named institutional reviewer scope are
distinct audiences. No implied student, guardian, public or class-wide access.
Refuse missing, uncertain, expired, conflicting or withdrawn authority. If an
approved item becomes unavailable or denied, stop the old plan. Never silently
drop it and present a successful packet. Recompose and reapprove any narrower
packet. Local registration cannot bypass restrictions on producer-managed
artifacts. A discovered or downloaded PDS copy is not an independent source.

## Producer boundary

Use the [Phase A](https://github.com/Paper-Data-Suite/pds-vitrine/commit/db7d567e089aeb309ca66526370fb265e619976b)
public Reader Contract v1 path. Exact wheel qualification targets Core 0.6.9,
ScoreForm 0.14.0, Quillan 0.11.1 and Concord 0.3.4. No new runtime dependency.
These targets come from `scripts/qualify_current_producers.py:RELEASES` and
`scripts/verify_core_wheel.py`. The audit records in
`vitrine/released_producer_contracts.py` still describe Core 0.6.5 and
ScoreForm 0.13.0, Quillan 0.10.6 and Concord 0.3.2 respectively. Reader
services and compatibility diagnostics consume registry data. Preserve those
receipts and distinguish semantic support keys from exact wheel provenance.
Before release verify live routing and diagnostic labels against each target,
adding separate versioned audit records wherever exact versions are required.
The older entries alone cannot certify the target wheels.

- ScoreForm keeps exact attempts separate. Summary is reference-only.
- Quillan original work and feedback have independent artifact decisions.
- Concord preserves the collaborative artifact and exact named relationship.
  Require authority over all visible contributions. Ambiguity blocks individual
  attribution. Never turn a shared product into an individual result.
- [Concord #189](https://github.com/Paper-Data-Suite/pds-concord/issues/189)
  remains inactive. Core vocabulary alone does not admit a publication. Wait
  for #182 occurrence and version identity, #183 service authority, explicit
  non-scored observation revisions, registered producer manifest and separate
  reader, then independently test exact subject, digest, moderation, purpose,
  withdrawal and denial. Extend registration validation as well as discovery.
  No fabricated Score, Grade or automatic adoption of Meridian grants.
  Keep #170's development PDFium build distinct from the same-version release.

## Handoff and future ADR 0009 use

A local export ends at verified local bytes. Record transfer and receipt as
separate attributable external facts. Neither proves the other. Do not send
anything or model an approval. A future Case Component must bind the exact
Portfolio, Subject, binding and Profile revision, series and edition, seal,
manifest and logical inventory digests, plus the selected export ID and
directory digest when an export is relied on. Recheck all links and current
access. A later edition never retargets the Case. ADR 0009 retains all rule,
finding, batch, submission, receipt and outcome authority.

## Upgrade choice

For a single teacher on a local desktop, copy verified Vitrine history to
a new sibling store. Show the source, destination, backup and workspace-wide
effect before confirmation. Old applications can still use the old copy.
Stop using them after cutover. Changes there require explicit reconciliation.
If policy requires revoking legacy access, refuse desktop copying. Privileged
in-place migration is optional for managed sites only.

## Disposition

Recommend ratification of the purpose, record graph, audience separation,
copy-first limits and explicit version transition as one decision. A maintainer
must accept or amend them before Slice 2. Still unresolved for deployment are
the institution's identity/grant provider, approved retention and erasure
schedule, permitted reviewer categories and production media inspection tools.
Until supplied, refuse affected real operations. No automatic retention timer
or production access follows from this design. Windows qualification, #123
completion, full #119 acceptance and release remain separate.
