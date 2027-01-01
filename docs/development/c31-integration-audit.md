# C31 · Can a teacher complete an institutional handoff?

**Decision — keep [#119](https://github.com/Paper-Data-Suite/pds-vitrine/issues/119) open.**
C23–C30 support a useful rehearsal with prepared fictional portfolios. A teacher
starting in the installed application cannot yet follow that route through
verified handoff. Keep real student data out of this lab.

Reviewed C30 commit `be6559f679c1e4dcc5d5cb3dc2fa71845b80d47c` against
[ADR 0010](../decisions/0010-teacher-evidence-dossiers.md), the
[ratified record contract](../design/dossier-b1-records.md) and the
[scenario inventory](../design/dossier-b1-examples.json). This is a branch
audit. Shared components elsewhere in Vitrine only count toward the journey
once exercised through the dossier route.

## What happens at the desk

1. **Choose classes.** C23 preserves corrections and withdrawals. C24 binds
   the student and purpose. C28 lists accessible portfolios. The test host
   provides the session, policies, viewer and existing portfolios. Searching
   production Python for `run_dashboard` finds only its definition. Add a
   teacher entry point and a roster-based start for students with no dossier.
2. **Prepare once.** C25's two-class test uses eight answers to apply a
   task, subject and scale, including confirmation. C26 reuses templates
   and C27 distributes common originals. Keep the preview of skipped and
   conflicting students. Never copy a student's score or response with the
   shared assessment. Test identical task names in different terms.
3. **Check exceptions.** C29's APPROVE example takes eight answers including
   three reasons for missing materials. Show common missing items together
   and offer to attach one shared document. Preserve individual inspection
   and decisions. Save the teacher's place after a stop.
4. **Export.** C30's YES script uses five answers before exit for an
   already selected class. It creates a private folder per student with
   linked originals. The cover alone cannot stand in for a complete print
   packet. Show the verified location, pending students and next action
   together. Keep export distinct from transfer and receipt.

These are scripted input counts, not timings. Before acceptance, measure
first preparation, one shared correction and restart across three fictional
classes of 30. Record prompts, repeated typing, elapsed time, original bytes
read and students requiring manual intervention. Compare one class with
three. Shared task entry should remain once per selection.

## Reproduced blockers

Both probes ran separately from the regression suite on Linux using a fresh
temporary directory, test helpers and no changes to tracked application code.

### Reviewed but unable to export

In `tests.test_dossier_export`, use `make_lab` and `prepare`. Wrap `resolve`
to increment only the returned audience's policy_revision by one. Run
`run(lab, "A", "", provider=drift)` then `run(lab, *YES, provider=drift)`.
The list still reports one reviewed student and offers export. Export stops
safely. In `dossier_dashboard.run_dashboard`, the guided queue excludes every
Reviewed row. The teacher has no direct way to refresh this decision.

**C32 first.** Recheck current audience and disclosure terms for authorized
rows against the exact review before counting exportable students. Offer
“Review again” for changed terms, preserving the student's evidence and the
class selection. If access is denied or unavailable, withhold protected
details and export. Keep the independent checks at every export step.
Test mixed classes, unchanged terms, changes during confirmation, denied
access and restart. Require successful fresh review and export without
editing schoolwork. Preserve the previous review and packet.

### Old history depends on today's HTML

On another prepared lab, export with YES and confirm Verified 1. Temporarily
wrap `vitrine.storage.dossier_packet.page` to append one newline to its
normal bytes. Calling `lab.reopen()` raises ValueError (“Invalid or stale
dossier input.”). Restore the function and reopening succeeds. No original
or stored record changed. This simulates a future renderer change.

`receipt` re-renders the plan during replay. Preserve a fixed verifier for
each released format and select it by stored version. Keep independent
checks of source, plan, seal and output bytes. Test opening an old fixture
under a newer default renderer, creating a successor and verifying both.
Reject unknown versions and tampered bytes. Never regenerate an old seal
to make a comparison pass.

## Integration gates in #119 order

| Slice | Evidence and remaining acceptance work |
| --- | --- |
| 1 | #124 closed. Keep the institutional purpose separate from regulated decisions. |
| 2 | C23–24 replay in DesktopLab. Prove canonical Profile binding, normal routing, v1 isolation with an actual older wheel, interrupted activation and no fallback on Windows. |
| 3 | Local custody supports correction and withdrawal. Exercise authorized file selection, changed bytes, denial and restart from the installed menu. |
| 4 | Demonstrate public producer preview and exact association with Core 0.6.9, ScoreForm 0.14.0, Quillan 0.11.1 and Concord 0.3.4 as ADR targets. Recheck releases before qualification. Test ambiguous attempts and group attribution separately. Pending Concord behavior needs its own contract evidence. |
| 5 | Trace scanned handwritten work through identity review and correction beyond Reflection. Preserve the original and page provenance. |
| 6 | Verify per-artifact context, cover fields, feedback and rubric links after bulk edits and reopening. |
| 7 | Resolve stale reviews above. Exercise D46–D49 with the exact canonical review vector. |
| 8 | Connect C25–C29 to the shared teacher workflow under #123. Measure the multi-class exercise above. |
| 9 | Verify every permitted page and manifest entry in digital and print output, including page order, omissions and readable labels. |
| 10 | Integrate the existing Snapshot Edition series. C30 records packet_export after publication with session-only freeze and seal confirmations. Prove durable revision links, old renderer compatibility, recovery and reuse under D34–D37. |
| 11 | Record independently evidenced transfer and receipt with attributable corrections. Export alone leaves both unreported. |
| 12 | Run the installed synthetic journey from an empty class selection through reviewer readback, interruption and correction. Map D01–D57 to evidence and applicable deployment mode. |
| 13 | Require #123, privacy and usability review, native qualification, full CI, documentation, issue reconciliation and independent verification of the published release. |

## Authorization and scale

The D34–D37 export rule requires authorization before material access.
In `dossier_export.run_packets` the initial candidate is rendered from
in-memory state before preview authorization. Separately, DesktopLab._verify
reads each historical original for integrity, and dossier_export._load
invokes verification again. An export refusal proves neither absence of
earlier reads nor unauthorized disclosure. Define the trusted integrity
reader separately from teacher access. Instrument file opens, renderer calls
and policy decisions for denied, unrelated and withdrawn items. Keep exact
verification at publication and reuse. Optimize repeated work only after
measuring it and testing revocation between steps.

The branch combines work across several proposed slices. Treat those
dependencies as prototypes until each gate has independent acceptance
evidence. Only the design freeze is counted complete here. No release
percentage can be inferred from the number of development checkpoints.

## C31 verification receipt

Linux synthetic run at C30, 130 passed in 416.56 seconds across
test_desktop_lab, test_local_custody and test_dossier_{dashboard,export,
preparation,records,registration,review}. Documentation validation passed.
The two exploratory probes above are outside that count. No full suite,
native Windows, installed-wheel or real classroom run was performed here.
