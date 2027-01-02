"""B5 local-only dossier projection for the isolated desktop store."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from vitrine.identity_state import collect_identity_state_issues, project_identity_state
from vitrine.models import (
    ActorAttribution,
    ClassQualifiedStudentRef,
    Portfolio,
    PortfolioProfileBinding,
    PortfolioSubject,
    PortfolioSubjectClassLink,
    ProfileRevisionRef,
    VitrineRecord,
)
from vitrine.models.common import canonical_datetime_text, require_identifier
from vitrine.subject_services import resolve_roster_student

from .dossier import RegistrationIntent
from .local_evidence import EvidenceContext
from .serialization import canonical_json_bytes as encode

Body = dict[str, Any]
Entry = tuple[EvidenceContext, RegistrationIntent]
ROLES = {
    "cover": ("supporting_cover_sheet",),
    "task": ("assessment_prompt",),
    "responses": ("student_response",),
    "evaluation": ("rubric", "scoring_context", "producer_feedback"),
    "notes_for_reviewer": ("teacher_context", "other_authorized_support"),
}
REQUIRED = ("assessment_prompt", "student_response", "rubric", "scoring_context")
FIELDS = (
    "task",
    "content_area",
    "score",
    "scale",
    "scorer",
    "scored_at",
    "rubric_refs",
    "feedback_refs",
)
PROFILE = ProfileRevisionRef(
    portfolio_profile_id="institutional_local", profile_revision=1
)
TEMPLATE = dict(
    purpose="institutional_evidence",
    profile_revision=asdict(PROFILE),
    sections=[dict(section_id=k, roles=v) for k, v in ROLES.items()],
    required=REQUIRED,
)


def check(ok: bool) -> None:
    if not ok:
        raise ValueError("Invalid or stale dossier input.")


def digest(value: object) -> str:
    return sha256(encode(value)).hexdigest()


def identifier(value: Any) -> str:
    result = require_identifier(value, "dossier identifier")
    check(value == result)
    return result


def text(value: Any) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 4096
        or any(c in value for c in "<>")
        or not value.replace("\n", "").isprintable()
    ):
        raise ValueError("Expected bounded plain text.")
    return value


def ref(row: Body) -> Body:
    return dict(id=row["id"], revision=row["revision"])


def link(row: Body) -> Body:
    return dict(kind=row["record_type"], **ref(row))


@dataclass(frozen=True)
class Change:
    raw: bytes

    def row(self) -> Body:
        value = json.loads(self.raw)
        if not isinstance(value, dict) or encode(value) != self.raw:
            raise ValueError("Invalid dossier record.")
        return value

    @classmethod
    def group(cls, rows: list[Body]) -> Change:
        check(1 <= len(rows) <= 250)
        return cls(
            encode(
                rows[0]
                if len(rows) == 1
                else dict(record_type="assessment_batch", records=rows)
            )
        )

    def members(self) -> list[Body]:
        row = self.row()
        if row.get("record_type") != "assessment_batch":
            return [row]
        rows = row.get("records")
        if (
            set(row) != {"record_type", "records"}
            or not isinstance(rows, list)
            or not 2 <= len(rows) <= 250
            or not all(
                isinstance(r, dict)
                and r.get("record_type")
                in ("assessment_context", "local_association", "institutional_binding")
                and isinstance(r.get("id"), str)
                for r in rows
            )
            or len({r["id"] for r in rows}) != len(rows)
        ):
            raise ValueError("Invalid assessment group.")
        for key in ("actor", "recorded_at", "authority_ref"):
            check(all(encode(r.get(key)) == encode(rows[0].get(key)) for r in rows))
        if any(r["record_type"] != rows[0]["record_type"] for r in rows):
            check(
                len(rows) % 2 == 0
                and all(
                    r["record_type"]
                    == ("local_association", "assessment_context")[i % 2]
                    for i, r in enumerate(rows)
                )
            )
        if rows[0]["record_type"] == "institutional_binding":
            check(all("creation" in r for r in rows))
        return rows

    def successor(self, revision: int, previous: str) -> bytes:
        return encode(
            dict(
                schema_version="2",
                state_revision=revision + 1,
                previous_state_revision=revision,
                previous_state_sha256=previous,
                added_records=self.members(),
                intent_sha256=sha256(self.raw).hexdigest(),
            )
        )


History = tuple[Entry | Change, ...]


def registrations(history: History) -> tuple[Entry, ...]:
    return tuple(e for e in history if not isinstance(e, Change))


def task_name(value: str) -> str:
    return " ".join(text(value).casefold().split())


def response_id(
    scope: Body, title: str, sha: str, assessment_id: str | None = None
) -> str:
    check(text(title).isprintable() and title.strip() == title and len(title) <= 120)
    if assessment_id is not None:
        return (
            "assignment_" + digest([scope, identifier(assessment_id), title, sha])[:32]
        )
    return "response_" + digest([scope, title, sha])[:32]


def student_digest(student: Any) -> str:
    return digest(
        [
            student.class_id,
            student.student_id,
            student.first_name,
            student.last_name,
            student.period,
            dict(student.extra_fields),
        ]
    )


def verify_student(root: Path, creation: Body) -> None:
    ref = ClassQualifiedStudentRef(**creation["student"])
    resolved = resolve_roster_student(root, ref)
    check(
        resolved.status == "resolvable"
        and resolved.student is not None
        and student_digest(resolved.student) == creation["roster_digest"]
    )


def roster_scope(ref: ClassQualifiedStudentRef) -> Body:
    token = digest(asdict(ref))[:32]
    return dict(
        portfolio_id="portfolio_" + token,
        portfolio_subject_id="subject_" + token,
        profile_binding_id="binding_" + token,
        profile_revision=asdict(PROFILE),
    )


def new_records(
    records: tuple[VitrineRecord, ...],
    ref: ClassQualifiedStudentRef,
    actor: ActorAttribution,
    when: datetime,
) -> tuple[VitrineRecord, ...]:
    scope = roster_scope(ref)
    sid, pid = scope["portfolio_subject_id"], scope["portfolio_id"]
    lid = "link_" + digest(asdict(ref))[:32]
    check(
        not any(
            getattr(r, "portfolio_subject_id", None) == sid
            or getattr(r, "portfolio_id", None) == pid
            or getattr(r, "subject_link_id", None) == lid
            or getattr(r, "profile_binding_id", None) == scope["profile_binding_id"]
            or (isinstance(r, PortfolioSubjectClassLink) and r.student_reference == ref)
            for r in records
        )
    )
    return (
        PortfolioSubject(portfolio_subject_id=sid, created_by=actor, created_at=when),
        PortfolioSubjectClassLink(
            portfolio_subject_id=sid,
            subject_link_id=lid,
            student_reference=ref,
            confirmed_by=actor,
            confirmed_at=when,
            confirmation_basis="teacher_confirmed",
            authority_reference="roster",
        ),
        Portfolio(
            portfolio_id=pid,
            portfolio_subject_id=sid,
            created_by=actor,
            created_at=when,
        ),
    )


def identity(
    records: tuple[VitrineRecord, ...], scope: Body, root: Path | None = None
) -> Body:
    pid = identifier(scope["portfolio_id"])
    subject = identifier(scope["portfolio_subject_id"])
    binding = identifier(scope["profile_binding_id"])
    check(
        encode(scope)
        == encode(
            dict(
                portfolio_id=pid,
                portfolio_subject_id=subject,
                profile_binding_id=binding,
                profile_revision=asdict(PROFILE),
            )
        )
    )
    check(
        len(
            [
                p
                for p in records
                if isinstance(p, Portfolio)
                and p.portfolio_id == pid
                and p.portfolio_subject_id == subject
            ]
        )
        == 1
    )
    check(
        not any(
            isinstance(p, PortfolioProfileBinding)
            and (p.portfolio_id == pid or p.profile_binding_id == binding)
            for p in records
        )
    )
    state = project_identity_state(records)
    check(not collect_identity_state_issues(state))
    links = state.current_links(subject)
    check(len(links) == 1)
    current = links[0]
    student = current.student_reference
    check(state.current_subject_for_reference(student) == subject)
    if root is not None:
        resolution = resolve_roster_student(root, student)
        check(
            resolution.status == "resolvable"
            and resolution.student is not None
            and resolution.student.class_id == student.class_id
        )
    return {
        k: dict(id=v, revision=1)
        for k, v in dict(
            decision=current.subject_link_id,
            year=student.school_year,
            class_link=student.class_id,
            student=student.student_id,
        ).items()
    }


def owner(actor: Body) -> tuple[str, str]:
    return actor["owning_system"], actor["actor_id"]


def template_id(actor: Body, name: str) -> str:
    return "tpl_" + digest([owner(actor), name.casefold()])[:32]


class Projection:
    """Reconstruct records from their exact predecessors, never from the latest label."""

    def __init__(self, records: tuple[VitrineRecord, ...]):
        self.records = records
        self.stale: set[str] = set()
        self.evidence: dict[str, Body] = {}
        self.registrations: dict[str, Entry] = {}
        self.first_tasks: dict[str, str] = {}
        self.heads: dict[tuple[str, str], Body] = {}

    def rows(self, kind: str, scope: Body) -> list[Body]:
        return [
            r for (k, _), r in self.heads.items() if k == kind and r["scope"] == scope
        ]

    def binding(self, scope: Body) -> Body:
        rows = self.rows("institutional_binding", scope)
        check(len(rows) == 1)
        return rows[0]

    def included(self, scope: Body) -> dict[str, Body]:
        return {
            r["id"]: r
            for r in self.rows("local_association", scope)
            if r["decision"] == "include"
        }

    def resolve(self, association: Body) -> Body:
        evidence = self.evidence[association["evidence_ref"]["id"]]
        check(
            evidence["scope"] == association["scope"]
            and evidence["disposition"] == "active"
            and encode(link(evidence)) == encode(association["evidence_ref"])
            and evidence["sha256"] == association["evidence_sha256"]
        )
        return evidence

    def assessment_conflict(
        self, scope: Body, title: str, assessment_id: str | None
    ) -> str | None:
        responses = [
            r
            for r in self.rows("local_association", scope)
            if r["role"] == "student_response"
        ]
        if not responses:
            return None
        if assessment_id is None:
            return "missing_id"
        contexts = {
            r["item_ref"]["id"]: r for r in self.rows("assessment_context", scope)
        }
        if any(item.get("assessment_id") == assessment_id for item in responses):
            return "recorded"
        for item in responses:
            key = item["id"]
            current = contexts.get(key, {}).get("task", {}).get("value")
            if not current:
                return "untitled"
            if task_name(title) in (task_name(current), self.first_tasks.get(key)):
                return "same_title"
        return None

    def _responses(self, members: list[Body]) -> None:
        """Replay only new response/task pairs, with distinct students and originals."""
        scopes = set()
        hashes = set()
        title = text(members[1]["task"]["value"])
        assessment_id = members[0].get("assessment_id")
        if assessment_id is not None:
            identifier(assessment_id)
        for item, ctx in zip(members[::2], members[1::2], strict=True):
            scope = item["scope"]
            check(item.get("assessment_id") == assessment_id)
            if assessment_id is not None:
                check(self.assessment_conflict(scope, title, assessment_id) is None)
            original = self.resolve(item)
            check(
                item["role"] == "student_response"
                and item["decision"] == "include"
                and original["origin_kind"] == "supplied_document"
                and original["revision"] == 1
                and original["id"]
                == item["id"]
                == response_id(scope, title, original["sha256"], assessment_id)
                and not any(
                    k != item["id"] and r["sha256"] == original["sha256"]
                    for k, r in self.evidence.items()
                )
                and owner(original["actor"]) == owner(item["actor"])
                and encode(scope) not in scopes
                and original["sha256"] not in hashes
            )
            check(
                not any(
                    (assessment_id is None and r["role"] == "student_response")
                    or r["evidence_sha256"] == original["sha256"]
                    for r in self.included(scope).values()
                )
            )
            check(
                ctx["revision"] == 1
                and ctx["scope"] == scope
                and ctx["item_ref"] == link(item)
                and ctx["task"]["value"] == title
                and "template_ref" not in ctx
                and all(ctx[f] == dict(state="unknown") for f in FIELDS if f != "task")
            )
            scopes.add(encode(scope))
            hashes.add(original["sha256"])
            self._apply(Change(encode(item)), assessment_id)
            self.apply(Change(encode(ctx)))

    def apply(self, event: Entry | Change) -> None:
        self._apply(event, None)

    def _apply(self, event: Entry | Change, assessment_id: str | None) -> None:
        if not isinstance(event, Change):
            ctx, i = event
            self.evidence[i.evidence_id] = ctx.body(i)
            self.registrations[i.evidence_id] = event
            return
        try:
            members = event.members()
            if (
                len(members) > 1
                and members[0]["record_type"] != members[1]["record_type"]
            ):
                self._responses(members)
                return
            if (
                len(members) > 1
                and members[0]["record_type"] == "institutional_binding"
            ):
                for member in members:
                    self.apply(Change(encode(member)))
                return
            if len(members) > 1 and members[0]["record_type"] == "local_association":
                originals: dict[str, str] = {}
                destinations = set()
                for member in members:
                    role = member["role"]
                    check(
                        role in ("assessment_prompt", "rubric")
                        and member["decision"] == "include"
                    )
                    check(
                        originals.setdefault(role, member["evidence_sha256"])
                        == member["evidence_sha256"]
                    )
                    check(len(set(originals.values())) == len(originals))
                    original = self.resolve(member)
                    check(
                        original["origin_kind"] == "supplied_document"
                        and original["revision"] == 1
                        and original["id"] == member["id"]
                        and owner(original["actor"]) == owner(member["actor"])
                    )
                    destination = (encode(member["scope"]), role)
                    check(destination not in destinations)
                    destinations.add(destination)
                    check(
                        not any(
                            a["role"] == role
                            for a in self.included(member["scope"]).values()
                        )
                    )
                    self.apply(Change(encode(member)))
                return
            if len(members) > 1:
                shared: dict[str, bytes] = {}
                check(
                    all(
                        encode(m.get("template_ref"))
                        == encode(members[0].get("template_ref"))
                        for m in members
                    )
                )
                for member in members:
                    old_context = self.heads.get(("assessment_context", member["id"]))
                    changed = False
                    for field in FIELDS:
                        previous = (
                            old_context[field] if old_context else dict(state="unknown")
                        )
                        if encode(member[field]) == encode(previous):
                            continue
                        if field == "rubric_refs" and "template_ref" in member:
                            changed = True
                            continue
                        check(field in ("task", "content_area", "scale"))
                        if field == "scale" and old_context:
                            check(old_context["score"]["state"] != "known")
                        check(member[field]["state"] == "known")
                        proposed = encode(member[field])
                        check(shared.setdefault(field, proposed) == proposed)
                        changed = True
                    check(changed)
                    self.apply(Change(encode(member)))
                return
            row = members[0]
            kind = row["record_type"]
            key = (kind, identifier(row["id"]))
            old = self.heads.get(key)
            scope = row["scope"]
            actor = ActorAttribution(**row["actor"])
            check(actor.actor_kind == "authorized_adult")
            when = canonical_datetime_text(datetime.fromisoformat(row["recorded_at"]))
            authority = row["authority_ref"]
            check(type(authority["revision"]) is int and authority["revision"] > 0)
            base = dict(
                schema_version="2",
                record_type=kind,
                id=key[1],
                revision=old["revision"] + 1 if old else 1,
                predecessor_ref=link(old) if old else None,
                scope=scope,
                actor=asdict(actor),
                recorded_at=when,
                authority_ref=dict(
                    kind="authority",
                    id=identifier(authority["id"]),
                    revision=authority["revision"],
                ),
            )
            if old:
                check(
                    encode(old["scope"]) == encode(scope) and when >= old["recorded_at"]
                )
            fields: Body
            records = self.records
            if kind == "institutional_binding":
                check(
                    old is None
                    and key[1] == scope["profile_binding_id"]
                    and not any(
                        k == "institutional_binding"
                        and v["scope"]["portfolio_id"] == scope["portfolio_id"]
                        for (k, _), v in self.heads.items()
                    )
                )
                if "creation" in row:
                    creation = row["creation"]
                    ref_student = ClassQualifiedStudentRef(**creation["student"])
                    fingerprint = creation["roster_digest"]
                    check(
                        isinstance(fingerprint, str)
                        and len(fingerprint) == 64
                        and all(c in "0123456789abcdef" for c in fingerprint)
                    )
                    check(scope == roster_scope(ref_student))
                    check(not any(e["scope"] == scope for e in self.evidence.values()))
                    records += new_records(
                        records, ref_student, actor, datetime.fromisoformat(when)
                    )
                    base["creation"] = dict(
                        student=asdict(ref_student), roster_digest=fingerprint
                    )
                fields = dict(
                    template=TEMPLATE,
                    profile_digest=digest(TEMPLATE),
                    identity=identity(records, scope),
                )
            else:
                check(encode(self.binding(scope)["scope"]) == encode(scope))
                if kind == "local_association":
                    fields = self.association(row, old)
                    if assessment_id is not None:
                        fields["assessment_id"] = assessment_id
                    elif old and "assessment_id" in old:
                        fields["assessment_id"] = old["assessment_id"]
                elif kind == "packet_export":
                    from .dossier_packet import receipt

                    check(old is None)
                    fields = receipt(self, scope, row["plan"]["renderer"])
                    check(key[1] == "packet_" + fields["seal_sha256"][:32])
                elif kind == "assessment_template":
                    check(old is None)
                    fields = self.template_fields(row)
                elif kind == "assessment_context":
                    fields = self.context(row, old)
                    if "template_ref" in row:
                        fields["template_ref"] = self.validate_application(row, old)
                elif kind == "preparation_review":
                    check(not any(r["id"] != key[1] for r in self.rows(kind, scope)))
                    fields = self.review(scope, row["review_input"], row["actor"], when)
                else:
                    raise ValueError("Unknown dossier record.")
            check(event.raw == encode({**base, **fields}))
            if kind == "preparation_review":
                self.stale.discard(scope["profile_binding_id"])
            elif kind not in ("assessment_template", "packet_export"):
                self.stale.add(scope["profile_binding_id"])
            if kind == "assessment_context" and row["task"]["state"] == "known":
                self.first_tasks.setdefault(
                    row["item_ref"]["id"], task_name(row["task"]["value"])
                )
            self.records = records
            self.heads[key] = row
        except (
            KeyError,
            IndexError,
            TypeError,
            AttributeError,
            OverflowError,
            RecursionError,
        ) as exc:
            raise ValueError("Malformed dossier record.") from exc

    def association(self, row: Body, old: Body | None) -> Body:
        role = row["role"]
        check(role in ROLES[row["section_id"]])
        fields = {
            key: row[key]
            for key in (
                "section_id",
                "role",
                "decision",
                "evidence_ref",
                "evidence_sha256",
            )
        }
        if row["decision"] == "remove":
            check(old is not None and old["decision"] == "include")
            if old is None:
                raise ValueError
            return {**{key: old[key] for key in fields}, "decision": "remove"}
        check(row["decision"] == "include" and old is None)
        self.resolve(row)
        check(
            not any(
                a["role"] == role and a["evidence_ref"] == row["evidence_ref"]
                for a in self.included(row["scope"]).values()
            )
        )
        return fields

    def template_fields(self, row: Body) -> Body:
        name = text(row["name"])
        check(name.isprintable() and len(name) <= 80 and name == name.strip())
        check(row["id"] == template_id(row["actor"], name))
        source = self.heads[("assessment_context", row["source"]["id"])]
        check(source["scope"] == row["scope"])
        items = self.included(row["scope"])
        response = items[source["item_ref"]["id"]]
        check(response["role"] == "student_response")
        self.resolve(response)
        details = {
            k: source[k]["value"]
            for k in ("task", "content_area", "scale")
            if source[k]["state"] == "known"
        }
        check("task" in details)
        evidence = {}
        for role, key in row["selections"].items():
            check(role in ("assessment_prompt", "rubric"))
            item = items[key]
            check(item["role"] == role)
            evidence[role] = self.resolve(item)["sha256"]
        return dict(
            name=name,
            source=link(source),
            details=details,
            selections=row["selections"],
            evidence=evidence,
        )

    def matches(self, template: Body, scope: Body) -> Body:
        result: Body = {}
        for role, sha in template["evidence"].items():
            original = self.included(template["scope"]).get(
                template["selections"][role]
            )
            check(original is not None)
            if original is None:
                raise ValueError
            check(self.resolve(original)["sha256"] == sha)
            found = [
                a
                for a in self.included(scope).values()
                if a["role"] == role and a["evidence_sha256"] == sha
            ]
            check(len(found) == 1)
            self.resolve(found[0])
            result[role] = link(found[0])
        return result

    def validate_application(self, row: Body, old: Body | None) -> Body:
        template = self.heads[("assessment_template", row["template_ref"]["id"])]
        check(owner(row["actor"]) == owner(template["actor"]))
        check(
            self.included(row["scope"])[row["item_ref"]["id"]]["role"]
            == "student_response"
        )
        matches = self.matches(template, row["scope"])
        for field in FIELDS:
            previous = old[field] if old else dict(state="unknown")
            value = row[field]
            if field in template["details"]:
                check(
                    value["state"] == "known"
                    and value["value"] == template["details"][field]
                )
                if field == "scale" and old and old["score"]["state"] == "known":
                    check(encode(previous) == encode(value))
            elif field == "rubric_refs" and "rubric" in matches:
                check(
                    value["state"] == "known" and value["value"] == [matches["rubric"]]
                )
                if previous["state"] == "known":
                    check(encode(previous) == encode(value))
            else:
                check(encode(value) == encode(previous))
        return link(template)

    def context(self, row: Body, old: Body | None) -> Body:
        items = self.included(row["scope"])
        target = items[row["item_ref"]["id"]]
        self.resolve(target)
        item = link(target)
        check(old is None or old["item_ref"] == item)
        check(
            not any(
                c["id"] != row["id"] and c["item_ref"] == item
                for c in self.rows("assessment_context", row["scope"])
            )
        )
        result: Body = dict(item_ref=item)
        for field in FIELDS:
            value = row[field]
            state = value["state"]
            check(state in ("known", "unknown", "missing", "unavailable"))
            if state != "known":
                result[field] = dict(state=state)
                continue
            raw = value["value"]
            if field in ("feedback_refs", "rubric_refs"):
                check(isinstance(raw, list) and 0 < len(raw) <= 100)
                links = []
                for r in raw:
                    check(r["id"] in items)
                    associated = items[r["id"]]
                    check(encode(r) == encode(link(associated)))
                    check(
                        associated["role"]
                        == ("rubric" if field == "rubric_refs" else "producer_feedback")
                    )
                    self.resolve(associated)
                    check(link(associated) not in links and associated != target)
                    links.append(link(associated))
                raw = links
            elif field == "scored_at":
                raw = canonical_datetime_text(datetime.fromisoformat(raw))
            else:
                raw = text(raw)
            if old and encode(value) == encode(old[field]):
                result[field] = old[field]
                continue
            result[field] = dict(
                state=state,
                value=raw,
                origin="teacher",
                actor=row["actor"],
                recorded_at=row["recorded_at"],
            )
        return result

    def review(self, scope: Body, request: Body, actor: Body, when: str) -> Body:
        binding = self.binding(scope)
        items = self.included(scope)
        order = [
            item["item_id"]
            for section in request["sections"]
            for item in section["items"]
        ]
        check(
            0 < len(order) <= 100
            and len(order) == len(items)
            and set(order) == set(items)
        )
        audience = request["audience"]
        policy = audience["policy_revision"]
        check(
            type(policy) is int
            and policy > 0
            and audience["representation"] == "directory_package"
        )
        check(request["decision"] in ("prepare", "revise"))
        check(len(audience["disclosures"]) == len(order))
        sections: dict[str, list[Body]] = {k: [] for k in ROLES}
        contexts = []
        context_refs = []
        disclosures = []
        total = 0
        for index, key in enumerate(order):
            a = items[key]
            evidence = self.resolve(a)
            total += evidence["byte_length"]
            check(total <= 256 * 1024 * 1024)
            sections[a["section_id"]].append(
                dict(
                    item_id=key,
                    kind="local",
                    join=dict(association=ref(a), registration=ref(evidence)),
                    materialization="copied_local_original",
                    publication_digest=None,
                    content_digest=evidence["sha256"],
                )
            )
            matches = [
                r
                for r in self.rows("assessment_context", scope)
                if r["item_ref"] == link(a)
            ]
            check(len(matches) == 1)
            context = matches[0]
            self.context(context, context)
            contexts.append(
                dict(item_id=key, context=ref(context), digest=digest(context))
            )
            context_refs.append(link(context))
            grant = audience["disclosures"][index]
            decision = grant["decision"]
            check(type(decision["revision"]) is int and decision["revision"] > 0)
            allowed = grant["allowed_fields"]
            check(
                isinstance(allowed, list)
                and "original" in allowed
                and len(allowed) == len(set(allowed))
                and set(allowed) <= set(FIELDS) | {"original"}
            )
            disclosures.append(
                dict(
                    item_id=key,
                    decision=dict(
                        id=identifier(decision["id"]), revision=decision["revision"]
                    ),
                    allowed_fields=allowed,
                )
            )
        check([i["item_id"] for group in sections.values() for i in group] == order)
        slots: list[tuple[str, str | None]] = [
            (role, next((k for k in order if items[k]["role"] == role), None))
            for role in REQUIRED
        ]
        slots.extend((items[k]["role"], k) for k in order)
        observations = []
        check(len(request["observations"]) == len(slots))
        for index, (role, key) in enumerate(slots):
            ack = request["observations"][index]["acknowledgment"]
            if key is None and ack is not None:
                ack = dict(actor=actor, time=when, reason=text(ack["reason"]))
            else:
                check(ack is None)
            if request["decision"] == "prepare":
                check(key is not None or ack is not None)
            observations.append(
                dict(
                    slot=role,
                    item_id=key,
                    state="present" if key else "missing",
                    reason_code="inspected" if key else "not_provided",
                    acknowledgment=ack,
                )
            )
        review_input = dict(
            domain="vitrine.dossier.review.v1",
            scope=scope,
            identity=binding["identity"],
            purpose="institutional_evidence",
            profile_digest=binding["profile_digest"],
            sections=[dict(section_id=k, items=v) for k, v in sections.items()],
            contexts=contexts,
            observations=observations,
            audience=dict(
                recipient_scope=identifier(audience["recipient_scope"]),
                representation="directory_package",
                policy_revision=policy,
                disclosures=disclosures,
            ),
            decision=request["decision"],
        )
        return dict(
            ordered_item_refs=[
                dict(kind="local", local_association_ref=link(items[k])) for k in order
            ],
            context_refs=context_refs,
            observations=observations,
            decision=request["decision"],
            review_input=review_input,
            review_input_sha256=digest(review_input),
        )

    def is_current(self, scope: Body, expected: str) -> bool:
        reviews = self.rows("preparation_review", scope)
        if len(reviews) != 1 or scope["profile_binding_id"] in self.stale:
            return False
        row = reviews[0]
        try:
            current = self.review(
                scope, row["review_input"], row["actor"], row["recorded_at"]
            )
        except (ValueError, KeyError):
            return False
        return bool(
            row["decision"] == "prepare"
            and expected == row["review_input_sha256"] == current["review_input_sha256"]
        )


def project(records: tuple[VitrineRecord, ...], history: History) -> Projection:
    result = Projection(records)
    for event in history:
        result.apply(event)
    return result


@dataclass(frozen=True)
class Draft:
    """Build explicit commands from a verified projection; commit validates again."""

    state: Projection
    scope: Body
    actor: ActorAttribution
    recorded_at: datetime
    authority_id: str
    authority_revision: int

    def _base(self, kind: str, key: str) -> Body:
        old = self.state.heads.get((kind, key))
        return dict(
            schema_version="2",
            record_type=kind,
            id=key,
            revision=old["revision"] + 1 if old else 1,
            predecessor_ref=link(old) if old else None,
            scope=self.scope,
            actor=asdict(self.actor),
            recorded_at=canonical_datetime_text(self.recorded_at),
            authority_ref=dict(
                kind="authority", id=self.authority_id, revision=self.authority_revision
            ),
        )

    def save_template(
        self, name: str, context: Body, selections: dict[str, str]
    ) -> Change:
        row = self._base("assessment_template", template_id(asdict(self.actor), name))
        row.update(name=name, source=link(context), selections=selections)
        row.update(self.state.template_fields(row))
        return Change(encode(row))

    def activate(self) -> Change:
        return Change(
            encode(
                dict(
                    **self._base(
                        "institutional_binding", self.scope["profile_binding_id"]
                    ),
                    template=TEMPLATE,
                    profile_digest=digest(TEMPLATE),
                    identity=identity(self.state.records, self.scope),
                )
            )
        )

    def include(self, key: str, evidence_id: str, revision: int, role: str) -> Change:
        evidence = self.state.evidence[evidence_id]
        check(type(revision) is int and evidence["revision"] == revision)
        sections = [section for section, roles in ROLES.items() if role in roles]
        check(len(sections) == 1)
        return Change(
            encode(
                dict(
                    **self._base("local_association", key),
                    role=role,
                    section_id=sections[0],
                    evidence_ref=link(evidence),
                    evidence_sha256=evidence["sha256"],
                    decision="include",
                )
            )
        )

    def remove(self, key: str) -> Change:
        old = self.state.included(self.scope)[key]
        return Change(
            encode(
                {**old, **self._base("local_association", key), "decision": "remove"}
            )
        )

    def assess(self, key: str, item: str, fields: Body) -> Change:
        check(set(fields) == set(FIELDS))
        row = self._base("assessment_context", key)
        row["item_ref"] = link(self.state.included(self.scope)[item])
        for name, value in fields.items():
            check(
                set(value)
                == ({"state", "value"} if value["state"] == "known" else {"state"})
            )
            row[name] = value
            if value["state"] == "known":
                row[name] = dict(
                    **value,
                    origin="teacher",
                    actor=row["actor"],
                    recorded_at=row["recorded_at"],
                )
        old = self.state.heads.get(("assessment_context", key))
        if old:
            for name, value in fields.items():
                if encode(value) == encode(
                    {k: old[name][k] for k in value if k in old[name]}
                ):
                    row[name] = old[name]
        return Change(encode(row))

    def review(
        self,
        key: str,
        order: list[str],
        audience: Body,
        acknowledgments: dict[str, str],
        decision: str,
    ) -> Change:
        base = self._base("preparation_review", key)
        items = self.state.included(self.scope)
        check(set(acknowledgments) <= set(REQUIRED))
        check(
            set(audience)
            == {"recipient_scope", "representation", "policy_revision", "disclosures"}
        )
        check([g["item_id"] for g in audience["disclosures"]] == order)
        request = dict(
            sections=[dict(items=[dict(item_id=k) for k in order])],
            observations=[
                dict(
                    acknowledgment=dict(reason=acknowledgments[r])
                    if r in acknowledgments
                    else None
                )
                for r in REQUIRED
            ]
            + [dict(acknowledgment=None) for _ in items],
            audience=audience,
            decision=decision,
        )
        fields = self.state.review(
            self.scope, request, base["actor"], base["recorded_at"]
        )
        check(encode(fields["review_input"]["audience"]) == encode(audience))
        return Change(encode({**base, **fields}))
