"""C37 Linux-only synthetic queue. No external workspace or input paths."""

import argparse
import json
from dataclasses import replace
from io import StringIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from scripts.measure_dossier_classes import fixture
from tests.test_dossier_dashboard import session
from tests.test_dossier_preparation import menu
from tests.test_dossier_review import resolve
from tests.test_local_custody import PDF
from vitrine.dossier_dashboard import run_dashboard
from vitrine.dossier_review import ReviewTools

DECISION = ["i", "p", "Prompt pending", "Rubric pending", "Scoring pending", "yes"]
EXPORT = ["E", "ALL", "y", "y", "y"]


def response(n):
    head, marker, tail = PDF.rpartition(b"%%EOF")
    assert marker
    return head + f"% synthetic-{n:03d}\n".encode() + marker + tail


def snapshot(lab):
    base = lab.root / "vitrine-v2-packets"
    return {
        p.relative_to(base).as_posix(): (
            p.read_bytes(),
            p.stat().st_ino,
            p.stat().st_mtime_ns,
        )
        for p in base.glob("*/*")
    }


def report(label, value):
    print(label, json.dumps(value), flush=True)


def exercise(lab, size, shared=False):
    setup = ["H", *DECISION[2:5]] if shared else ["G"]
    decision = ["i", "p", "yes"] if shared else DECISION
    answers = iter(["1", "A", *setup, *decision * size, *EXPORT, *EXPORT, ""])
    output = StringIO()
    boundaries = []
    prompts = []
    seen = []
    snapshots = []
    overhead = 0.0

    def view(_, media, data):
        assert media == "application/pdf" and data == response(len(seen) + 1)
        seen.append(data)
        return True

    def read(prompt):
        nonlocal overhead
        prompts.append(prompt)
        if prompt.startswith(("Choose a list,", "I. Inspect")):
            now = perf_counter() - overhead
            if boundaries:
                report("step", [len(boundaries), round(now - boundaries[-1], 3)])
            boundaries.append(now)
            if len(boundaries) in (size + 3, size + 4):
                check_start = perf_counter()
                snapshots.append(snapshot(lab))
                overhead += perf_counter() - check_start
        return next(answers)

    start = perf_counter()
    run_dashboard(
        session(lab), read=read, output=output, review=ReviewTools(resolve, view)
    )
    assert next(answers, None) is None and len(seen) == size
    assert len(boundaries) == size + 4 and len(prompts) == 3 + len(setup) + size * len(
        decision
    ) + 2 * len(EXPORT)
    assert output.getvalue().count("Prepared. Nothing shared.") == size
    paths = [
        line for line in output.getvalue().splitlines() if line.startswith("Verified ")
    ]
    assert len(paths) == 2 * size and paths[:size] == paths[size:]
    assert snapshots[0] == snapshots[1] and len(snapshots[0]) == size * 3
    for n, line in enumerate(paths[:size], 1):
        folder = Path(line.rsplit(" · ", 1)[1])
        assert f"Student{n - 1:05d}" in line and (
            folder / "item-001.pdf"
        ).read_bytes() == response(n)
    reviews = [
        b - a
        for a, b in zip(boundaries[1 : size + 1], boundaries[2 : size + 2], strict=True)
    ]
    report(
        "seconds",
        dict(
            open=boundaries[0] - start,
            select=boundaries[1] - boundaries[0],
            reviews=reviews,
            median=median(reviews),
            slowest=max(reviews),
            total=sum(reviews),
            thirds=[
                median(reviews[i : i + size // 3]) for i in range(0, size, size // 3)
            ],
            export=boundaries[-2] - boundaries[-3],
            repeat=boundaries[-1] - boundaries[-2],
            inputs=len(prompts),
        ),
    )
    return snapshots[0]


class Interrupted(Exception):
    pass


def recover(lab, size):
    before = lab.reopen()[0]
    inspected = []

    def inspect(_, media, data):
        assert media == "application/pdf"
        inspected.append(data)
        return True

    tools = ReviewTools(resolve, inspect)
    pending = iter(["2", "N", "G", *DECISION, *DECISION[:-1]])

    def stop(prompt):
        answer = next(pending, None)
        if answer is None:
            assert prompt.startswith("Confirm inspection")
            raise Interrupted
        return answer

    try:
        run_dashboard(session(lab), read=stop, output=StringIO(), review=tools)
    except Interrupted:
        pass
    else:
        raise AssertionError("Did not reach interruption")
    restarted = replace(lab, backup=lab.backup.copy())
    assert restarted.reopen()[0] == before + 1
    answers = iter(["2", "N", "G", *DECISION, "", ""])
    output = StringIO()
    run_dashboard(
        session(restarted), read=lambda _: next(answers), output=output, review=tools
    )
    assert f"Review 1 of {size - 1}" in output.getvalue()
    assert "Student01001" in output.getvalue()
    assert inspected == [response(size + 1), response(size + 2), response(size + 2)]
    assert restarted.reopen()[0] == before + 2
    restarted.audit()


def run(size=30, *, shared=False):
    if not __debug__ or size not in (3, 30):
        raise ValueError("Run with assertions enabled and a supported synthetic size.")
    with TemporaryDirectory() as tmp:
        lab = fixture(Path(tmp), 3, size, response=response)
        result = menu(lab, "ALL", "ALL", "A", "Essay", "Writing", "1–4", "y")
        assert f"Saved {3 * size}." in result, result[-400:]
        before = lab.reopen()[0]
        report("ready", size)
        files = exercise(lab, size, shared)
        assert lab.reopen()[0] == before + 2 * size
        recover(lab, size)
        assert snapshot(lab) == files
        report("pass", size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shared", action="store_true")
    run(shared=parser.parse_args().shared)
