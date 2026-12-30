"""Two isolated classes, each with creation, shared guidance and a revision."""

from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from tests.benchmark_teacher_workspace import seed
from tests.test_teacher_session import LOGIN, permit
from vitrine.curation_state import project_curation_state
from vitrine.menu import run_menu
from vitrine.models import CurationAnnotation, Portfolio
from vitrine.storage import load_current_records_with_state
from vitrine.teacher_session import TeacherSession


def exercise(root: Path, size: int) -> None:
    before, original = load_current_records_with_state(root)
    stream = StringIO()
    script = ["1", "1", "1", "Winter"]
    for course in ("1", "2"):
        if course == "2":
            script.extend(["c", "2", "1"])
        script.extend(
            [
                "all",
                "CREATE PORTFOLIOS",
                "2",
                "1",
                "Explain." if course == "1" else "/reuse",
                "all",
                "ADD GUIDANCE",
            ]
        )
    for course in ("2", "1"):
        if course == "1":
            script.extend(["c", "1"])
        script.extend(
            [
                "3",
                "1",
                "Explain.",
                "Reflect.",
                "all",
                "UPDATE GUIDANCE",
            ]
        )
    script.append("q")
    it = iter(script)
    start = last = perf_counter()

    def read(prompt):
        nonlocal last
        value = next(it, None)
        assert value is not None, stream.getvalue()[-500:]
        now = perf_counter()
        print(round(now - last, 3), prompt[:20], value, flush=True)
        last = now
        return value

    session = TeacherSession(root, lambda: LOGIN, permit, clock=lambda: 100)
    status = run_menu(
        teacher_session=session,
        input_fn=read,
        clear_fn=lambda: None,
        output=stream,
        interactive=False,
    )
    elapsed = perf_counter() - start
    assert (
        status == 0 and not list(it) and stream.getvalue().count(f"{size} saved") == 6
    ), stream.getvalue()[-800:]
    after, records = load_current_records_with_state(root)
    assert after.state_revision - before.state_revision == 6
    assert all(item in records for item in original)
    portfolios = [r for r in records if isinstance(r, Portfolio)]
    assert (
        len(portfolios) == len({p.portfolio_subject_id for p in portfolios}) == 2 * size
    )
    notes = [r for r in records if isinstance(r, CurationAnnotation)]
    assert len(notes) == 4 * size
    state = project_curation_state(records)
    for p in portfolios:
        first, second = sorted(
            (n for n in notes if n.portfolio_id == p.portfolio_id),
            key=lambda n: n.annotation_revision,
        )
        assert first.content == "Explain." and second.content == "Reflect."
        assert state.annotation_heads(first.annotation_id) == (second,)
    print(
        "PASS",
        len(script),
        "prompts",
        len(portfolios),
        "portfolios",
        len(notes),
        "notes",
        round(elapsed, 3),
        "seconds",
    )


if __name__ == "__main__":
    with TemporaryDirectory() as base:
        exercise(seed(Path(base), 30), 30)
