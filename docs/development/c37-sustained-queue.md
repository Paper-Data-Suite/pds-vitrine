# C37 · One complete class in a three-class workspace

The synthetic teacher finished all 30 individual reviews, exported 30
separate packets and requested the same set again. The typical review
met the three-second goal. The slowest two exceeded it. Repeated entry
of the same explanations and the first class export remain expensive.

## Time and teacher actions

One Linux run on the C36 application at `e0c5696ed4ed41764ccbffe0d10273ba091d7ee7`.
Run `python -B -m scripts.measure_dossier_queue` with the development
dependencies. The script creates and removes its own temporary workspace.

| Stage | Seconds | Scripted answers |
| --- | ---: | ---: |
| Open and select one class | 1.995 | 1 |
| Select all students and start guided review | 0.225 | 2 |
| Inspect and prepare 30 portfolios | 81.315 | 180 |
| Export all 30 | 80.401 | 5 |
| Repeat export | 16.915 | 5 |
| Exit | — | 1 |

The dashboard through first export took 163.94 seconds. Including repeat
export took 180.85 seconds. Fixture creation, the earlier seven-answer
shared assessment setup, separate recovery exercise, file comparisons
between exports and human reading or typing time are excluded.

Each student had one distinct fictional PDF response and no prompt,
rubric or scoring sheet. Each review used six answers to inspect, select
Prepare, explain three gaps and confirm. Those 90 free-text entries reflect
this missing-material scenario. They are avoidable when the materials
are available. A scripted viewer compared each student's bytes to the
expected response. It did not measure visual inspection or PDF rendering.

## Does the queue slow down?

The median was 2.712 seconds, the maximum 3.517 at student 13, and
28 of 30 decisions took at most three seconds. Medians for successive
groups of ten rose from 2.570 to 2.690 to 2.906 seconds, about 13%
from first to last. A single pass cannot isolate the effect of history
growth from ordinary execution-time variation. Each interval starts at
Inspect and ends at the next Inspect prompt or the final return to the list.

| Position within ten | Students 1–10 | Students 11–20 | Students 21–30 |
| --- | ---: | ---: | ---: |
| 1 | 2.220 | 2.558 | 2.999 |
| 2 | 2.628 | 2.306 | 2.455 |
| 3 | 2.104 | 3.517 | 2.898 |
| 4 | 2.079 | 2.674 | 2.815 |
| 5 | 2.231 | 2.663 | 2.958 |
| 6 | 2.778 | 2.476 | 2.923 |
| 7 | 2.661 | 2.927 | 3.142 |
| 8 | 2.908 | 2.969 | 2.680 |
| 9 | 2.513 | 2.705 | 2.719 |
| 10 | 2.922 | 2.972 | 2.915 |

## Integrity and recovery

- Each verified location matched its expected student label and unique
  PDF bytes. Both passes returned the same 30 results. All 90 files
  retained their bytes, inode numbers and modification times.
- The revision count increased by 60 across the review and both exports.
  The second request reused the existing packets.
- In a second class the runner interrupted the second decision immediately
  before confirmation. A new lab instance found one committed decision.
  Needs attention started with the interrupted student among 29 pending.
  Reinspection and confirmation added exactly one revision. The custody
  audit passed and the first class's files remained unchanged.
- This tests an interrupted input callback and disk reopen in one process.
  It does not simulate power failure or qualify Windows or multi-item scans.

## Next decision

Prioritize reducing teacher input. Offer to attach common missing materials
once for the selection. For genuinely unavailable materials, let the teacher
draft a shared explanation for each matching gap and show it for individual
acceptance or editing. Never silently reuse a decision, bypass inspection,
or copy scores across students. Measure the revised input count on this
same fixture. Keep separate packet verification and time the first class
export independently from individual review.
