# Vitrine Architecture Decision Records

Architecture Decision Records document significant Vitrine decisions, their context, consequences, alternatives, and required follow-up.

## Current decisions

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-vitrine-module-boundaries-and-authority.md) | Vitrine Module Boundaries and Authority | Accepted |
| [0002](0002-portfolio-subject-identity-and-roster-linking.md) | Portfolio Subject Identity and Roster Linking | Accepted |
| [0003](0003-versioned-portfolio-profiles.md) | Versioned Portfolio Profiles | Accepted |
| [0004](0004-candidate-discovery-and-source-references.md) | Candidate Discovery and Source References | Accepted |
| [0005](0005-producer-artifact-exposure-boundaries.md) | Producer Artifact Exposure Boundaries | Accepted |
| [0006](0006-selection-ordering-annotation-and-reflection.md) | Selection, Ordering, Annotation, and Reflection | Accepted |
| [0007](0007-snapshot-export-checksum-and-immutability.md) | Snapshot, Export, Checksum, and Immutability | Accepted |
| [0008](0008-privacy-redaction-and-audience-controls.md) | Privacy, Redaction, and Audience Controls | Accepted |
| [0009](0009-regulated-portfolio-and-compliance-profiles.md) | Regulated Portfolio and Compliance Profiles | Accepted |
| [0010](0010-teacher-evidence-dossiers.md) | Teacher Evidence Dossiers | Proposed |

## Status meanings

### Proposed

The decision is under review and does not yet govern as an accepted project decision.

### Accepted

The decision governs later contracts and implementation unless explicitly superseded.

### Superseded

A later ADR replaces the decision. The earlier ADR remains part of project history and links to its replacement.

### Deprecated

The decision should not guide new work but has no single complete replacement.

### Rejected

The proposal was considered but not adopted. It may remain documented when the reasoning is useful.

## ADR maintenance rules

- Use the next unused four-digit number.
- Do not reuse numbers.
- Begin a new architectural decision as **Proposed** unless maintainers explicitly accept it.
- Do not silently reverse or materially expand an Accepted ADR.
- Use a new ADR to supersede an earlier accepted decision.
- Preserve the earlier decision and rationale.
- Link supporting research, architecture, contracts, examples, and sibling decisions.

## Relationship to other documentation

- [Architecture index](../architecture/README.md)
- [Portfolio Subject identity design](../design/portfolio-subject-identity.md)
- [Representative identity examples](../examples/portfolio-subject-identity-examples.md)
- [Versioned Portfolio Profile design](../design/portfolio-profile-contract.md)
- [Representative Portfolio Profile examples](../examples/portfolio-profile-examples.md)
- [Candidate and source-reference design](../design/candidate-source-reference-contract.md)
- [Representative Candidate and source-reference examples](../examples/candidate-source-reference-examples.md)
- [Producer artifact exposure design](../design/producer-artifact-exposure-boundaries.md)
- [Representative producer artifact exposure examples](../examples/producer-artifact-exposure-examples.md)
- [Selection and curation design](../design/selection-curation-records.md)
- [Representative selection and curation examples](../examples/selection-curation-examples.md)
- [Snapshot, export, checksum, and immutability design](../design/snapshot-export-immutability-contracts.md)
- [Representative snapshot and export examples](../examples/snapshot-export-examples.md)
- [Privacy, redaction, and audience-control design](../design/privacy-redaction-audience-controls.md)
- [Representative privacy, redaction, and audience examples](../examples/privacy-redaction-audience-examples.md)
- [Regulated Portfolio and compliance-profile design](../design/regulated-portfolio-compliance-profiles.md)
- [Representative regulated Portfolio and compliance examples](../examples/regulated-portfolio-compliance-examples.md)
- [Foundation research](../research/portfolio-purpose-workflows.md)
- [Repository documentation index](../README.md)

When documents disagree, an Accepted ADR governs the architectural decision. Exact accepted contracts may add detail but must remain consistent with the ADR set.

## Foundation audit disposition

Issue #13 reviewed ADRs 0001 through 0009 against the complete design set, current sibling boundaries, and the representative synthetic Portfolio corpus. All nine decisions were accepted on 2026-08-06. Exact serialization and runtime mechanics remain downstream work constrained by the accepted decisions.

See the [Portfolio foundation audit](../audits/portfolio-foundation-audit.md) and [traceability matrix](../audits/portfolio-foundation-traceability.md).
