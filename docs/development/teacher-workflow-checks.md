# Teacher workflow checks for portfolio changes

Apply these checks to creation, editing, updates, review and recovery.

- Start with the next classroom action. Show the class, student and title where needed to avoid mistakes. Keep internal record names, digests, paths, stack traces and version mechanics in optional diagnostics.
- Ask once for choices that can safely be reused. Preserve the selected class and return to the work list after an action. Make changing classes and clearing shared settings explicit.
- Reuse only deliberately shared material. Never carry one student's identity, evidence, private feedback or authorization to another. Check live scope and authority before every effect.
- Prefer reviewing changes over re-entering unchanged information. Before a group update, show exactly who is affected, what will change and which individual edits will be preserved. Keep a separate result for each student.
- Explain a problem with what happened, what was saved and the safest next action. If saving is uncertain, offer verification before retry. A teacher should never have to reason about storage revisions or remove files.
- Keep completed work on cancellation. Rebuild progress from verified records when offering cross-session resume. Label session-only progress explicitly.

## Test before release

Use two fictional classes with repeated names and IDs. Count repeated choices
and prompts across students, check time to open an existing portfolio, and
compare effort with single-student setup. Include cancellation, a roster
change, a blocked student and a restart. Verify that re-entering a class does
not duplicate saved work or expose another student's information. Record
any steps that still require technical knowledge. Measure elapsed time on
the target devices before claiming time savings.

## C11 integration audit, December 30, 2026

The reviewed baseline is f83ede8df654eda7c86440096369dff714456c37. This audit separates the ordinary portfolio menu from the experimental dossier store.

| Area | Finding | Remaining work |
| --- | --- | --- |
| C1–C5 | Registration, local custody, sibling migration and receipt recovery are exercised in synthetic storage tests. The desktop transition is Linux lab code. | Qualify Windows durability and handle conflicts, old-reader isolation and recovery before routing the application to the new store. |
| C6 | Home → Portfolios → Work by class discovers real Core class metadata in a fictional workspace. Repeated names and IDs are scoped to class and year. | Initial identity decisions remain individual. |
| C7–C8 | The class menu uses the supplied curation provider for paper and guidance. A shared title and setup can be reused. Reopening a class skips existing portfolios. | The default launch has no production curation provider. |
| C9 | Opening one matched portfolio carries teacher attribution and shows class, year and student. Cancelling a class switch keeps the current list. | Check readability and response time with full rosters on Windows. |
| C10 | Class builds, individual menu builds and direct command execution reject the known unresolved build provider before execution. Each configured build still uses its own authority check. | A configured provider may refuse later. Keep partial-save recovery available. |

### Interaction measurement

Run `python -B -m pytest -q tests/test_class_workflow.py` in the Vitrine development environment. The test uses Core 0.6.9 class metadata and roster discovery without substituting a class list. Two classes have two prelinked students each. One name and ID occur in both classes. Both routes use one activated setup, the same title and one teacher identifier. The count includes Home entry, class selection, teacher input, confirmations, pauses and exit. Each submitted line counts once.

| Creation route | Inputs | Save confirmations | Distinct portfolios |
| --- | ---: | ---: | ---: |
| Individual with shared setup | 25 | 4 | 4 |
| Class batch | 21 | 2 | 4 |

After shared setup and teacher identification, each additional class takes two inputs to switch and four for the batch, including the return pause. Individual creation takes two to switch and three per eligible student. This describes the tested menu paths only. It excludes identity resolution, exception review, elapsed time and physical printing.

### Authorization and release boundary

The default CLI and Home use `default_workflow_dependencies()`. The Core classroom and Notes integrations do not authenticate a principal for Vitrine. A provider being configured only makes the action available. It never grants approval. Keep source reads, artifact previews, curation, builds and registration separate. Preserve each provider's live decision and never substitute a typed identifier, role, synthetic gate or confirmation phrase.

Before operational use, connect a trusted authenticated provider and test denial, expiry, scope changes and interrupted effects against the exact resource. Keep the ADR 0010 registration and handoff decisions separate from the existing portfolio permissions. The current classroom tests do not qualify a v2 dossier workflow, institutional disclosure, producer compatibility or native deployment. Issues #119 and #123 remain release gates.

See the [C12 authorization ownership audit](authorization-ownership.md) for action-specific checks and deployment prerequisites.
