# Orca WebUI Constitution

## Core Principles

### I. Data Preservation (NON-NEGOTIABLE)
Persisted user data MUST survive ordinary restarts, upgrades, migrations, and
recoverable failures. The application MUST preserve data integrity when writes fail,
are interrupted, or are retried. Data deletion or replacement MUST require an explicit,
authorized action. Known risks of irreversible data loss MUST be addressed before release.

### II. Reliable Operation
Supported user workflows MUST produce the specified results in normal operation and
handle expected failures predictably. The application MUST report failures clearly and
leave data in a consistent, recoverable state. A successful operation MUST be reported
only after its promised effect has been achieved.

### III. Simplicity for Users
Core workflows MUST be easy to understand and complete, with clear feedback on their
outcomes. Features and configuration choices MUST serve an identified user need.
Routine operations SHOULD require as few steps and decisions as their purpose allows.

### IV. Proportionate Architecture
The architecture MUST use the simplest design sufficient to meet current functional,
reliability, and maintenance needs. New abstractions, dependencies, layers, and
infrastructure MUST have a concrete justification in those needs. Architectural changes
MUST deliver a practical benefit commensurate with their cost and risk.

### V. Pragmatic Code Quality
Code MUST be understandable, correct for supported scenarios, and maintainable enough
for foreseeable changes. Refactoring and quality improvements MUST have a clear purpose,
such as correcting a defect, reducing a relevant risk, or enabling required functionality.
Verification effort MUST be proportionate to the impact and risk of the change.

## Data and Operational Requirements

- Changes to storage formats or schemas MUST preserve existing user data. Changes that
  risk data loss MUST include a verified recovery or rollback procedure before release.
- The application MUST provide a practical means of recovering user data from reasonably
  foreseeable failures, with recovery procedures verified according to the risk involved.
- Updates and configuration changes MUST preserve supported workflows and user data.

## Development and Review

- Specifications and implementation plans MUST identify relevant user workflows and
  risks to stored data and reliable operation.
- Changes MUST be verified against their acceptance criteria. Checks for data-affecting
  changes MUST cover preservation of existing data and relevant failure or recovery paths.
- Reviews MUST assess correctness, reliability, simplicity, and the justification for
  any added complexity. Testing and review effort MUST focus on the risks of the change.

## Governance

This constitution governs specifications, implementation plans, development, and review
for Orca WebUI. Proposed amendments MUST document their rationale and impact on existing
requirements and receive project owner approval before adoption.

Versions follow semantic versioning. MAJOR denotes incompatible governance changes,
MINOR denotes new or materially expanded principles, and PATCH denotes clarifications
without substantive changes. Each amendment MUST update the version and amendment date.

Reviews MUST check compliance with these principles. Any necessary exception MUST be
documented with its justification, risks, and mitigation before approval. Protection of
user data remains a mandatory requirement.

**Version**: 1.0.0 | **Ratified**: 2026-12-23 | **Last Amended**: 2026-12-23
