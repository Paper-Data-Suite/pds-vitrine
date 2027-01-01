"""Linux synthetic benchmark. No input workspace or production data accepted."""

import argparse
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from tests.subject_helpers import StudentRecord, _write_class, ensure_workspace_root
from tests.test_dossier_dashboard import session
from tests.test_dossier_preparation import menu, shared
from tests.test_dossier_records import (
    CTX,
    PDF,
    Change,
    ClassQualifiedStudentRef,
    Draft,
    Portfolio,
    PortfolioSubject,
    PortfolioSubjectClassLink,
    commit_record_batch,
    encode,
    project,
    scope,
)
from tests.test_local_custody import BOUND
from vitrine.dossier_dashboard import _dashboard
from vitrine.storage import desktop_lab as dl


def fixture(parent, classes, size=30, *, pending=False, response=None):
    (parent / "workspace").mkdir(mode=0o700)
    root = ensure_workspace_root(parent / "workspace", create=True)
    (root / ".synthetic-vitrine").write_bytes(b"fictional-only")
    (parent / "fictional-inputs").mkdir()
    records = []
    scopes = []
    for c in range(classes):
        course = f"english{c}"
        students = []
        for n in range(size):
            k = f"{c:02}{n:03}"
            students.append(
                StudentRecord(
                    class_id=course,
                    student_id=k,
                    last_name="Fiction",
                    first_name=f"Student{k}",
                    period=str(c),
                    extra_fields={"preferred_name": ""},
                )
            )
            s = dict(
                scope,
                portfolio_id="p" + k,
                portfolio_subject_id="s" + k,
                profile_binding_id="b" + k,
            )
            scopes.append(s)
            ref = ClassQualifiedStudentRef(
                class_id=course, school_year="2026-2027", student_id=k
            )
            records.extend(
                [
                    PortfolioSubject(
                        portfolio_subject_id="s" + k,
                        created_by=CTX.actor,
                        created_at=CTX.recorded_at,
                    ),
                    PortfolioSubjectClassLink(
                        portfolio_subject_id="s" + k,
                        subject_link_id="link" + k,
                        student_reference=ref,
                        confirmed_by=CTX.actor,
                        confirmed_at=CTX.recorded_at,
                        confirmation_basis="teacher_confirmed",
                        authority_reference="roster",
                    ),
                    Portfolio(
                        portfolio_id="p" + k,
                        portfolio_subject_id="s" + k,
                        created_by=CTX.actor,
                        created_at=CTX.recorded_at,
                    ),
                ]
            )
        _write_class(
            root, class_id=course, school_year="2026-2027", students=tuple(students)
        )
    commit_record_batch(root, tuple(records), expected_state_revision=None)
    lab = dl.DesktopLab(root, "f" * 32, dl._inventory(root / "vitrine"), lambda _: True)
    lab.upgrade()
    rev, h = lab.reopen()
    projection = project(tuple(records), ())

    # Construct an existing synthetic history directly, then require full replay.
    def add(event, payload=PDF):
        nonlocal rev, h
        if isinstance(event, Change):
            body = event.successor(rev, h)
        else:
            ctx, i = event
            body = lab._successor(ctx, i)
            for name, data in [
                ("original", payload),
                ("intent", i.encode()),
                ("receipt", dl.receipt_bytes(i, rev + 1, dl._hash(body))),
            ]:
                path = root / i.paths(desktop=True)[name]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        projection.apply(event)
        rev += 1
        h = dl._hash(body)
        (lab.target / f"state/revisions/{rev}.json").write_bytes(body)

    for n, s in enumerate(scopes, 1):
        d = Draft(projection, s, CTX.actor, CTX.recorded_at, "authorization", 1)
        add(d.activate())
        ctx = replace(
            CTX,
            **{
                k: s[k]
                for k in ("portfolio_id", "portfolio_subject_id", "profile_binding_id")
            },
        )
        payload = PDF if response is None else response(n)
        i = ctx.bind(
            replace(
                BOUND,
                expected_state_revision=rev,
                expected_state_sha256=h,
                transaction_id=f"{n:032x}",
                request_id=f"op{n}",
                evidence_id=f"ev{n}",
                byte_length=len(payload),
                sha256=dl._hash(payload),
            )
        )
        add((ctx, i), payload)
        add(d.include(f"a{n}", i.evidence_id, 1, "student_response"))
    if pending:
        from vitrine.dossier_intake import ROLES, digest

        # Model interruption immediately before the final registration.
        inputs = shared(lab)
        for s in scopes:
            for role, path in zip(ROLES, inputs.files, strict=True):
                if s == scopes[-1] and role == "rubric":
                    continue
                payload = path.read_bytes()
                sha = dl._hash(payload)
                key = "common_" + digest([lab.transaction, s, role, sha])[:32]
                ctx = replace(
                    CTX,
                    portfolio_id=s["portfolio_id"],
                    portfolio_subject_id=s["portfolio_subject_id"],
                    profile_binding_id=s["profile_binding_id"],
                    actor=replace(CTX.actor, actor_id="secondteacher"),
                    origin_kind="supplied_document",
                )
                intent = ctx.bind(
                    replace(
                        BOUND,
                        expected_state_revision=rev,
                        expected_state_sha256=h,
                        transaction_id=key[-32:],
                        request_id=key,
                        evidence_id=key,
                        byte_length=len(payload),
                        sha256=sha,
                    )
                )
                add((ctx, intent), payload)
    (lab.target / "state/current.json").write_bytes(
        encode(dict(schema_version="2", state_revision=rev, state_sha256=h))
    )
    lab.audit()
    assert lab.reopen() == (rev, h)
    return lab


