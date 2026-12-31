"""Prepare teacher-only print packets from existing student presentations."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TextIO
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from vitrine.class_batch import ReviewChanged
from vitrine.class_edits import Edit
from vitrine.class_reflections import select
from vitrine.menu_interactions import confirm_exact_phrase
from vitrine.menu_types import ClearFunction, InputFunction
from vitrine.models import (
    AudienceContext,
    ClassQualifiedStudentRef,
    PortfolioPresentationArtifact,
    VitrineRecord,
)
from vitrine.portfolio_completion import PortfolioCompletionProjection
from vitrine.portfolio_presentation_verification import (
    _is_plain,
    _read_file,
    verify_portfolio_presentation,
)
from vitrine.storage.paths import safe_vitrine_descendant, vitrine_root


@dataclass(frozen=True, kw_only=True)
class PacketEdit(Edit):
    destination: Path
    series: str
    edition: int
    presentation: str
    audience_context: str


@dataclass(frozen=True)
class PacketItem:
    ref: ClassQualifiedStudentRef
    name: str
    edit: PacketEdit
    pdf: str

    def checked_pdf(self, root: Path) -> bytes:
        safe_vitrine_descendant(root, self.pdf)
        base = vitrine_root(root)
        if not _is_plain(base):
            raise ReviewChanged
        data = _read_file(base, self.pdf)
        if sha256(data).hexdigest() != self.edit.content_sha256:
            raise ReviewChanged
        return data

    def verify(self, root: Path) -> None:
        result = verify_portfolio_presentation(
            root, presentation_artifact_id=self.edit.presentation
        )
        if (
            result.snapshot_series_id,
            result.edition_number,
            result.printable_pdf_sha256,
        ) != (self.edit.series, self.edit.edition, self.edit.content_sha256):
            raise ReviewChanged


def packet_item(
    folder: Path | None,
    ref: ClassQualifiedStudentRef,
    name: str,
    detail: Edit,
    status: PortfolioCompletionProjection,
    records: tuple[VitrineRecord, ...],
) -> PacketItem | None:
    editions = [
        e
        for e in status.exact_current_editions
        if e.presentation_class == "student_portfolio"
    ]
    if folder is None or len(editions) != 1:
        return None
    edition = editions[0]
    audiences = [
        a
        for a in records
        if isinstance(a, AudienceContext)
        and a.audience_context_id == edition.audience_context_id
        and a.audience_class == "student"
        and a.presentation_class == "student_portfolio"
        and a.portfolio_id == detail.portfolio
        and a.portfolio_subject_id == detail.subject
        and a.profile_binding_id == detail.binding
    ]
    if len(audiences) != 1:
        return None
    matches = [
        p
        for p in records
        if isinstance(p, PortfolioPresentationArtifact)
        and p.snapshot_edition.snapshot_series_id == edition.snapshot_series_id
        and p.snapshot_edition.edition_number == edition.edition_number
        and p.audience_context_id == edition.audience_context_id
        and p.presentation_class == "student_portfolio"
        and p.portfolio_id == detail.portfolio
        and p.profile_binding_id == detail.binding
        and p.portfolio_subject_id == detail.subject
    ]
    if len(matches) != 1:
        return None
    artifact = matches[0]
    edit = PacketEdit(
        "prepare_packet",
        detail.student,
        detail.subject,
        detail.portfolio,
        detail.binding,
        "student_printable_pdf",
        None,
        None,
        None,
        artifact.printable_pdf_digest.value,
        destination=folder,
        series=edition.snapshot_series_id,
        edition=edition.edition_number,
        presentation=artifact.presentation_artifact_id,
        audience_context=artifact.audience_context_id,
    )
    return PacketItem(ref, name, edit, artifact.printable_pdf_relative_path)


def _folder(root: Path, folder: Path) -> None:
    if (
        not folder.is_absolute()
        or folder.resolve(strict=True) != folder
        or not folder.is_dir()
        or folder.is_relative_to(root)
        or root.is_relative_to(folder)
        or any(not _is_plain(p) for p in (folder, *folder.parents))
    ):
        raise ReviewChanged
    if os.name == "posix" and (
        folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077
    ):
        raise ReviewChanged


def prepare_packets(
    root: Path,
    items: tuple[PacketItem, ...],
    refresh: Callable[[], None],
    authorize: Callable[[tuple[PacketItem, ...]], None],
    read: InputFunction,
    output: TextIO,
    clear_fn: ClearFunction,
) -> None:
    def say(line: str) -> None:
        print(line, file=output)

    if not items:
        say("No verified copies ready. Choose 7 to build or update editions.")
        return
    folder = items[0].edit.destination
    try:
        _folder(root, folder)
    except (OSError, ValueError, RuntimeError):
        say("Check the private print folder. No packet prepared.")
        return
    for i, item in enumerate(items, 1):
        say(
            f"{i}. {item.ref.class_id} · {item.ref.school_year} · {item.name} · edition {item.edit.edition}"
        )
    chosen = select(
        read("ALL verified copies, numbers (1,3), or Enter to cancel: "), items
    )
    if not chosen:
        say("No packet prepared.")
        return
    # Keep roster order even when the teacher enters numbers out of order.
    picked = set(chosen)
    ordered = tuple(i for i in items if i in picked)
    courses = list(dict.fromkeys((i.ref.class_id, i.ref.school_year) for i in ordered))
    files = {}
    for n, key in enumerate(courses, 1):
        rows = [i for i in ordered if (i.ref.class_id, i.ref.school_year) == key]
        for j, item in enumerate(rows, 1):
            files[f"Class-{n:02}/Copy-{j:03}.pdf"] = item
    details = False

    def toggle(value: str) -> bool:
        nonlocal details
        if value.strip().lower() != "d":
            return False
        details = not details
        return True

    def review() -> None:
        refresh()
        for n, (c, y) in enumerate(courses, 1):
            rows = [
                (p, i)
                for p, i in files.items()
                if (i.ref.class_id, i.ref.school_year) == (c, y)
            ]
            say(f"Class-{n:02} · {c} · {y} · {len(rows)} ready")
            if details:
                for path, item in rows:
                    say(
                        f"{Path(path).name} · {item.name} · edition {item.edit.edition}"
                    )
        say("D. Hide names" if details else "D. Check copy order")
        say(f"Private folder · {folder}")
        say("Teacher only. Keep this ZIP private. Nothing will be printed or sent.")

    if not confirm_exact_phrase(
        expected_phrase="PREPARE PACKETS",
        input_fn=read,
        output=output,
        clear_fn=clear_fn,
        render_review=review,
        handle_review_action=toggle,
    ):
        return
    authorize(ordered)
    destination = folder / f"Teacher-print-{uuid4().hex[:10]}.zip"
    try:
        _folder(root, folder)
        stream = NamedTemporaryFile(dir=folder, suffix=".partial", delete=False)
        temporary = Path(stream.name)
        try:
            with stream, ZipFile(stream, "w") as archive:
                for path, item in files.items():
                    item.verify(root)
                    archive.writestr(path, item.checked_pdf(root))
            with ZipFile(temporary) as archive:
                if archive.namelist() != list(files) or any(
                    sha256(archive.read(p)).hexdigest() != i.edit.content_sha256
                    for p, i in files.items()
                ):
                    raise ReviewChanged
            authorize(ordered)
            _folder(root, folder)
            if not _is_plain(temporary):
                raise ReviewChanged
            os.link(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
    except (BadZipFile, OSError, ValueError, RuntimeError):
        say(
            "Packet preparation stopped. Check the private folder before retrying. Nothing was sent."
        )
        return
    say(f"{len(files)} copies verified · {destination.name} · Nothing printed or sent.")
