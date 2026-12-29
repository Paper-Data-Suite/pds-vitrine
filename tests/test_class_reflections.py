import io

from scripts.curation_fixture_support import (
    ACTOR,
    StaticCurationAuthorityGate,
    build_curation_fixture_workspace,
)
from vitrine.class_reflections import preview, run_reflections, select
from vitrine.models import ReflectionPromptIssuance
from vitrine.portfolio_setup_menu import run_create_portfolio_for_student_menu
from vitrine.storage import load_current_records, load_current_state
from vitrine.subject_services import list_roster_students


def test_shared_question(tmp_path, monkeypatch):
    root = build_curation_fixture_workspace(tmp_path).workspace
    school = "2026-2027"
    course = "english10_p2"
    monkeypatch.setattr(
        "vitrine.portfolio_setup_menu.list_linkable_classes",
        lambda _: ((course, school),),
    )
    output = io.StringIO()
    for pick in ("2", "3"):
        answers = iter(
            [
                "1",
                pick,
                "1",
                "1",
                "I teach this student.",
                "C",
                "1",
                "2",
                "Winter",
                "",
                "CREATE PORTFOLIO",
            ]
        )
        assert run_create_portfolio_for_student_menu(
            workspace_root=root,
            input_fn=lambda _: next(answers),
            output=output,
            clear_fn=lambda: None,
            actor=ACTOR,
        ), output.getvalue()[-900:]
    roster = list_roster_students(root, class_id=course, school_year=school)
    rev, ready, skipped = preview(root, course, school, roster)
    assert len(ready) == len(skipped) == 2
    assert not select("1,1", ready) and not select("0", ready)
    assert select("2", ready) == ready[1:]
    question = "Where do you see growth in your writing?"

    def run(values, gate):
        answers = iter(values)
        return run_reflections(
            root,
            course,
            school,
            roster,
            actor=ACTOR,
            gate=gate,
            input_fn=lambda _: next(answers),
            output=output,
            clear_fn=lambda: None,
            previous=question,
        )

    gate = StaticCurationAuthorityGate()
    run(["all", "/reuse", "B"], gate)
    run(["all", "x" * 301, ""], gate)
    from vitrine import class_reflections

    with monkeypatch.context() as scoped:
        calls = iter([roster, ()])
        scoped.setattr(
            class_reflections, "list_roster_students", lambda *a, **k: next(calls)
        )
        run(["all", "/reuse", "ISSUE REFLECTION", ""], gate)
        assert "class or portfolios changed" in output.getvalue()
    assert not preview(root, course, school, (roster[1], roster[1]))[1]
    assert not gate.requests
    run(["1", "/reuse", "ISSUE REFLECTION", ""], StaticCurationAuthorityGate("denied"))
    assert load_current_state(root).state_revision == rev
    run(["all", "/reuse", "ISSUE REFLECTION", "l", ""], gate)
    assert ".pdf" in output.getvalue()
    assert "2 ready to print" in output.getvalue(), output.getvalue()[-800:]
    issued = [
        r for r in load_current_records(root) if isinstance(r, ReflectionPromptIssuance)
    ]
    assert len(issued) == len(gate.requests) == 2
    assert {r.student_reference for r in issued} == {item.student for item in ready}
    assert {r.prompt_snapshot for r in issued} == {question}
    assert len({r.response_page_ids for r in issued}) == 2
    assert not preview(root, course, school, roster)[1]


def test_interrupted_packet_stops_before_next_student(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from vitrine import class_reflections, paper_reflection_menu
    from vitrine.models import ClassQualifiedStudentRef

    rows = tuple(SimpleNamespace(student_id=str(n)) for n in range(3))
    targets = tuple(
        class_reflections.Target(
            ClassQualifiedStudentRef(
                class_id="english10_p2", school_year="2026-2027", student_id=str(n)
            ),
            f"Student {n}",
            f"portfolio{n}",
            "Winter",
            "binding",
            "link",
            "req",
            "Growth",
            "Think",
        )
        for n in range(3)
    )
    issued = []

    def show(*args):
        return 1 + len(issued), targets, ()

    def issue(root, **kwargs):
        issued.append(kwargs["portfolio_id"])
        if len(issued) == 2:
            raise OSError("interrupted")
        return SimpleNamespace(state_revision=2, pdf_path=tmp_path / "one.pdf")

    monkeypatch.setattr(class_reflections, "preview", show)
    monkeypatch.setattr(
        paper_reflection_menu, "_paper_packet_api", lambda: (issue, None)
    )
    answers = iter(["all", "Explain your progress.", "issue reflection", ""])
    output = io.StringIO()
    run_reflections(
        tmp_path,
        "english10_p2",
        "2026-2027",
        rows,
        actor=ACTOR,
        gate=StaticCurationAuthorityGate(),
        input_fn=lambda _: next(answers),
        output=output,
        clear_fn=lambda: None,
        previous="",
    )
    assert issued == ["portfolio0", "portfolio1"]
    assert "1 ready to print · 2 still to check" in output.getvalue()
    assert "one.pdf" not in output.getvalue()
