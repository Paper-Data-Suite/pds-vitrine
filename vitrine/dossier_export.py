"""Restricted local directory publication in the synthetic desktop lab."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Callable
from uuid import uuid4

from .class_reflections import select
from .dossier_intake import Destination
from .dossier_preparation import Preparation
from .dossier_review import ReviewTools
from .storage.desktop_lab import _hash, _rename
from .storage.dossier_packet import FIELDS, LABELS, render
from .storage.dossier_records import (
    Body,
    Change,
    History,
    Projection,
    check,
    digest,
    identity,
    link,
    project,
    registrations,
)
from .storage.local_custody import _exclusive, _parent, _read
from .storage.serialization import canonical_json_bytes as encode
from .storage.store import load_current_records

State = tuple[int, str]


@dataclass(frozen=True)
class Packet:
    target: Destination
    plan: Body
    label: str

    @property
    def key(self) -> str:
        return "packet_" + digest(self.plan)[:32]


def _private(path: Path) -> None:
    with _parent(path / "entry") as fd:
        info = os.fstat(fd)
        check(info.st_uid == os.getuid() and info.st_mode & 0o077 == 0)


def _verify_folder(path: Path, plan: Body) -> None:
    _private(path)
    inventory = plan["inventory"]
    with _parent(path / "entry") as fd:
        check(set(os.listdir(fd)) == set(inventory))
        for name, expected in inventory.items():
            stat = os.stat(name, dir_fd=fd, follow_symlinks=False)
            check(stat.st_uid == os.getuid() and stat.st_mode & 0o077 == 0)
            data, _ = _read(path / name, expected["length"] + 1)
            check(len(data) == expected["length"] and _hash(data) == expected["sha256"])
        check(set(os.listdir(fd)) == set(inventory))


def _allow(s: Preparation, packet: Packet, phase: str, expected: State) -> None:
    request = dict(
        workspace=s.lab.transaction,
        state=expected,
        actor=asdict(s.actor),
        authority_id=s.authority_id,
        authority_revision=s.authority_revision,
        purpose="institutional_evidence",
        representation="directory_package",
        scope=packet.target.draft.scope,
        seal_sha256=digest(packet.plan),
        audience=packet.plan["audience"],
        phase=phase,
    )
    if (
        s.policy("packet_" + phase, encode(dict(**request, plan=packet.plan)))
        is not True
    ):
        raise PermissionError
    for entry, grant in zip(
        packet.plan["entries"], packet.plan["audience"]["disclosures"], strict=True
    ):
        if (
            s.policy(
                "packet_item", encode(dict(**request, entry=entry, disclosure=grant))
            )
            is not True
        ):
            raise PermissionError


def _validate(
    s: Preparation,
    tools: ReviewTools,
    packet: Packet,
    phase: str,
    expected: State,
    state: Projection,
) -> tuple[str, dict[str, bytes]]:
    _allow(s, packet, phase, expected)
    scope = packet.target.draft.scope
    check(
        identity(state.records, scope, s.lab.root) == state.binding(scope)["identity"]
    )
    plan, generated = render(state, scope)
    check(encode(plan) == encode(packet.plan))
    review = state.rows("preparation_review", scope)[0]
    s.lab._authorize_record(s.policy, "check_review", Change(encode(review)), expected)
    s.lab._authorize_items(s.policy, review, expected)
    request = encode(
        dict(
            workspace=s.lab.transaction,
            state=expected,
            scope=scope,
            actor=asdict(s.actor),
            authority_id=s.authority_id,
            authority_revision=s.authority_revision,
            purpose="institutional_evidence",
            items=[
                dict(
                    association=e["association"],
                    context=c,
                    original=e["evidence"],
                    content_digest=e["source_sha256"],
                )
                for e, c in zip(plan["entries"], review["context_refs"], strict=True)
            ],
        )
    )
    label, audience = tools.resolve(request)
    check(
        isinstance(label, str)
        and label.isprintable()
        and 0 < len(label) <= 200
        and encode(audience) == encode(plan["audience"])
    )
    if packet.label:
        check(label == packet.label)
    return label, generated


def _load(s: Preparation) -> tuple[History, State, Projection]:
    history = s.lab._verified_history()
    s.lab._audit(history)
    return (
        history,
        s.lab._verify(history),
        project(load_current_records(s.lab.root), history),
    )


def _publish(
    s: Preparation, tools: ReviewTools, packet: Packet, expected: State
) -> tuple[State, Path]:
    lab = s.lab
    base = lab.root / "vitrine-v2-packets"
    target = base / packet.key
    with lab.locked():
        _allow(s, packet, "export", expected)
        history, current, state = _load(s)
        check(current == expected)
        _, generated = _validate(s, tools, packet, "build", current, state)
        plan = packet.plan
        old = state.heads.get(("packet_export", packet.key))
        if old is None:
            check(len(history) < 10000)
            draft = replace(packet.target.draft, state=state)
            event = Change(
                encode(
                    dict(
                        **draft._base("packet_export", packet.key),
                        plan=plan,
                        seal_sha256=digest(plan),
                    )
                )
            )
            state.apply(event)
            rev, prior = current
            body = event.successor(rev, prior)
            check(len(body) <= 1048576)
            _allow(s, packet, "stage", current)
            with _parent(base / "entry", True) as fd:
                _private(base)
                check(not os.path.lexists(target))
                stage = base / (".pending-" + uuid4().hex)
                os.mkdir(stage.name, 0o700, dir_fd=fd)
            for name, content in generated.items():
                _exclusive(stage / name, content)
            heads = {i.evidence_id: (ctx, i) for ctx, i in registrations(history)}
            for entry in plan["entries"]:
                ctx, intent = heads[entry["evidence"]["id"]]
                check(
                    link(ctx.body(intent)) == entry["evidence"]
                    and ctx.disposition == "active"
                )
                original = lab.root / intent.paths(desktop=True)["original"]
                raw = _read(original, entry["source_length"] + 1)[0]
                check(
                    len(raw) == entry["source_length"]
                    and _hash(raw) == entry["source_sha256"]
                )
                _exclusive(stage / entry["path"], raw)
            _verify_folder(stage, plan)
            _validate(s, tools, packet, "publish", current, state)
            check(lab._verify(history) == current)
            lab._audit(history)
            _private(base)
            _verify_folder(stage, plan)
            _rename(stage, target)
            _verify_folder(target, plan)
            try:
                _validate(s, tools, packet, "record", current, state)
            except (ValueError, PermissionError, KeyError, OSError):
                _rename(target, stage)
                raise
            check(lab._verify(history) == current)
            _verify_folder(target, plan)
            pointer = encode(
                dict(
                    schema_version="2", state_revision=rev + 1, state_sha256=_hash(body)
                )
            )
            root = lab.target / "state"
            current = lab._publish_revision(
                history,
                event,
                root / "revisions" / f"{rev + 1}.json",
                body,
                root / ("pending-" + _hash(body)[:32]),
                pointer,
            )
        else:
            check(encode(old["plan"]) == encode(plan))
        _allow(s, packet, "disclose", current)
        history, actual, state = _load(s)
        check(
            current == actual
            and encode(state.heads[("packet_export", packet.key)]["plan"])
            == encode(plan)
        )
        _validate(s, tools, packet, "return", current, state)
        _private(base)
        _verify_folder(target, plan)
        return current, target


def run_packets(
    s: Preparation,
    tools: ReviewTools,
    targets: tuple[Destination, ...],
    expected: State,
    read: Callable[[str], str],
    say: Callable[[str], None],
) -> None:
    for i, t in enumerate(targets, 1):
        say(f"{i}. {t.course} · {t.name}")
    chosen = select(read("Local packets (1,3 or ALL, Enter to cancel): "), targets)
    if not chosen:
        return
    candidates = []
    for t in chosen:
        plan, _ = render(t.draft.state, t.draft.scope)
        candidate = Packet(t, plan, "")
        _allow(s, candidate, "preview", expected)
        candidates.append(candidate)
    # One consistent snapshot for the whole selection. Never wait for input
    # or hand output to a user callback with the writer held.
    packets = []
    with s.lab.locked():
        _, current, state = _load(s)
        check(current == expected)
        for candidate in candidates:
            label, _ = _validate(s, tools, candidate, "preview", expected, state)
            packets.append(replace(candidate, label=label))
    for packet in packets:
        t = packet.target
        plan = packet.plan
        say(f"{t.course} · {t.name} · For {packet.label} · Cover and evidence index")
        for entry, decision in zip(
            plan["entries"], plan["audience"]["disclosures"], strict=True
        ):
            allowed = [FIELDS[f] for f in decision["allowed_fields"] if f != "original"]
            details = ", ".join(allowed) or "Original only"
            say(
                f"{entry['plan_position']}. {LABELS[entry['semantic_role']]} · {entry['path']} · {details}"
            )
    for phase, prompt in (
        ("freeze", "Freeze the listed contents"),
        ("seal", "Seal these reviewed packets"),
    ):
        if read(f"{prompt}? [y/N] ").strip().lower() not in ("y", "yes"):
            say("Cancelled. No export.")
            return
        with s.lab.locked():
            _, current, state = _load(s)
            check(current == expected)
            for packet in packets:
                _validate(s, tools, packet, phase, expected, state)
    if read(
        f"Export {len(packets)} separate local packets? [y/N] "
    ).strip().lower() not in ("y", "yes"):
        say("Cancelled. No export.")
        return
    for packet in packets:
        _allow(s, packet, "export", expected)
    for n, packet in enumerate(packets, 1):
        expected, path = _publish(s, tools, packet, expected)
        say(f"Verified {n} of {len(packets)} · {packet.target.name} · {path}")
    say("Local export complete. Nothing sent.")
