"""Deterministic local-only directory plan for reviewed synthetic dossiers."""

from datetime import datetime
from hashlib import sha256
from html import escape

from vitrine.models import (
    ActorAttribution,
    ProfileRevisionRef,
    WorkingPortfolioCompositionPointerRevision,
    WorkingPortfolioCompositionRevision,
)
from vitrine.models.conversion import record_to_dict

from .dossier_records import Body, Projection, check, digest, link

EXT = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}
LABELS = {
    "assessment_prompt": "Assignment prompt",
    "student_response": "Student work",
    "scoring_context": "Scoring information",
    "rubric": "Rubric",
    "supporting_cover_sheet": "Supporting cover sheet",
    "producer_feedback": "Feedback",
    "teacher_context": "Teacher notes",
    "other_authorized_support": "Supporting document",
}
FIELDS = {
    "task": "Assignment",
    "content_area": "Subject",
    "score": "Score",
    "scale": "Scale",
    "scorer": "Scorer",
    "scored_at": "Scored",
    "rubric_refs": "Rubric",
    "feedback_refs": "Feedback",
}
RENDERER = "vitrine-local-html-v1"


def page(title: str, body: str) -> bytes:
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title}</title><style>
body{{margin:7vh auto;padding:0 6%;max-width:42rem;font:1.06rem/1.55 system-ui;color:#282823;background:#fffdf8}}
h1{{font:2.6rem/1.1 Georgia,serif}}h2{{font-size:1.14rem}}a{{color:#215745}}
article{{border-top:1px solid #c7bda6;break-inside:avoid;padding:1rem 0}}
small{{color:#665531;letter-spacing:.08em}}p{{white-space:pre-wrap;overflow-wrap:anywhere}}
@page{{size:letter;margin:0.8in}}@media print{{body{{margin:0;background:white}}}}
</style><body><small>PORTFOLIO &nbsp; / &nbsp; REVIEW COPY</small><h1>{title}</h1>{body}</body></html>""".encode()


def render(state: Projection, scope: Body) -> tuple[Body, dict[str, bytes]]:
    reviews = state.rows("preparation_review", scope)
    check(len(reviews) == 1)
    review = reviews[0]
    fingerprint = review["review_input_sha256"]
    check(state.is_current(scope, fingerprint))
    vector = review["review_input"]
    audience = vector["audience"]
    items = state.included(scope)
    order = [
        entry["item_id"] for section in vector["sections"] for entry in section["items"]
    ]
    contexts = {c["item_ref"]["id"]: c for c in state.rows("assessment_context", scope)}
    # Embed the local-only base, companion and pointer together. A repeated
    # export of the same review must reconstruct the same predecessor.
    prior = [
        r
        for r in state.rows("packet_export", scope)
        if r["plan"]["companion"]["review_ref"]["revision"] < review["revision"]
    ]
    revision = len(prior) + 1
    actor = ActorAttribution(**review["actor"])
    when = datetime.fromisoformat(review["recorded_at"])
    base = WorkingPortfolioCompositionRevision(
        portfolio_id=scope["portfolio_id"],
        portfolio_subject_id=scope["portfolio_subject_id"],
        profile_binding_id=scope["profile_binding_id"],
        profile_revision=ProfileRevisionRef(**scope["profile_revision"]),
        composition_revision=revision,
        selection_ids=(),
        placement_ids=(),
        arrangement_ids=(),
        created_at=when,
        created_by=actor,
        predecessor_composition_revision=revision - 1 or None,
    )
    pointer = WorkingPortfolioCompositionPointerRevision(
        composition_pointer_id="pointer_" + digest(scope)[:32],
        pointer_revision=revision,
        portfolio_id=base.portfolio_id,
        profile_binding_id=base.profile_binding_id,
        composition_revision=revision,
        pointed_at=when,
        pointed_by=actor,
        authority_reference=review["authority_ref"]["id"],
        predecessor_pointer_revision=revision - 1 or None,
    )
    companion = dict(
        schema_version="2",
        record_type="dossier_composition",
        scope=scope,
        composition_revision=revision,
        review_ref=link(review),
        context_refs=review["context_refs"],
        sections=[
            dict(
                section_id=s["section_id"],
                items=[
                    dict(kind="local", local_association_ref=link(items[i["item_id"]]))
                    for i in s["items"]
                ],
            )
            for s in vector["sections"]
        ],
    )
    companion["content_digest"] = digest(companion)
    index = []
    entries = []
    for n, (k, grant) in enumerate(zip(order, audience["disclosures"], strict=True), 1):
        item = items[k]
        evidence = state.resolve(item)
        name = f"item-{n:03d}." + EXT[evidence["media_type"]]
        role = item["role"]
        entries.append(
            dict(
                entry_plan_id=f"entry_{n:03d}",
                plan_position=n,
                ordinal=n,
                section_id=item["section_id"],
                semantic_role=role,
                content_class="original",
                materialization_kind="copied_local_original",
                association=link(item),
                evidence=link(evidence),
                media_type=evidence["media_type"],
                source_sha256=evidence["sha256"],
                source_length=evidence["byte_length"],
                output_sha256=evidence["sha256"],
                output_length=evidence["byte_length"],
                path=name,
            )
        )
        index.append(
            f'<article><small>ITEM {n:02d}</small><h2><a href="{name}">{LABELS[role]}</a></h2>'
        )
        for field, title in FIELDS.items():
            if field not in grant["allowed_fields"]:
                continue
            part = contexts[k][field]
            value = part["state"]
            if value == "known":
                value = part["value"]
                if field.endswith("_refs"):
                    value = ", ".join(
                        f"Item {order.index(ref['id']) + 1}" for ref in value
                    )
            index.append(f"<p><strong>{title}</strong> · {escape(str(value))}</p>")
        index.append(f"<small>{name}</small></article>")
    noun = "document" if len(order) == 1 else "documents"
    generated = {
        "00-cover.html": page(
            "Portfolio evidence",
            f'<p>{len(order)} original {noun}</p><p><a href="01-index.html">Open the evidence index</a></p>',
        ),
        "01-index.html": page("Evidence index", "".join(index)),
    }
    inventory = {
        name: dict(length=len(raw), sha256=sha256(raw).hexdigest())
        for name, raw in generated.items()
    }
    inventory.update(
        {
            e["path"]: dict(length=e["output_length"], sha256=e["output_sha256"])
            for e in entries
        }
    )
    plan = dict(
        composition=record_to_dict(base),
        pointer=record_to_dict(pointer),
        companion=companion,
        review_input_sha256=fingerprint,
        audience=audience,
        renderer=RENDERER,
        entries=entries,
        inventory=inventory,
        inventory_sha256=digest(inventory),
    )
    return plan, generated


def receipt(state: Projection, scope: Body) -> Body:
    plan, _ = render(state, scope)
    return dict(plan=plan, seal_sha256=digest(plan))
