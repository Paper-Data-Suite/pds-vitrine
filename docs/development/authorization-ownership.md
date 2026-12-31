# C12 · Who authorizes Vitrine actions?

December 30, 2026 · Engineering audit against 46cd5ced8d6ef52aead1938cdb293ec808c3a1a3 and changes in this increment. This applies [ADR 0008](../decisions/0008-privacy-redaction-and-audience-controls.md) and [ADR 0010](../decisions/0010-teacher-evidence-dossiers.md). It does not activate a deployment or change the frozen dossier format.

## Decision

Vitrine owns enforcement for portfolio effects. A trusted deployment must authenticate the teacher and supply current school policy decisions. Producers retain control of their evidence. Core supplies roster, publication, withdrawal and integrity facts. A correct class link, verified file, local OS account, typed teacher ID or successful launch cannot grant classroom access. There is no need for a new Core authorization registry to implement the Vitrine provider boundary.

A teacher should sign in through the trusted launch environment once, select classes, review changes and act. Recheck rights in the background for each student and effect. Never carry a decision from one student or class into another. If only one action is unavailable, keep independently permitted actions available. A teacher should see what was saved and where to resume. Keep provider diagnostics out of the class list.

## Responsibility map

| Effect | Enforcement point and decision owner | Gap before operational use |
| --- | --- | --- |
| List classes, open students, create portfolios | Core supplies exact roster facts. Vitrine resolves links and validates setup plans. | The current setup and class list are local workflows. Check metadata visibility before names, counts or existence are exposed and check creation rights separately before committing. |
| Read a publication | Vitrine calls the deployment source-read gate in producer_reader_services before reading the manifest. Core verifies canonical identity and bytes. | Resolve the requesting principal from a trusted session. Current source-read input alone cannot establish principal, policy freshness or recipient. |
| Inspect evidence | Vitrine checks the preview request. The producer or approved adapter enforces the requested representation independently. | Bind the exact artifact and purpose. Preview access does not permit retaining a copy. |
| Select, annotate, issue or record reflections | Vitrine asks the curation provider for a decision on each mutation. | Check the actual action, student, class link, target and observed revision. A teacher recording text does not become its student author. |
| Register local evidence | Vitrine storage calls the custody provider during preparation, publication and commit. | The synthetic adapter and Linux transition are test infrastructure. Bind the registration intent and revalidate the exact local source. Refuse producer-managed copies masquerading as local material. |
| Freeze, assemble and seal | Vitrine owns composition and build checks. Producers retain byte access. | Existing build approval covers one attempt. Dossier policy still needs independent current checks at freeze, byte acquisition, seal and each output effect. |
| Open, print, export, re-export or hand off | Vitrine must check school policy for the exact output, fields, representation and audience. The recipient system owns delivery evidence. | Local presentation creation and file verification do not record consent, disclosure or delivery. A reviewer grant cannot authorize a student or a class. |

## Runtime changes and limits

The transient curation request includes the observed workspace state revision on every service call. The existing reflect operation now carries a required reflection scope. Policy implementations must inspect that scope, refuse unknown actions and verify any supplied IDs against the same trusted workspace. Older gates that only inspect the operation are insufficient for deployment.

| Action | Extra context beyond prompt ID and version |
| --- | --- |
| create_direct | Author and targets already on the parent request |
| revise_direct | Prior reflection ID and revision |
| record_typed | Exact subject link |
| revise_typed | Exact subject link and prior reflection ID and revision |
| issue_paper | Exact subject link and page count |
| confirm_authorship | Exact subject link, issuance and ordered returned evidence IDs |
| finalize_paper | Same evidence context plus the authorship confirmation ID |

No response text or prompt body is added to the request. The scope identifies the action and references. It does not authenticate the caller, bind proposed text bytes, establish consent or prove a decision is current. Existing record schemas remain unchanged. A provider outage stops the affected curation or materialization operation. An earlier saved result can remain in place. Inspect durable state before retrying.

Snapshot execution now compares the internal approval request with the original request, including actor, subject, portfolio, profile binding, series, request, plan and attempt. This comparison checks identity within one invocation. It cannot establish continued validity after expiry, revocation or a policy change.

## Producer coordination

The target versions in [the qualification script](../../scripts/qualify_current_producers.py) match the checked repository tag metadata. Historical reader audit records are separate from wheel qualification.

