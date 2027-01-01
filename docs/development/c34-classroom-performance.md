# C34 · Preparing portfolios for three classes

## Decision

Keep the shared assignment workflow. A teacher can enter the task, subject
and scale once for three classes, then correct the assignment title once.
Individual review still waits on repeated checks of the entire workspace.
Keep this synthetic workflow out of live classrooms.

## Synthetic Linux measurements

One timed pass per case, in seconds. The 90-student baseline used C33
(`620d220`) with the same synthetic fixture. The 30-student column uses
the revised code. These are observations on a shared executor with other
jobs running. File read counts are more reproducible than elapsed times.
They count successful reads of files named original through DesktopLab's
reader, including repeat checks, **not** all filesystem traffic.

| Operation | C33, 90 | C34, 90 | C34, 30 | Original reads at 90, before → after |
| --- | ---: | ---: | ---: | ---: |
| Dashboard | 9.47 | 7.86 | 1.88 | 180 → 90 |
| Apply assignment, subject and scale | 31.17 | 22.13 | 6.22 | 720 → 450 |
| Correct shared assignment title | 35.74 | 17.21 | 6.61 | 720 → 450 |
| Preview prompt and rubric, cancel | 11.69 | 3.94 | 2.30 | 180 → 90 |
| Reopen from disk | 8.42 | 5.18 | 1.38 | 90 → 90 |

The three-class scripts used seven answers to prepare and five to correct,
including class selection and confirmation. A single class saves one
answer on each. These counts apply to an unreviewed selection with one
response per student. They exclude time to read the preview, inspect
work, choose exceptions or enter the classroom initially.

Each original response is a 1,503-byte fictional PDF. The batch edit fell
from 1,082,160 to 676,350 bytes read through this reader. Larger scans,
native Windows filesystems and real viewing time remain unmeasured.

## What changed

A locked dashboard, preparation or export load now uses the projection
and revision from one verification pass. The initial save validation
applies the proposed event to that private projection. The legacy baseline
validates the pointer digest and passes the same validated records and
history to the canonical history check. No cache survives a refresh.
The final checks around grants, publication and readback remain in place.
A regression changes one byte between dashboard loads without changing
file length and requires refusal on the next load.

## Reproduce

From the development checkout on Linux with test dependencies installed,
run the following commands. Each uses a new temporary workspace. The
columns are step, elapsed seconds, original reads and original bytes.

```sh
python -B -m scripts.measure_dossier_classes 1 30
python -B -m scripts.measure_dossier_classes 3 30 --extended
python -B -m scripts.measure_dossier_classes 3 1 --extended
python -B -m scripts.measure_dossier_classes 3 30 --resume-batch
```

Fixture setup writes synthetic history directly, audits custody and
requires successful replay before measurement. Setup timing is excluded
from teacher actions. The extended run includes dashboard navigation,
one individual decision, export and reuse, and an injected interruption
after a successful registration. A new lab instance reopens the same
files in the same process. The smaller run also resumes all six copies.

## Review and recovery results

| C34 operation in 90-student store | Seconds | Original reads |
| --- | ---: | ---: |
| Review one student, then stop the queue | 73.05 | 1,171 |
| Export that student's packet | 56.64 | 900 |
| Request the same packet again | 35.56 | 630 |
| Start shared materials, interrupt after one registration | 38.18 | 723 |
| Reopen after that interruption | 3.02 | 91 |
| Finish a separate seeded 179-of-180 registration case | 64.72 | 3,235 |
| Repeat completed distribution | 14.69 | 270 |

The last two measurements used a separate fixture with 179 registrations
already on disk and no shared associations. The application registered the
last rubric and committed 180 associations. The test required exactly two
new revisions, verified custody, and confirmed that repeating the operation
added none. It does not time all 180 registrations from scratch. The small
three-student run resumed from one registration through all six documents
in 6.14 seconds.

## Next performance target

Start with the one-student review. The measured count equals thirteen
whole-store passes plus one read of the selected response. Trace guided
queue refreshes, inspection, final authorization and summary separately.
Avoid reconstructing unrelated student views when confirming one student.
Keep independent checks after teacher input, on changed permissions and
before returning original bytes. Require the same corruption, interruption,
revocation and disclosure tests before accepting a faster path. Rerun the
90-student case and compare original reads as well as elapsed time.
