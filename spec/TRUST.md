# Trust Computation

**Version**: 2.5
**Status**: Stable

---

## The Principle

Trust is computed, never self-reported.

An agent cannot declare its own confidence. A signal cannot assert its own trustworthiness. Trust is the ledger's judgment, based on mechanical observation of what actually happened.

---

## Three Confidence Values

| Value | When Set | Mutable | Description |
|-------|----------|---------|-------------|
| `asserted_confidence` | Creation | Never | What the mechanical model computed at insertion time. Frozen. |
| `effective_confidence` | Recomputed | On independent support, contradiction | Current trust accounting for independent support and contradiction (2.5). |
| `current_confidence` | Read time | Never stored | Effective confidence × temporal decay. |

`asserted_confidence` is a fact about creation. `effective_confidence` is a fact about the graph. `current_confidence` is a fact about now.

---

## The Seven-Weight Model

Asserted confidence is computed from seven mechanical observations:

| Weight | Component | Measures |
|--------|-----------|----------|
| 0.20 | `exit_code` | Process exited 0 |
| 0.20 | `test_pass_rate` | Tests passed / tests run |
| 0.20 | `context_utilization` | 1.0 − tokens_used / context_window |
| 0.15 | `loop_complete` | Completion keyword detected |
| 0.10 | `duration_reasonable` | Within timeout, not instant |
| 0.10 | `no_errors` | Exit 0 AND loop complete |
| 0.05 | `evidence_depth` | Causal depth from parent signals |

Each component produces a value between 0.0 and 1.0. The asserted confidence is:

```
asserted_confidence = Σ (weight_i × component_i)
```

Components are binary or continuous:
- **Binary**: `exit_code` (0 or 1), `loop_complete` (0 or 1), `no_errors` (0 or 1)
- **Continuous**: `test_pass_rate` (0.0–1.0), `context_utilization` (0.0–1.0), `duration_reasonable` (0.0–1.0), `evidence_depth` (normalized 0.0–1.0)

**Weights are configurable.** A workspace's Genesis Key can override the default weights. The seven components are fixed. The weights are not.

---

## Temporal Decay

Evidence fades. Recent evidence weighs more than old evidence.

```
current_confidence = effective_confidence × 2^(−age_days / half_life_days)
```

Default `half_life_days`: 90. Configurable per signal via `trust.decayHalfLifeDays`.

| Age | Decay Factor (90-day half-life) |
|-----|------|
| 0 days | 1.000 |
| 30 days | 0.794 |
| 90 days | 0.500 |
| 180 days | 0.250 |
| 365 days | 0.059 |

Decay is applied at read time. Stored values do not change.

---

## Effective Confidence

Effective confidence starts at asserted confidence and changes as the graph evolves:

### Lineage (2.5)

A signal's **lineage edges** are the IDs in its `trace.parent` and the targets
of its relations of type `cites`, `extends` and `refines`. A `contradicts`
relation is not a lineage edge, and no other field is one: `trace.children`,
`payload.source`, `payload.refs` and `sourceIds` are not followed.

A signal's **lineage roots** are the signals without lineage edges that its
lineage edges lead back to. A signal with no lineage edge is its own root. An
ID that does not resolve to a signal in the ledger is its own root: an external
source. The walk visits each signal once, so it ends even on a cycle (which
needs an edge that names its own signal or one appended later). A cycle that
reaches no root contributes none.

### Citation (2.5)

Signal B **cites** signal A when one of B's lineage edges names A. A citation
records that B depends on A. That measures use, not support, and by itself a
citation never changes A's effective confidence. An implementation MAY report
the number of signals that cite A (`cited_by`) as a measure of use, and MUST
NOT fold it into effective confidence. Use and support are different facts.

### Contradiction

When signal C contradicts signal A, A's effective confidence decreases. Being contradicted is evidence of doubt.

### Independent Support (2.5)

A signal B that cites A brings to A only the roots of B that are not roots of
A. A's **support** is the union of what every citer brings:

```
new_roots(B, A) = roots(B) \ roots(A)
support(A)      = ∪ new_roots(B, A)   for every B that cites A
```

