# C35 · Individual review and export

A teacher still chooses classes once, inspects the student's work and
confirms the audience. No new prompts or settings are required. While the
teacher is working on one portfolio, the guided flow now rebuilds just that
student's dashboard row. A return to the list refreshes the full selection.

## Three fictional classes of 30

Run `python -B -m scripts.measure_dossier_classes 3 30 --extended` from
the Linux test environment. These are single observations from a shared
executor with concurrent work. Compare [C34](c34-classroom-performance.md)
at commit `11a7fd08bf75161f2ad875a47391778ebc8e45f4`. Times include scripted
navigation, with no human reading time. Counts cover successful original
reads through DesktopLab, excluding other file access such as output checks.

| Operation | C34 seconds | C35 seconds | Original reads C34 → C35 | C35 original bytes |
| --- | ---: | ---: | ---: | ---: |
| Review one and stop the queue | 73.05 | 17.81 | 1,171 → 725 | 1,089,675 |
| Export one | 56.64 | 13.86 | 900 → 633 | 951,399 |
| Request the same export again | 35.56 | 13.94 | 630 → 363 | 545,589 |

The runner starts a new dashboard for each measurement, so the repeat export
also starts cold. Read counts provide stronger evidence of reduced work than
the timing ratios. The same run measured 5.44 seconds for the standalone
dashboard, 21.48 for preparation, 19.59 for correction, 5.23 for document
preview, 7.51 for restart, 31.47 to interrupt distribution after one copy,
and 4.98 to reopen. The latter operations retained C34 read counts. Some
took longer. This change targets guided review and export only.

## What may be reused

- Each dashboard invocation gets a private lab session. On first use it
  validates the legacy state graph and canonical history. Subsequent baseline
  checks still read and compare the legacy inventory byte for byte, verify
  the directory set and reconstruct the transition intent. The parser output
  is copied into each new projection. The session never stores grants.
- Replay indexes current registration pairs. Inspection still checks the
  actual head and permission before opening a student's original. The index
  replaces a separate history reconstruction to locate the pair.
- For intermediate guided row reads and export preview, freeze and seal,
  selected originals are hashed. An unrelated original previously verified
  in the session must still match its expected digest reference and file
  identity, size, change time and modification time. Changed stamps stop the
  operation. Missing entries require a full read. This shortcut relies on
  the private, quiescent Linux lab and does not establish byte equality.
- Full dashboard views, original viewing, commit, publication and export
  readback retain full content verification. Authorization and current
  audience checks remain independent. No session data is persisted.

Tests cover isolated row reads, revoked dashboard access, restored modification
timestamps, legacy file and directory changes and full checks despite simulated
matching metadata. The benchmark uses tiny fictional PDFs. It provides no
native Windows or production storage qualification.

## Remaining delay

Even after the change a review reads the equivalent of eight complete
sets of originals plus five files. The next investigation should time the
initial dashboard, inspection, commit and return to the list separately.
Start with adjacent full-list reads when stopping a queue. Show a single
fresh pending summary on return without losing the selected classes or
revealing a student whose access was revoked. Keep the full validation
points around writes and disclosure.
