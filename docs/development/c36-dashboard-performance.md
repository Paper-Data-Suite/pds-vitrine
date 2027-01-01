# C36 · Returning from individual review

Stopping a review now lists pending students from the same fresh view that
shows portfolio readiness. Students the teacher can no longer access or who left the
selected classes are excluded. There is no extra teacher prompt.

## Comparable 90-student measurements

The extended run opens a new dashboard for each review or export.
Measurements are seconds from one scripted run on a shared Linux executor.
Timings vary with load. The fixture uses three fictional classes of 30
and one 1,503-byte PDF response per student. No human reading time is included.

| Action | [C35](c35-individual-performance.md) | C36 | Goal | C36 original reads |
| --- | ---: | ---: | ---: | ---: |
| Standalone dashboard | 5.437 | 1.771 | ≤2 | 90 |
| Review one student and stop | 17.814 | 5.899 | ≤3 | 635 |
| Export one | 13.856 | 5.058 | ≤5 | 633 |
| Request the same export | 13.937 | 3.624 | ≤2 | 363 |

Only the dashboard met its provisional goal in this run. Stopping the
queue now avoids one 90-file pass. Export read counts are unchanged.
The main export saving comes from doing less processing on verified bytes.
The runner also interrupted distribution after one registration and
successfully reopened the store in 3.859 seconds.

## Verification rules

The dashboard keeps a private copy of the most recent verified history
and reconstructed records. Encoded revision data above 8 MiB disables
this shortcut. That limit covers encoded revisions only, not total memory.
The full path remains available on a new dashboard or changed pointer.
A matching pointer alone is insufficient. The reader compares the legacy
baseline, activation, revision membership and exact revision bytes, audits
custody, checks intents and originals, then reads the current pointer
again. Each caller receives independent copies. Permission decisions,
roster resolution and audience checks are performed again.

The C35 rule for unrelated originals during intermediate previews still
applies. Reads after grants and checks before publication use the full
view. Same-pointer tampering, changes during authorization, modified
returned objects, new commits, budget fallback and revoked access on
return have focused tests.

## Reproduction

Run from a Linux development checkout with test dependencies available.

```sh
python -B -m scripts.measure_dossier_classes 3 30 --extended
python -B -m scripts.measure_dossier_classes 3 30 --consecutive
```

## Consecutive actions in one session

The second command times prompts in a single dashboard session after
preparation. The regression suite was running concurrently. Opening the
dashboard and selecting all classes took 2.259 seconds. Entering the
queue took 0.217 seconds. The first and second reviews took 3.433 and
2.844 seconds respectively, measured from one inspection prompt to the
next. Stopping and returning to the list took 0.388 seconds. Exporting
one packet and requesting it again took 3.709 and 1.682 seconds, each
through return to the list. The runner checks both decisions were saved
and both exports returned the same verified location.

These observations measure different boundaries from the extended run.
Do not multiply the fresh-dashboard review time by enrollment. Two
decisions also cannot establish sustained throughput. Next measure a
complete 30-student queue, including growth in history, median and slow
reviews, and repeated exports. Keep native Windows, larger PDFs and
realistic multi-item portfolios separate qualification tasks.