What citations contribute to A's effective confidence depends only on the
number of distinct roots in A's support, and never decreases as that number
grows. A signal that only restates A brings nothing, and neither do ten copies
of it. Any number of signals derived from the same independent root count once.
This replaces reinforcement, which counted citations and never said what made
them independent. The function from the number of roots to confidence is not
fixed here; these properties are.

Distinct roots are independence as the ledger records it. The rule removes
duplication by derivation, not by fabrication: ten captures of one event, or
ten external IDs that name one source, are still ten roots.

### Cascade

Trust changes propagate. If A's effective confidence drops due to contradiction, every signal that cites A re-evaluates. This is not a loop — it is a directed acyclic traversal of the citation graph.

---

## Trust Events

Every confidence change is an explainable event:

| Event Type | Trigger | Direction |
|------------|---------|-----------|
| `support_added` | A signal that cites A brings a root not yet in A's support (2.5) | A ↑ |
| `contradiction_detected` | Signal C contradicts signal A | A ↓ |
| `decay_applied` | Time passes | A ↓ |

Each event records: signal ID, event type, old confidence, new confidence, cause signal ID, reason, timestamp. For `support_added` the cause is the citing signal, and the reason names the roots it brought.

**Reading earlier records.** Before 2.5 a citation raised the cited signal's
effective confidence by itself (`citation_added`), and further citations raised
it again (`reinforcement_update`). Trust events written under v2.3 or earlier
may therefore record increases from citation alone. Records are append-only, so
readers do not rewrite them: they recompute effective confidence under this
rule, and the earlier events stay as written.

---

## Verification Levels

| Level | Meaning |
|-------|---------|
| `unverified` | Not verified. From the trust computer: a check the run reported failed, named in `chain` (`exit_code:1`, `tests:fail`). As a default: no trust was computed |
| `partially_verified` | No check failed, but one the run expects was not established — for example, no test report (v2.3) |
| `machine_verified` | Passed automated checks. From the trust computer: exit status 0, completion detected, and a passing test report |
| `human_verified` | Explicitly reviewed by a human actor |

**Per-check components (v2.3).** A label summarizes; `chain` carries each check
as passed, failed or absent. Tests are `tests:pass`, `tests:fail` or
`tests:no_evidence`. A failed check and a missing one are different facts, and
the trust computer MUST NOT give them the same label: a run whose tests failed is
`unverified`, a run with no test report is at most `partially_verified`, and only
a passing test report can yield `machine_verified`. A successful build is not
test evidence.

**Reading earlier records.** Before v2.3 the reference engine wrote
`tests:inferred_from_build` for a run with no test report and still labelled it
`machine_verified`. Records are append-only, so readers map instead of
rewriting: a `machine_verified` record whose chain contains
`tests:inferred_from_build` reads as `partially_verified`.

Verification level is set at creation and can only increase — `unverified` → `partially_verified` → `machine_verified` → `human_verified`. It never decreases.

---

## Trust in the Signal

Trust metadata lives in the signal's `trust` field:

```json
{
  "trust": {
    "confidence": 0.85,
    "verification": "machine_verified",
    "chain": ["exit_code:1.0", "test_pass_rate:0.95", "context_utilization:0.72", "loop_complete:1.0", "duration_reasonable:0.80", "no_errors:1.0", "evidence_depth:0.40"],
    "decayHalfLifeDays": 90
  }
}
```

The `chain` array is the explainability trail — exactly which checks produced the score.

---

## Conformance

A conforming implementation that supports trust MUST:

1. Compute asserted confidence mechanically, never accept self-reported values
2. Freeze asserted confidence at creation — never update it
3. Apply temporal decay at read time, not at write time
4. Record trust events for every effective confidence change
5. Propagate trust changes through the citation graph
6. Treat `trace.parent` entries and `cites`, `extends` and `refines` relations as lineage edges, and nothing else (2.5), reading a relation's target from `targetId` or, when that is absent, from `target` (2.5.1)
7. Count support by distinct lineage roots, so that any number of signals derived from one root count once (2.5)
8. Never raise effective confidence from a citation alone, and never fold a citation count into it (2.5)

A conforming implementation MAY:
1. Override default weights via Genesis Key
2. Define additional components beyond the seven defaults
3. Implement custom decay functions
4. Report a citation count (`cited_by`) as a measure of use (2.5)

---

*Trust is earned by observation. Not claimed by assertion.*