def measure(label, action):
    start = perf_counter()
    read = dl._read
    counts = [0, 0]

    def count(path, limit):
        result = read(path, limit)
        if path.name == "original":
            counts[0] += 1
            counts[1] += len(result[0])
        return result

    with patch.object(dl, "_read", count):
        result = action()
    print(label, round(perf_counter() - start, 3), *counts, flush=True)
    return result


def run(classes, size, extended=False):
    with TemporaryDirectory() as tmp:
        lab = measure("fixture", lambda: fixture(Path(tmp), classes, size))
        total = classes * size

        def dashboard():
            _, rows = _dashboard(session(lab))
            assert len(rows) == total

        measure("dashboard", dashboard)
        prefix = ["ALL"] if classes > 1 else []

        def edit(label, answers, expected):
            result = measure(
                label, lambda: menu(lab, *prefix, "ALL", *answers, intake=inputs)
            )
            if expected not in result:
                raise AssertionError(result[-500:])

        inputs = shared(lab)
        edit("prepare", ["A", "Essay", "Writing", "1–4", "y"], f"Saved {total}.")
        edit("correct", ["1", "Final essay", "y"], f"Saved {total}.")
        edit("preview", ["D", "1", "2", ""], f"New documents {total * 2}")
        measure("restart", lambda: replace(lab, backup=lab.backup.copy()).reopen())

        if extended:
            from tests.test_dossier_export import YES
            from tests.test_dossier_export import run as export
            from tests.test_dossier_review import screen
            from vitrine.dossier_intake import Copy

            result, seen = measure(
                "review_one",
                lambda: screen(
                    lab,
                    *prefix,
                    "A",
                    "G",
                    "i",
                    "p",
                    "Prompt pending",
                    "Rubric pending",
                    "Scoring pending",
                    "yes",
                    "",
                    "",
                ),
            )
            assert "Prepared. Nothing shared." in result and len(seen) == 1, result[
                -500:
            ]
            for step in ("export_one", "reuse_one"):
                result = measure(step, lambda: export(lab, *prefix, *YES))
                assert "Verified 1 of 1" in result, result[-500:]
            original = Copy.register

            def interrupt(job, *args):
                original(job, *args)
                raise OSError("synthetic interruption after one copy")

            answers = (*prefix, "2", "ALL", "D", "1", "2", "y")
            with patch.object(Copy, "register", interrupt):
                result = measure(
                    "interrupt", lambda: menu(lab, *answers, intake=inputs)
                )
                assert "Save status uncertain" in result, result[-500:]
            lab = replace(lab, backup=lab.backup.copy())
            measure("recovery", lab.reopen)
            if size == 1:
                result = measure("resume", lambda: menu(lab, *answers, intake=inputs))
                assert f"Added {total * 2} documents" in result, result[-500:]
                lab.audit()


def resume_batch(classes, size):
    with TemporaryDirectory() as tmp:
        lab = measure(
            "pending_fixture", lambda: fixture(Path(tmp), classes, size, pending=True)
        )
        inputs = shared(lab)
        prefix = ["ALL"] if classes > 1 else []

        def distribute():
            return menu(lab, *prefix, "ALL", "D", "1", "2", "y", intake=inputs)

        before = lab.reopen()
        result = measure("finish_batch", distribute)
        assert f"Added {classes * size * 2} documents" in result, result[-500:]
        assert lab.reopen()[0] == before[0] + 2
        lab.audit()
        result = measure("retry_batch", distribute)
        assert f"Already complete {classes * size}" in result, result[-500:]
        assert lab.reopen()[0] == before[0] + 2


def consecutive():
    """Time two decisions and two exports without restarting the dashboard."""
    from io import StringIO

    from tests.test_dossier_review import resolve
    from vitrine.dossier_dashboard import run_dashboard
    from vitrine.dossier_review import ReviewTools

    with TemporaryDirectory() as tmp:
        lab = fixture(Path(tmp), 3, 30)
        assert "Saved 90." in menu(
            lab, "ALL", "ALL", "A", "Essay", "Writing", "1–4", "y"
        )
        decision = [
            "i",
            "p",
            "Prompt pending",
            "Rubric pending",
            "Scoring pending",
            "yes",
        ]
        export = ["E", "1", "y", "y", "y"]
        answers = iter(
            ["ALL", "A", "G", *decision, *decision, "", *export, *export, ""]
        )
        output = StringIO()
        started = perf_counter()
        steps = iter(["open", "select", "first", "second", "return", "export", "reuse"])
        times = {}

        def read(prompt):
            nonlocal started
            if prompt.startswith(("Choose a list,", "I. Inspect")):
                now = perf_counter()
                times[next(steps)] = round(now - started, 3)
                started = now
            return next(answers)

        run_dashboard(
            session(lab),
            read=read,
            output=output,
            review=ReviewTools(
                resolve,
                lambda _, media, data: media == "application/pdf" and data == PDF,
            ),
        )
        assert next(answers, None) is None and next(steps, None) is None
        result = output.getvalue()
        assert result.count("Prepared. Nothing shared.") == 2
        paths = [
            line for line in result.splitlines() if line.startswith("Verified 1 of 1")
        ]
        assert len(paths) == 2 and paths[0] == paths[1]
        print(times)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("classes", type=int, choices=(1, 3))
    parser.add_argument("size", type=int, choices=(1, 30))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--extended", action="store_true")
    mode.add_argument("--resume-batch", action="store_true")
    mode.add_argument("--consecutive", action="store_true")
    args = parser.parse_args()
    if args.consecutive:
        if (args.classes, args.size) != (3, 30):
            parser.error("--consecutive requires 3 30")
        consecutive()
    elif args.resume_batch:
        resume_batch(args.classes, args.size)
    else:
        run(args.classes, args.size, args.extended)
