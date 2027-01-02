# Architectural Decision Records

Short, dated records of significant design decisions, each in the form
**context → decision → consequences**. ADRs are numbered sequentially and are
immutable once accepted; if a decision is later reversed or superseded, add a
new ADR that points at the old one rather than editing history.

[`ER-spec.md`](../ER-spec.md) remains the **living design spec** — the full
EventScript → Python mapping, the property vocabulary, the device model, and the
examples. ADRs hold the *why* behind individual decisions; the spec holds the
*what*. They cross-reference each other.

## Index

| # | Title | Status |
|---|-------|--------|
| [0001](0001-compile-eventscript-to-python.md) | Compile EventScript to Python (asyncio), not a CSP VM | Accepted |
| [0002](0002-deployment-portability.md) | Deployment portability: standalone, add-on, in-process integration | Accepted |
| [0003](0003-binding-model.md) | Binding model: `defvars` paths and raw `entity_id`s | Accepted |
| [0004](0004-lenient-value-semantics.md) | Lenient value semantics (coercion) | Accepted |
| [0005](0005-runtime-owned-scheduler.md) | Runtime-owned scheduler + virtual clock | Accepted |
| [0006](0006-rule-modifiers-deferred.md) | Rule modifiers deferred out of the MVP | Accepted |
| [0007](0007-declarative-test-scenarios.md) | Declarative offline test scenarios | Accepted |
| [0008](0008-versioned-guidance-refresh.md) | Versioned, non-destructive project-guidance refresh | Accepted |

Two trivial §9 items don't warrant dedicated ADRs: the **package name**
(`eventrunner`) and the **one-codegen-two-entry-points** compile target (already part
of [0001](0001-compile-eventscript-to-python.md)).

## Adding an ADR

1. Copy the template below into `NNNN-slug.md` (next sequential number).
2. Fill in Context / Decision / Consequences; set `Status: Proposed`.
3. Change `Status` to `Accepted` once agreed, and add a row to the index above.

### Template

```markdown
# NNNN. Title

Status: Proposed
Date: YYYY-MM-DD

## Context

## Decision

## Consequences
```
