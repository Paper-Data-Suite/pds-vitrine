"""Private POSIX custody adapter for isolated synthetic stores only.

Requires a trusted private parent, exclusive writer and independent gates.
No Windows fallback or application entry point.
"""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .dossier import RegistrationIntent
from .local_evidence import EvidenceContext


@contextmanager
def _parent(path: Path, create: bool = False) -> Iterator[int]:
    if os.name != "posix" or path.anchor != "/" or ".." in path.parts:
        raise ValueError("Absolute local POSIX paths required.")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    fd = os.open("/", flags)
    try:
        for name in path.parent.parts[1:]:
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                else:
                    os.fsync(fd)
            child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _identity(s: os.stat_result) -> tuple[int, ...]:
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
        raise ValueError("Expected single-link regular file.")
    return (s.st_dev, s.st_ino, s.st_size, s.st_ctime_ns, s.st_mtime_ns)


def _read(path: Path, limit: int) -> tuple[bytes, tuple[int, ...]]:
    with _parent(path) as fd:
        before = _identity(os.stat(path.name, dir_fd=fd, follow_symlinks=False))
        if before[2] >= limit:
            raise ValueError("Size exceeds bound.")
        handle = os.open(
            path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd
        )
        with os.fdopen(handle, "rb") as f:
            if _identity(os.fstat(handle)) != before:
                raise ValueError("Changed before open.")
            data = f.read(limit)
            if (
                len(data) != before[2]
                or _identity(os.fstat(handle)) != before
                or _identity(os.stat(path.name, dir_fd=fd, follow_symlinks=False))
                != before
            ):
                raise ValueError("Unstable file.")
            return data, before


def _exclusive(path: Path, data: bytes) -> None:
    with _parent(path, True) as fd:
        handle = os.open(
            path.name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=fd,
        )
        with os.fdopen(handle, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(handle)
        os.fsync(fd)
    if _read(path, len(data) + 1)[0] != data:
        raise ValueError("Durable readback mismatch.")


class SyntheticCustody:
    def __init__(
        self,
        root: Path,
        source: Path,
        intent: RegistrationIntent,
        context: EvidenceContext,
        grant: Callable[[RegistrationIntent, str], bool],
        inspect: Callable[[bytes, str], bool],
        *,
        desktop: bool,
    ):
        if (
            source.parent != root.parent / "fictional-inputs"
            or source.is_relative_to(root)
            or context.disposition != "active"
            or context.bind(intent) != intent
        ):
            raise ValueError("Independent fictional input and bound metadata required.")
        self.root = root
        self.source = source
        self.intent = intent
        self.grant = grant
        self.inspect = inspect
        self.paths = {k: root / p for k, p in intent.paths(desktop=desktop).items()}
        self.identity: tuple[int, ...] | None = None
        self.phase = "prepare"

    def authorize(self, root: Path, intent: RegistrationIntent, phase: str) -> None:
        if (
            (root, intent, phase) != (self.root, self.intent, self.phase)
            or phase not in ("prepare", "publish", "commit")
            or self.grant(intent, phase) is not True
        ):
            raise PermissionError("Registration denied.")
        if (
            phase != "prepare"
            and _read(self.paths["intent"], 16385)[0] != intent.encode()
        ):
            raise ValueError("Intent changed.")
        data, identity = _read(self.source, intent.byte_length + 1)
        if (
            (self.identity is not None and self.identity != identity)
            or len(data) != intent.byte_length
            or hashlib.sha256(data).hexdigest() != intent.sha256
        ):
            raise ValueError("Source changed.")
        if phase == "prepare":
            if self.inspect(data, intent.media_type) is not True:
                raise ValueError("Media inspection refused.")
            self.identity = identity
            _exclusive(self.paths["stage"], data)
            self.phase = "intent"
        elif phase == "publish":
            if _read(self.paths["stage"], len(data) + 1)[0] != data:
                raise ValueError("Stage changed.")
            self.phase = "copy"
        else:
            if self.read_original(len(data) + 1) != data:
                raise ValueError("Original changed before commit.")
            self.phase = "receipt"

    def persist_intent(self, raw: bytes) -> None:
        if self.phase != "intent" or raw != self.intent.encode():
            raise ValueError("Unexpected intent.")
        _exclusive(self.paths["intent"], raw)
        self.phase = "publish"

    def publish_staged_no_replace(self) -> None:
        if self.phase != "copy":
            raise ValueError("Unexpected publication.")
        src, dst = self.paths["stage"], self.paths["original"]
        with _parent(src) as a, _parent(dst, True) as b:
            os.link(
                src.name, dst.name, src_dir_fd=a, dst_dir_fd=b, follow_symlinks=False
            )
            os.fsync(b)
            os.unlink(src.name, dir_fd=a)
            os.fsync(a)
        self.phase = "commit"

    def read_original(self, limit: int) -> bytes:
        if (
            self.phase not in ("commit", "receipt")
            or limit != self.intent.byte_length + 1
        ):
            raise PermissionError
        return _read(self.paths["original"], limit)[0]

    def persist_receipt(self, raw: bytes) -> None:
        if self.phase != "receipt":
            raise ValueError("Unexpected receipt.")
        _exclusive(self.paths["receipt"], raw)
        self.phase = "done"