- [Core 0.6.9](https://github.com/Paper-Data-Suite/pds-core/tree/v0.6.9) owns canonical publications and compatibility. [Core #257](https://github.com/Paper-Data-Suite/pds-core/issues/257) does not enable a producer's missing evidence-only reader.
- [ScoreForm 0.14.0](https://github.com/Paper-Data-Suite/pds-scoreform/tree/v0.14.0) owns attempts. Keep summaries reference-only and never choose a best attempt implicitly.
- [Quillan 0.11.1](https://github.com/Paper-Data-Suite/pds-quillan/tree/v0.11.1) owns original work and feedback. Require separate artifact decisions.
- [Concord 0.3.4](https://github.com/Paper-Data-Suite/pds-concord/tree/v0.3.4) retains group attribution. Require coverage for all visible contributors. The current artifact request carries score and score-evidence link IDs. Wait for [Concord #189](https://github.com/Paper-Data-Suite/pds-concord/issues/189) and its distinct reader before accepting evidence-only items. Preserve the identity, evidence version and academic judgment distinctions in Concord #181–183. Never synthesize a score to fit the older request.

## Next integration checks

1. Supply a trusted principal and policy adapter at the existing workflow dependency boundary. Keep the default unresolved. Bind the authenticated principal, workspace, class and year, exact subject and resource revisions, purpose, audience and action to a time-limited decision with a policy revision and decision ID. Check revocation and scope immediately before each effect.
2. Start with visibility and creation. Prove that losing class access removes names, counts and shortcuts, including after returning from Notes or class management. A typed identifier cannot recover access. Test repeated IDs in different classes, changed rosters, expiry, unavailable policy and scope changes between preview and commit.
3. Test independent producer refusal, changed input bytes, partial saves and replay. Refuse a changed plan without silently dropping evidence. Preserve prior completed work. Require separate output decisions before institutional handoff.
4. Qualify the installed providers on Windows with fictional data before any operational rollout. Keep [#119](https://github.com/Paper-Data-Suite/pds-vitrine/issues/119) and [#123](https://github.com/Paper-Data-Suite/pds-vitrine/issues/123) open through their release gates.

## C13 · One teacher session across classes

A trusted launcher can now supply [TeacherSession](../../vitrine/teacher_session.py) with a local session lookup and a school policy decision function. A teacher chooses a setup once, reviews a numbered list for each class and confirms creation once per class. Successful saves survive interruption. Reopen the class with a fresh session and the same setup to see who still needs a portfolio. Existing portfolios are skipped.

The launcher must authenticate the teacher independently and provide a unique session ID, stable principal, current policy revision and expiry. A locally provisioned policy can operate offline only while its freshness, clock and revocation requirements remain satisfied. Return no login when uncertain. Windows login alone, typed names and classroom files supply no permissions. A changed session or policy requires a new session object.

- Allow class labels separately for each workspace, class and year.
- Allow the whole listed roster and its portfolio setup status before showing names or redrawing review. Deny the class view if any row is outside scope. Internal roster lookup and the provider run inside the trusted boundary.
- Decide each creation against the fresh plan, student, profile audiences and state revision. Return a unique decision ID and a bounded validity interval in UTC epoch seconds. Never log the full request, which can include student details.
- Use one sequential workflow per session. Decision checks precede service calls. They do not guarantee atomic revocation during a write or remove text already displayed.

This is an opt-in integration path tested with fictional providers. No Windows identity provider, policy provisioning, production menu routing or protection for other entry points is supplied here. Keep legacy entry points out of a managed launch until enforcement extends to them. Guidance, evidence and distribution require separate decisions.

## C14 · Shared guidance and evidence selection

The opt-in launcher can call TeacherSession.edit_class with the chosen course, year, setup profile and one of three actions. The teacher chooses a section, selects numbered students or ALL from the eligible list and reviews one confirmation per class.

- `add_guidance` adds general instructions. Use `/reuse` to review the last successfully saved text for this profile and section during the same session, including in another class. Keep personal feedback out of shared instructions.
- `edit_guidance` replaces the exact text entered only on a single matching current plain-text note by this teacher. A revision preserves history. The match uses author, section, binding and content. It cannot distinguish an individual note with identical attributes and text from a shared note. Review the student list before confirming.
- `select_evidence` offers one ready candidate for the section. Multiple candidates, conditional work and active selections are skipped. The curation service checks source currency. Selection grants no placement, copying or distribution rights.

The class review decision covers roster and setup metadata. A separate preview decision covers each proposed row before display and review. Each service mutation requires a fresh decision for that action, student, subject, portfolio, binding, section and state revision. Requests carry the candidate ID or the proposed guidance digest and, for replacement, the prior annotation ID and revision. Permission failures stop the save loop. Reopening the same action skips changes already saved. The session keeps reusable text in memory only. Discard the session on logout.

The same deployment limits as C13 apply. The provider must explicitly support the new review, preview and mutation actions. Existing menus are unchanged.

## C15 · Class portfolios from Home

A trusted launcher supplies the authenticated TeacherSession to run_menu as teacher_session. This opens class portfolios directly. The session's workspace stays fixed. Back, Main Menu and permission failures never enter the older menus. A launcher must refuse failed authentication before calling run_menu. Omitting the session still starts the existing local interface.

1. Choose a class and setup. On the first preparation, enter a general title that works across classes.
2. Prepare missing portfolios, add instructions, or replace matching text. Review the names before confirming. Use /reuse for previously saved instructions in the same section.
3. Select single matches together. For multiple matches, choose one numbered item per student. Leave out students who need more time. Nothing is sent.
4. Press C to switch classes. The same setup and title carry over when the setup remains available. S changes the setup or title for future preparation. M returns to the class list and Q quits.

The provider must allow list_setup for each visible profile in the selected class and year. Setup visibility does not grant any write. Multiple matches require distinct labels, ready items, no active selection among them and permission to preview every choice. ALL and two choices for one student are refused. Conditional items, indistinguishable titles and unresolved student links still require individual attention outside this flow. No operating system sign-in, evidence import, placement or release is added.

## C16 · Classroom performance and prompt counts

After reviewing or saving, press 1–5 to go straight to the next action, C for classes, Q to quit or Enter to see the menu. The shortcut still checks the class and setup and asks for confirmation before any save. If the class becomes unavailable, the shortcut is discarded.

The [development benchmark](../../tests/benchmark_teacher_workspace.py) creates two fictional 30-student classes with overlapping student identifiers. It seeds identities in one revision and installs a profile before timing. Each class gets a full review, cancellation, then a separate preparation and confirmed save. Run from the checkout with the development interpreter.

| Command | Work measured |
| --- | --- |
| `python -m tests.benchmark_teacher_workspace` | Review 60, save one per class, use the menu |
| `python -m tests.benchmark_teacher_workspace --shortcuts` | Same actions using direct keys |
| `python -m tests.benchmark_teacher_workspace --shortcuts --full-save` | Review and save both complete classes |

The single-profile setup lookup used 16 validated record loads at 7ef846d and now uses two. The first reads the choices with their revision. The second verifies the revision after the policy checks. No validated data is cached across teacher inputs. Missing records or a missing store marker under an existing current pointer fail closed. The measured prompt counts are 22 through the menu and 18 with shortcuts, including cancellation, confirmation and quit.

Timing excludes identity seeding and final independent readback. Scripted input omits teacher thinking time. The benchmark reports each interval, total elapsed time and process CPU time. Compare timings on an idle machine with the same interpreter and filesystem. The default two saves provide no throughput guarantee for 60 independent commits or a workspace with a long history.

## C17 · Save a reviewed class together

In the authenticated workspace, preparing missing portfolios, adding instructions and replacing matching instructions now save the selected students together. Each confirmation covers one action in one class. A teacher can choose a subset. A failed permission check leaves that entire selection unsaved. Earlier classes and previously confirmed actions stay in place. Reopen the class and select the remaining work. Evidence selection continues to use its own source checks and independent saves. Direct service callers retain the earlier per-student mode unless they explicitly select the class transaction.

Preparation uses one reviewed snapshot and permits only existing, unambiguous student links. The writer checks the revision and digest, validates the proposed records with the existing graph and workflow checks and obtains fresh decisions under the write lock before writing any student record. The provider must support separate student decisions against one observed revision. The roster, current session and overlapping decision validity intervals must still match at the final check. Policy callbacks must be read-only and must not wait for user input. This does not synchronize an external revocation or roster change with disk writes already underway.

The existing current-state pointer publishes the class together. A failed write can leave unpublished files. Keep the workspace intact and use storage recovery before retrying when publication fails. If publication succeeded but readback failed, reopen and inspect the saved class first. No automatic deletion or rollback is attempted.

Run `python -m tests.benchmark_class_batch` from a development checkout for two fictional 30-student classes. The script reviews creation and instructions for both classes, reuses the shared wording, then replaces it in each class. It checks six revisions, 60 distinct portfolios, 120 guidance records, current revision heads and preservation of the original records. Timings exclude fixture setup, teacher thinking time and independent final readback.

## C18 · Prepare several classes from Home

Choose several class numbers such as `1,3` or enter `ALL` for the classes shown. A single class keeps the individual workspace. The group offers only setups available to every selected class.

- **Prepare missing portfolios** applies one title and optionally one section's instructions to newly created portfolios. Existing portfolios are skipped, including their instructions.
- **Add instructions** adds shared wording to matching existing portfolios. **Update matching instructions** replaces one exact current note by the same teacher. Distinct individual wording stays untouched. An individual note identical in author, section and wording cannot be distinguished from shared wording.
- Check the counts and exceptions by class. Press D to inspect selected names or hide them again. Enter cancels. SAVE CLASSES confirms one action for the whole group. Return to the single-class view for individual edits.

Each action publishes one revision across the selected classes. The provider must support preview and addition of instructions for a proposed portfolio, with the setup plan and proposed identifiers in the same request. Access is checked for each class, year, student and effect. The final guard rechecks the reviewed state, rosters and decision windows. A declined permission stops the whole action, including any creation paired with instructions. A later action cannot roll back a previous confirmation. The interruption and recovery limits in C17 still apply.

Run `python -m tests.benchmark_multi_class` with the development interpreter. The synthetic two-class test uses 13 inputs including quit and two confirmations. It verifies 60 portfolios, 120 annotation records, the latest instructions and preservation of original records. Compare with `python -m tests.benchmark_class_batch` for the six-confirmation individual-class workflow. Neither includes login, human reading time or physical devices.

## C19 · Select work and check progress across classes

From Home choose the classes and a shared setup once. Use **Select evidence across classes** to choose a section and see the work already found for it. Enter `ALL` to take only single matches, or enter item numbers such as `1,3` to choose specific pieces. When several items fit a student, choose one by number. The confirmation shows counts by class. Press D to check the names and work, Enter to cancel, or type SELECT EVIDENCE to save together.

Choose **Check readiness and next steps** for a read-only summary grouped by class and task. For example, **Place selected work** means the teacher still needs to choose where the work appears. Selection does not place work, create an edition or share anything. Use the individual portfolio for exceptions, additional items and placement.

The trusted session provider must allow class and setup access plus `review_select_evidence` or `review_readiness` for the exact class, year, roster and setup. Each portfolio detail requires `portfolio_readiness` or a complete set of `preview_select_evidence` decisions. A denied preview hides the student's choices. Multiple links, unclear setup, conditional or stale sources, indistinguishable titles and existing selections are excluded from automatic selection. Matching uses the full classroom reference even when student identifiers repeat.

Each chosen item requires `select_evidence` for its student, portfolio, binding, section and candidate. The same direct selection rules apply as for individual work. The writer rechecks scope, chosen permissions, publication status, rosters, state and decision windows before one revision. Core publications and rosters remain external to the Vitrine transaction. The C17 interruption limits still apply.

Run `python -m pytest tests/test_group_evidence.py` with the development interpreter. The synthetic tests exercise a two-class publication fixture and a separate 60-student readiness check. They do not qualify live producer installations or operational access providers.

## C20 · Add selected work to a portfolio section

Choose **6. Add selected work to a portfolio section** in the same group, then choose the section you used when selecting work. For example, work selected for Baseline stays out of Later Work even if it fits both. Only active, unplaced work accepted for that one section is offered. Use the individual portfolio for other destinations, conditional work or existing placements.

Enter **ALL** for students with one clear match. Use item numbers to choose among alternatives, at most one per student in each save. Check the class counts or press D to inspect names and pieces. Enter cancels. **PLACE WORK** appends each piece after the teacher's existing arrangement. Choose **5** to check what still needs attention. Placement changes the working portfolio only. It does not build an edition, approve, distribute or publish.

The trusted session provider must grant `review_place_evidence` for each class and setup. Each `preview_place_evidence` and `place_evidence` request identifies the exact student, subject, portfolio, binding, section, candidate, active selection and prior arrangement pointer revision (absent for the first placement). The group follows individual placement rules and checks source currency. A denied preview hides the student's options. Failed final checks stop the whole proposed change. One successful save records placements, activation events, arrangements and pointers together in one revision. C17 interruption limits and C19 external source limits apply.

Synthetic coverage in `tests/test_group_evidence.py` exercises repeated student identifiers across classes, mixed choices, section intent, subset selection, retry, cancellation, roster changes, publication withdrawal and permission changes. The three-piece ordering regression in `tests/test_curation_workflows.py` exercises the shared individual and group placement implementation.

## C21 · Build or update student editions across classes

Choose the classes and shared setup, then **7. Build or update student editions**. Check the tasks listed by class. Only ready students receive numbers. Use **U** to update previously built portfolios with changed work, **ALL** for both new and changed portfolios, or numbers such as **1,3**. Check the new and update counts. Press **D** to review students and contents, Enter to cancel, or type **BUILD EDITIONS** once.

Vitrine saves local digital and printable student copies separately for each student. Earlier editions remain available. Nothing is sent, distributed or designated current. If a build stops, use **5** to check progress. Finish a missing student copy from its saved edition. Reopen **7** to see remaining eligible students. Already complete portfolios are skipped.

The trusted launcher supplies workflow dependencies to the menu. The default unresolved snapshot gate disables building. In addition to C19 readiness permissions, the session provider must support `review_editions` for every class, `preview_edition` before planning and for the resulting plan, and `build_edition` for each chosen plan. The edit identifies the exact student, subject, portfolio and binding. Its section field identifies the student audience rule and its content digest binds the plan fingerprint when available. Neither teacher permission nor snapshot authority substitutes for the other.

The single-class preparation rules exclude ambiguous student audiences, missing freezes, warnings, excluded content and unresolved obligations. Group confirmation checks the reviewed state, rosters and permissions before starting. Each build prepares again against the expected revision, compares the reviewed plan using the single-class rules and requests fresh permission for the actual plan. A verified save advances the expected revision. The individual execution path can leave durable intermediate records on failure. Earlier successes are preserved and the remaining queue stops.

Run `python -m pytest tests/test_group_editions.py` for synthetic multi-class coverage with overlapping student identifiers, interrupted builds and retry, update filtering, permission checks and roster drift.

## C22 · Prepare class print packets

Choose **8. Prepare class print packets** after building student editions. Review the exceptions by class. Choose **ALL** or individual numbers. Press **D** to see which copy belongs to each student. Enter cancels. **PREPARE PACKETS** saves a teacher-only ZIP in the configured private folder. The confirmation maps each numbered folder to its class and school year. PDFs stay separate and follow roster order, even when numbers are entered out of order. No student names or identifiers are added to filenames.

**Keep the entire ZIP private.** The PDFs contain student information. This is an unencrypted local working copy. It does not send files, start a print job, grant permission to distribute, record delivery or change an edition. Follow the school's retention policy for the ZIP and any extracted copies.

The trusted launcher supplies an existing private `packet_directory` to `TeacherSession`. It must be outside the workspace, dedicated to the authorized teacher, free of links and redirects, and on a filesystem supporting hard links. The launcher is responsible for local storage, Windows ACLs and excluding shared or synchronized locations. POSIX checks also require owner-only access. No arbitrary folder prompt or automatic download fallback is provided.

In addition to readiness access, authorize `review_packets` per class, `preview_packet` per student and `prepare_packet` for each chosen copy. The teacher-only request binds the exact class, year, student, setup, portfolio, binding, presentation, student audience context, series, edition, PDF digest and destination. Only one matching student presentation of the exact current working composition qualifies. Changed portfolios, ambiguous editions, incomplete presentations and failed PDF checks stay out of the ready list.

The review checks PDF bytes. After confirmation Vitrine verifies each selected presentation against its snapshot and export, checks the PDF again, then reads back the ZIP and checks every entry. A final access, roster and revision check precedes publication without overwrite. The staging file is removed on normal exit and handled failures. After a crash check the private folder for incomplete .partial files before retrying. Packet preparation does not provide managed institutional handoff or its history.

Run `python -m pytest tests/test_group_editions.py -k packet` with synthetic data for the packet checks.
