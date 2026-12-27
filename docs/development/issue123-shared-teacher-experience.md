# Issue #123 — Core Shared Teacher Experience v1

**Release boundary:** mandatory part of Vitrine v0.5.0 (#119). Not a maintenance publication. Development candidate descended from #120's accepted source-test tree. No existing installation/workspace is modified for qualification.

## Ownership and capabilities

Core's [teacher-experience v1 contract](https://github.com/Paper-Data-Suite/pds-core/blob/v0.6.9/docs/teacher_experience_contract_v1.md) is independent of Core module-operations readiness/attention. `vitrine/teacher_handoff.py` uses the public capability declaration, renderer, command parser, typed shared menu request/result and public controllers. Core remains the only classroom/roster/Standards writer; Vitrine's Portfolio Subject linking and all curation, evidence, Snapshot and Dossier policy remain Vitrine-owned.

- Pre-contract Core 0.6.6 retains local workspace-only settings and legacy plain headers. Exact published Core 0.6.7 and 0.6.8 expose the header and Notes capabilities; keep classroom writes held because version-only or capability-only admission does not address Core #263. Reviewed released Core 0.6.9 enables the callable classroom menu when both required capabilities exist. Future write releases need an explicit reviewed allowlist extension, not a version comparison.
- Explicit **Notes & Tasks** and `:notes` at Home use independent Notes tokens; absent or broken capabilities are explained without disabling the rest of Vitrine. Captured output, unsupported console, NO_COLOR use Core's plain header behavior. Invalid dynamic context is dropped rather than printed into a Core header; local display labels are not authorities and are not sent to the shared controller.
- 179 existing explicit screen-clear boundaries across 14 menu modules now call the shared screen helper; Home uses the same public renderer. Task/context labels use bounded descriptions without raw identifiers. Prior body content and legacy heading behavior are preserved. Confirmations retain exact phrase rendering and actions. Future Dossier screens must use these same explicit entry helpers; no automatic stdout/key interception.
- The declared interactive Home session owns command availability and return. No global input/stdout interception, no direct CLI command alias. `:notes` is enabled only at the following reviewed read-only/navigation choices (not during a draft, data entry, search, file name, confirmation, pause or technical-details acknowledgment). Footer explains that a shared visit returns to Home rather than preserving a stale selected subject/Portfolio.

| Choice site | Context passed to Core |
|---|---|
| Home 7 / :notes | effective workspace only |
| Portfolios, current Portfolio, Portfolio Overview | effective workspace verified against the selected root |
| Portfolio Subjects and Portfolio Profiles | same |
| Candidate Inbox list/detail and Candidate Review categories | same |
| Workspace/Portfolio Attention | same |
| Completed Editions list/detail | same |
| Paper Reflection root and Working Composition root | same |

Never send Vitrine actor, student, Portfolio or evidence identity to Notes. Notes are not Portfolio or Dossier evidence. Data-entry tokens, including literal `:notes`, remain data. Shared Classroom deliberately omits the root hint so Core can revalidate the actual effective administrative selection.

## Return handling

Match the typed result and opaque return token, restrict change scopes to the owner facility, and distinguish navigation from durability. Always reread effective Core workspace and active school year after a visit, including NO_CHANGE; compare a nested menu's expected workspace before dispatch. A stale selection before opening Notes returns Home without dispatch. Every nested shared visit abandons all local selected Portfolio/Subject/Profile and workflow/actor state; it must be selected and read again. Home shows bounded durable status after the redraw. M/Q/cancellation retain ownership conventions. Uncertain or partial return never falls through to an alternate writer, and nested workflow state is not retained even if Core says NO_CHANGE.

## Qualification

Run existing module-owned tests with marked isolated synthetic runtime/profile, never real classrooms. Tests in `tests/test_issue123_teacher_experience.py` exercise actual installed public Core controllers (scripted menus, no substituted writer or receipt), two fictitious roots, actual roster addition/cancellation, environment/saved-workspace/active-year drift before commit, Notes explicit/Home/nested saves with literal colon text and no inadvertent scope, a changed root before a nested Notes dispatch, capability gating, plain redirected/NO_COLOR header, literal confirmation and literal Portfolio title entry. A source-level boundary audit guards the existing screen-helper coverage. Prior source tests asserting that the old body begins the screen now accept the exact Core header prefix as well, while continuing to assert confirmation contents, clear boundaries and durable mutations.

Reuse `scripts/qualify_issue120_lab.py` to assemble one authenticated offline package at the eventual release freeze: include new `scripts/issue123_teacher_journey.py` in fixture_support. The existing guarded installed probe now executes the #120 Portfolio attention cases and distinct #123 shared-menu journey group. The runner must retain wheel byte readback and no production access. Native Windows x64/ARM64, accessibility/visual console review, actual released producer Lab reuse (#122), new Dossier journey (#119), independent acceptance, exact PR/release qualification and Suite admission remain separate. Do not publish an intermediate artifact or claim classroom deployment from Cloud tests.
