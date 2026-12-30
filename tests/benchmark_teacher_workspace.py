"""Run with python -m tests.benchmark_teacher_workspace. Synthetic data only."""

from argparse import ArgumentParser
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time
from unittest.mock import patch

from tests.subject_helpers import (
    StudentRecord,
    _write_class,
    ensure_workspace_root,
    teacher_context,
)
from tests.test_portfolio_setup_menu import _install_profile
from tests.test_teacher_session import LOGIN, permit
from vitrine import subject_services as subjects
from vitrine.menu import run_menu
from vitrine.models import ClassQualifiedStudentRef
from vitrine.portfolio_services import list_portfolios
from vitrine.storage import commit_record_batch
from vitrine.teacher_session import TeacherSession


def seed(base: Path, size: int) -> Path:
    root = ensure_workspace_root(base / "workspace", create=True)
    year = "2026-2027"
    records = []

    # Collect the normal identity records and seed a single revision before timing.
    def collect(root, batch, **kwargs):
        records.extend(batch)

    with patch.object(subjects, "_commit_records", collect):
        for period in ("1", "2"):
            course = "fictional_p" + period
            rows = tuple(
                StudentRecord(
                    class_id=course,
                    student_id=f"s{i:03}",
                    last_name=f"Example{i}",
                    first_name="Learner",
                    period=period,
                    extra_fields={"preferred_name": ""},
                )
                for i in range(size)
            )
            _write_class(root, class_id=course, school_year=year, students=rows)
            for row in rows:
                subjects.create_portfolio_subject(
                    root,
                    ClassQualifiedStudentRef(
                        class_id=course, school_year=year, student_id=row.student_id
                    ),
                    context=teacher_context(),
                    expected_state_revision=None,
                )
    commit_record_batch(root, records, expected_state_revision=None)
    _install_profile(root)
    return root


def measure(root: Path, size: int, save: str = "1", shortcuts: bool = False) -> None:
    stream = StringIO()
    sequence = ["1", "1", "1", "Winter"]
    pause = [] if shortcuts else [""]
    for course in ("1", "2"):
        if course == "2":
            sequence.extend(["c", course, "1"])
        # Review and cancel the full class before a separate confirmed save.
        sequence.extend(["all", "", *pause, "1", save, "CREATE PORTFOLIOS", *pause])
    sequence.append("q")
    answers = iter(sequence)
    cpu_start = process_time()
    start = last = perf_counter()
    count = 0

    def read(prompt):
        nonlocal count, last
        value = next(answers)
        now = perf_counter()
        print(count + 1, round(now - last, 3), prompt[:22], repr(value), flush=True)
        last = now
        count += 1
        if prompt == "Confirmation: " and not value:
            assert (
                f"{size} students"
                in stream.getvalue().split("Type CREATE PORTFOLIOS")[-2]
            )
        return value

    session = TeacherSession(root, lambda: LOGIN, permit, clock=lambda: 100)
    status = run_menu(
        teacher_session=session,
        input_fn=read,
        output=stream,
        interactive=False,
        clear_fn=lambda: None,
    )
    elapsed = perf_counter() - start
    cpu_elapsed = process_time() - cpu_start
    assert status == 0 and not list(answers), stream.getvalue()[-400:]
    expected = size if save == "all" else 1
    assert len(list_portfolios(root)) == expected * 2
    print(
        "SECONDS",
        round(elapsed, 3),
        "CPU_SECONDS",
        round(cpu_elapsed, 3),
        "PROMPTS",
        count,
        "SAVED",
        expected * 2,
    )


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--full-save", action="store_true")
    parser.add_argument("--shortcuts", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as base:
        measure(
            seed(Path(base), 30), 30, "all" if args.full_save else "1", args.shortcuts
        )
