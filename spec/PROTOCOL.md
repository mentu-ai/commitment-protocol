# The Commitment Protocol

**Version**: 2.5
**Status**: Stable

---

## Overview

The Commitment Protocol is an accountability ledger for agent work. It defines how observations become obligations, how obligations become work, and how work becomes closure.

The name follows the multi-agent-systems literature on commitments, in which a commitment is an obligation from one party to another that operations create, discharge or cancel (Singh, *An ontology for commitments in multiagent systems*, 1999; Yolum and Singh, *Flexible protocol specification and execution*, 2002). This protocol records such obligations for agent work and requires evidence to close them. Mentu is one implementation.

The protocol is:
- **Append-only, hash-chained** — Nothing edited or deleted. Every entry links to the ledger head it was appended after (with one writer, the line above it).
- **Replay-based** — State is computed, never stored
- **Evidence-required** — Closure requires proof
- **Mechanically trusted** — Trust is computed from observation, not self-reported

---

## The Three Rules

1. **Commitments trace to observations** — Every `commit` references a `capture`
2. **Closure requires evidence** — Every `close` or `approve` references proof
3. **Append-only, hash-chained** — The ledger only grows. Every entry carries the hash of the ledger head it was appended after (with one writer, the line above it).

---

## The Signal

One type. One envelope. Every operation produces an **EpistemicSignal**.

Memory and Commitment are not separate objects. They are `payload.kind` values on the same signal type. A capture with `kind: "observation"` is a memory. A commit with `kind: "commitment"` is a commitment. The signal is the unit.

```json
{
  "id": "mem_a1b2c3d4",
  "op": "capture",
  "ts": "2026-04-02T10:30:00Z",
  "actor": "human:rashid",
  "workspace": "my-project",
  "hash": "e3b0c44298fc1c14...",
  "prevHash": "0000000000000000000000000000000000000000000000000000000000000000",
  "payload": {
    "body": "Customer reported checkout bug",
    "kind": "observation"
  }
}
```

Full schema in [LEDGER.md](./LEDGER.md).

---

## The Nine Operations

### Core

| Operation | Effect |
|-----------|--------|
| `capture` | Record an observation. Creates a signal. |
| `commit` | Create an obligation. Must reference a source signal. |
| `claim` | Take responsibility for a commitment. |
| `release` | Give up responsibility. Returns to `open`. |
| `close` | Resolve with evidence. Direct path. |
| `annotate` | Attach a note to any signal. |

### Review

| Operation | Effect |
|-----------|--------|
| `submit` | Request closure. Enters `in_review`. |
| `approve` | Accept submission. Transitions to `closed`. |
| `reopen` | Reject or dispute. Returns to `claimed` (to `open` if nobody holds the commitment). |

`link`, `dismiss`, and `triage` from v1.0 become annotation kinds — not protocol operations. Use `annotate` with `kind: "link"`, `kind: "dismiss"`, or `kind: "triage"`.

---

## State Machine

### Commitment States

```
┌──────┐  claim  ┌─────────┐  submit  ┌───────────┐  approve  ┌────────┐
│ open │────────▶│ claimed │─────────▶│ in_review │──────────▶│ closed │
└──────┘         └─────────┘          └───────────┘           └────────┘
   ▲               │ │  ▲                   │                     ▲
   │   release     │ │  │      reopen       │                     │
   └───────────────┘ │  └───────────────────┘                     │
                     │            close (direct path)             │
                     └────────────────────────────────────────────┘
```

| State | Meaning |
|-------|---------|
| `open` | No owner, available for claim |
| `claimed` | Has owner, work in progress |
| `in_review` | Submitted, awaiting approval |
| `closed` | Resolved with evidence |

**Direct close**: `claimed` → `closed` still permitted for backwards compatibility.

**Review flow**: `claimed` → `in_review` → `closed` recommended for agent workflows.

**Leases (2.5)**: a claim may carry a lease. When the lease ends, the state does
not change: the commitment stays `claimed`, with a holder whose lease has ended,
until another actor takes it over, the holder renews it, or it is released. A
reader reports the lease and never writes for the holder. See
[LEDGER.md](./LEDGER.md) §Acceptance fields.

---

## Merkle Chain

Every signal carries two hash fields:

| Field | Description |
|-------|-------------|
| `hash` | SHA-256 of this signal's content |
| `prevHash` | The `hash` of the ledger head this signal was appended after |

The genesis signal has `prevHash` of 64 zeros:

```
0000000000000000000000000000000000000000000000000000000000000000
```

Hash computation: SHA-256 of the canonical JSON representation (sorted keys, no whitespace) of the signal with `hash` and `prevHash` set to the empty string (the keys are kept), as specified in [LEDGER.md](./LEDGER.md), which is normative for the algorithm.

A conforming implementation MUST verify the chain on read, by canonical ancestry: a `prevHash` that resolves to no earlier hashed row is a break ([LEDGER.md](./LEDGER.md) §Chain integrity). With one writer, the head is the line above.

---

## Relations

Signals can declare typed relationships to other signals:

| Relation | Meaning |
|----------|---------|
| `cites` | This signal uses another as evidence |
| `extends` | This signal builds on another |
| `contradicts` | This signal disagrees with another |
| `refines` | This signal improves on another |

Relations are append-only. A relation from A to B does not modify B.

---

## Observation Levels

Every signal can declare how it was derived:

| Level | Meaning |
|-------|---------|
| `explicit` | Direct observation or raw fact |
| `deductive` | Follows necessarily from prior signals |
| `inductive` | Follows probably from prior signals |
| `contradiction` | Conflicts with prior signals |

Observation level enables provenance chain traversal — you can ask "show me everything derived from this observation" or "show me all contradictions."

---

## Semantic Context

Optional structured metadata on any signal:

| Field | Type | Description |
|-------|------|-------------|
| `entities` | string[] | Named things (functions, files, concepts) |
| `intent` | string | What this signal is about |
| `domain` | string[] | Classification tags (security, testing, etc.) |

Enables contradiction detection and causal reasoning across the ledger.

---

## Sync Scope

Each signal declares its sync boundary:

| Scope | Meaning |
|-------|---------|
| `local` | Never leaves this machine |
| `anonymous` | Syncs without actor identity |
| `full` | Syncs with full metadata |
| `cloud` | Syncs to remote service |

Default sync scope depends on signal kind. Implementation-defined.

---

## Trust

Signals carry mechanical trust metadata. Trust is computed from observation — exit codes, test results, duration, context utilization — not from self-report.

Three confidence values:

| Value | When Set | Mutable |
|-------|----------|---------|
| `asserted_confidence` | Creation | Never |
| `effective_confidence` | Recomputed | On independent support, contradiction |
| `current_confidence` | Read time | Never stored |

Full trust specification in [TRUST.md](./TRUST.md).

---

## Epistemic Trace

Signals form causal chains:

| Field | Type | Description |
|-------|------|-------------|
| `parent` | string[] | IDs of signals this one derives from |
| `children` | string[] | IDs of signals derived from this one |
| `causalDepth` | integer | How many links deep from raw observation |

The citation gate invariant: signals of kind `finding`, `step_result`, or `learning` MUST have at least one parent. Evidence must cite its source.

---

## The Accountability Airlock

The `in_review` state is the accountability airlock.

**Why it exists:**
- Agents complete work and submit
- Validation runs automatically
- Humans review asynchronously
- Agents don't wait for humans
- Commitments wait in `in_review`

**Tiered review:**

| Tier | Automated | Human | Use Case |
|------|-----------|-------|----------|
| Tier 1 | Full validation | None | Routine work, high trust |
| Tier 2 | Full + async review | Can reopen within window | Medium risk |
| Tier 3 | Full + sync gate | Must approve before close | High risk |

Tier classification is defined in [Genesis Key](./GENESIS.md).

---

## Operation Envelope

Every operation follows this structure:

```json
{
  "id": "op_xxxxxxxx",
  "op": "capture",
  "ts": "2026-04-02T10:30:00Z",
  "actor": "human:rashid",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": { ... }
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `id` | Yes | Unique identifier (`mem_`, `cmt_`, `op_`, `ann_` prefix) |
| `op` | Yes | Operation type |
| `ts` | Yes | ISO 8601 timestamp (UTC) |
| `actor` | Yes | Who performed the operation |
| `workspace` | Yes | Workspace name |
| `hash` | Yes | SHA-256 content hash |
| `prevHash` | Yes | `hash` of the ledger head this signal was appended after |
| `payload` | Yes | Operation-specific data |
| `syncScope` | No | Sync boundary (default: implementation-defined) |
| `semantic` | No | Entities, intent, domain tags |
| `trust` | No | Mechanical trust metadata |
| `trace` | No | Parent/child causal links |
| `relations` | No | Typed relationships to other signals |
| `observationLevel` | No | How this signal was derived |
| `sourceIds` | No | Premise signal IDs for observation |
| `source_key` | No | Idempotency key for deduplication |

---

## Invariants

### Structural
- `commit` payload MUST reference existing signal as source
- `close` payload MUST reference evidence
- `claim` payload MUST reference existing commitment

### State
- Cannot `claim` a closed commitment
- Cannot `claim` a commitment claimed by another actor, unless that holder's
  lease has ended and the claim names the holder's claim in `takes_over` (2.5)
- Cannot `claim` with a `generation` other than the computed one (2.5)
- Cannot `close` without evidence
- Cannot `release` if not owner, except to decline an open commitment
  (`disposition: refused`) or to record that a lease ended (`disposition:
  expired`) (2.5)
- Cannot `submit` if not owner (v2.3)

### References (v2.3)
- An evidence ID with a ledger prefix (`mem_`, `cmt_`, `op_`, `ann_`) names a row
  in this ledger and MUST resolve there (`E_REF_NOT_FOUND`)
- An evidence ID in any other namespace (a CIR signal, a URL, a commit) is
  recorded but not resolved by the ledger; its verification belongs to a
  verifier that can reach it
- A typed reference with `ns: ledger` (2.5) MUST name an earlier row. A writer
  refuses one that names a later row, or the row that carries it, with
  `E_REF_FORWARD`. A replay that meets such a row in a ledger admits it and
  reports the gap `unresolved_refs`: the reference establishes nothing
- A legacy evidence string outside the ledger's prefixes is untyped (2.5): it is
  recorded, and it establishes nothing

### Integrity
- IDs are globally unique within workspace
- Operations are ordered by append sequence, not timestamp
- Ledger is append-only
- Every hashed signal's `prevHash` resolves to the `hash` of an earlier hashed row (canonical ancestry)

### Epistemic
- Signals of kind `finding`, `step_result`, `learning` MUST have `trace.parent` (citation gate K1)
- Trust scores MUST be computed mechanically, never self-reported

See [INVARIANTS.md](./INVARIANTS.md) for the full invariant specification.

---

## State Computation

State is computed by replaying operations. Never stored.

### Replay (2.5)

Replay is a fold over the ledger's rows in append order. Each row either is
**admitted**, and then changes the state as the table says, or is **not
admitted**, and then changes nothing and is reported with the code that a
governed writer would have returned. Two replays of the same ledger at the same
as-of time give the same answer.

Which line of the file is a row, and how a field of another type is read, is said
in [LEDGER.md](./LEDGER.md) §Which line is a row (2.5.4). A line that is no row
changes nothing, and replay reports how many there are.

| Row | Admitted when | Effect |
|-----|---------------|--------|
| `commit` | its `id` is new | the commitment exists, `open`, with no holder |
| `claim` by an actor, no holder | the commitment is `open` | `claimed`; that actor holds it; generation + 1 |
| `claim` by the holder | the commitment is `claimed` or `in_review` | the lease is renewed; same generation |
| `claim` by another actor | the commitment is `claimed`, the holder's lease had ended at this row's `ts`, and `takes_over` names the holder's latest claim | `claimed`; the new actor holds it; generation + 1 |
| `claim` stating a `generation` | it equals the one this row would get | as above; otherwise `E_STALE_GENERATION` |
| `release` by the holder | the commitment is `claimed` or `in_review` | `open`, no holder |
| `release`, `disposition: refused`, by an actor that is not the holder | the commitment is `open` | none: a decline is recorded |
| `release`, `disposition: expired`, by any actor | the commitment is `claimed` and the holder's lease had ended at this row's `ts` | `open`, no holder |
| `annotate`, kind `progress`, by the holder, with `lease_until` | the commitment is `claimed` | the lease is renewed |
| `submit` by the holder | the commitment is `claimed` | `in_review`; its evidence is kept as the submission's |
| `approve` | the commitment is `in_review` | `closed`, on the submission's evidence |
| `reopen` | the commitment is `in_review` or `closed` | `claimed` if it has a holder, else `open` |
| `close` | the commitment is not `closed`, and the row carries evidence (`evidence`, `evidence_refs` or `duplicate_of`) | `closed`, with the row's outcome |

Any other row that names the commitment is not admitted: a claim on a closed
commitment, and any release, submission, approval or close on one
(`E_ALREADY_CLOSED`), a claim on a live holding (`E_ALREADY_CLAIMED`), a release or a submission by someone who does not hold it
(`E_NOT_OWNER`), a close without evidence (`E_MISSING_FIELD`), an approval of a
commitment that is not in review or a reopening of one that is neither in
review nor closed (`E_CONSTRAINT_VIOLATED`), a second
commit under an ID already used (`E_DUPLICATE_ID`). A row that names a commitment
no `commit` row created is reported apart (`E_REF_NOT_FOUND`). Annotations other
than `progress` never change state.

A claim written before leases existed has no lease. Under a `regime` marker that
states `legacy_lease_until`, such a claim written before the marker reads as
leased until that time.

Two clarifications (2.5.2). Actors and identifiers are compared by code point:
two spellings that only render alike (a letter with an accent as one code
point, or as a letter and a combining accent) are two values. And a `ledger`
evidence reference is resolved against the row that carries it: when an
approval closes on a submission's evidence, the submission's references name
rows before the submission, not rows before the approval.

**Output.** For each commitment, replay returns:

```json
{
  "id": "cmt_e5f6g7h8",
  "state": "claimed",
  "holder": "agent:claude",
  "generation": 2,
  "lease_until": "2026-12-07T19:45:00Z",
  "lease": "ended",
  "lease_from_regime": false,
  "outcome": null,
  "evidence_refs": [],
  "attainment": null,
  "inadmissible": [{"id": "op_xxxxxxxx", "op": "claim", "code": "E_ALREADY_CLAIMED"}],
  "declines": [],
  "as_of_head": "815fd202…",
  "as_of_time": "2026-12-07T20:00:00Z",
  "reader_rules": "2.5",
  "gaps": ["unhashed_rows"]
}
```

- `holder` is the actor that holds the commitment, or that held it when it
  closed.
- `lease` is `none`, `live` or `ended`, computed against `as_of_time`, and
  `null` when nobody holds the commitment. `lease_from_regime` is `true` when
  the lease comes from a regime marker's `legacy_lease_until` and not from the
  claim.
- `declines` lists the refusals recorded while the commitment was open, each
  with the row's `id` and the actor (`by`).
  **`as_of_time` is an input to replay.** A reader that does not receive one uses
  the present and says which time it used.
- `as_of_head` is the hash of the last hashed row read.
- `attainment` is computed for a closed commitment and is never written:
  - `unknown`: no typed reference, or a `ledger` reference that does not resolve;
  - `cited`: at least one typed reference, and every `ledger` reference resolves
    to an earlier row;
  - `verified`: cited, and an `outcome` record with `value: established`, by an
    actor other than the one that closed the commitment or last held it, names
    the closure or the commitment. A record that names no actor verifies nothing
    (2.5.4).
- `gaps` is what the answer does not rest on. The list is closed:

| Gap | Meaning |
|-----|---------|
| `unhashed_rows` | The answer rests on at least one row without a hash, whose content cannot be checked |
| `detached_rows` | It rests on a hashed row the chain does not place (LEDGER.md §Verdict and coverage) |
| `inadmissible_rows` | At least one row naming this commitment was not admitted |
| `untyped_refs` | Its evidence includes an untyped reference |
| `unresolved_refs` | Its evidence includes a reference the ledger did not resolve: any namespace but `ledger`, or a `ledger` reference that names no earlier row |
| `no_regime_marker` | The ledger carries no `regime` marker, so the rules applied were the reader's choice |
| `ungoverned` | The ledger never declared a governing key |

`partial_replica`, `unwitnessed_suffix` and `unauthenticated_authority` are
reserved for later versions.

The reference implementation is `tools/replay_state.py`.

### Reader rules (2.5)

These rules are version `2.5`. A ledger records that its writers rely on them
with a `regime` marker (LEDGER.md §Regime, profile and governance markers).

1. A row that is not admitted changes nothing and is reported.
2. A legacy evidence string with a ledger prefix reads as a `ledger` reference.
   Any other legacy string is untyped and establishes nothing.
3. A close without an `outcome` reads as outcome unknown, unless it carries
   `duplicate_of`, which reads as `duplicate`. A release without a `disposition`
   reads as disposition unknown.
4. A claim without a `generation` gets the computed one. A claim without a
   `lease_until` has no lease, unless the governing regime states
   `legacy_lease_until` and the claim precedes that marker.
5. A row without a hash, before the unhashed lane was closed, is read, and every
   answer that rests on it carries the gap `unhashed_rows`. After the lane was
   closed, such a row is not admitted (`E_CHAIN_BROKEN`).
6. Every answer states its `as_of_head`, its `as_of_time`, its `reader_rules`
   and its gaps.

Rule 1 changes computed state where a ledger holds a row that an earlier reader
would have applied. That is why a change of reader rules is declared in the
ledger and never applied in silence.

The v2.3 function, for reference:

```python
def compute_state(ledger, commitment_id):
    state = {"state": "open", "owner": None, "evidence": None}

    for signal in ledger:
        target = signal.payload.get("commitment")
        if target != commitment_id:
            continue

        match signal.op:
            case "claim":
                state["state"] = "claimed"
                state["owner"] = signal.actor
            case "release":
                state["state"] = "open"
                state["owner"] = None
            case "submit":
                state["state"] = "in_review"
                state["submitted_evidence"] = signal.payload.get("evidence")
            case "approve":
                state["state"] = "closed"
                state["evidence"] = state.get("submitted_evidence")
            case "reopen":
                state["state"] = "claimed"
            case "close":
                state["state"] = "closed"
                state["evidence"] = signal.payload.get("evidence")

    return state
```

It applies every row. On a ledger with no row that the table above would refuse,
it and the 2.5 replay agree on state and holder, with two exceptions that the
table states. A `reopen` of a commitment nobody holds returns it to `open`, where
this function says `claimed`. A `claim` by the holder while the commitment is
`in_review` renews the lease and leaves it `in_review`, where this function
says `claimed`.

---

## Projections (v2.2)

State is computed by replaying the ledger. An implementation MAY cache computed
state for performance — but only as a **projection**: stored state that is keyed
by the content hash (or chain-head hash) of the inputs it folds from, and that is
discarded and recomputed on any key mismatch. A projection is never authoritative;
the ledger is. This is how the Sacred Invariant ("no component stores its own
state") coexists with caches: a cache is legal exactly when it cannot go stale
without being detected.

The reference case is step-result reuse. The engine's `StepCache` is a conformant
projection — keyed by `SHA256(prompt + dependency outputs + git tree)`; a changed
input misses and re-runs. **Resume and fork inheritance MUST honor the same
discipline**: a prior step's result is reused only when a freshly recomputed reuse
key matches the key stored on that result (`StepStatus.cacheKey`). A result with a
stale key — or, on a pre-v2.2 ledger, no key at all — is not reused; the step
re-runs. Reusing a completed step *by label alone*, without revalidating its
inputs, is non-conformant (it silently serves stale work when the prompt or tree
has since changed).

---

## Error Codes

| Code | Meaning |
|------|---------|
| `E_INVALID_OP` | Unknown operation type |
| `E_MISSING_FIELD` | Required field absent |
| `E_REF_NOT_FOUND` | Referenced ID does not exist |
| `E_ALREADY_CLOSED` | Commitment already closed |
| `E_NOT_OWNER` | Actor is not current owner |
| `E_ALREADY_CLAIMED` | Commitment claimed by another |
| `E_DUPLICATE_ID` | ID already exists |
| `E_PERMISSION_DENIED` | Genesis Key forbids operation |
| `E_CONSTRAINT_VIOLATED` | Constraint not satisfied |
| `E_CHAIN_BROKEN` | Merkle chain integrity violation |
| `E_CITATION_REQUIRED` | Signal kind requires trace.parent |
| `E_REF_FORWARD` | A `ledger` evidence reference names a later row, or the row that carries it (2.5) |
| `E_STALE_GENERATION` | A claim states a generation other than the computed one, or takes over a claim that is not the holder's latest (2.5) |
| `E_VERIFIER_NOT_INDEPENDENT` | On a governed ledger, an `outcome` record written by the actor that closed or held the commitment (2.5) |
| `E_CRITERIA_MISMATCH` | On a governed ledger, an acceptance that names criteria other than those pinned at commit (2.5) |
| `E_REPLAY_DIVERGED` | Strict replay found a recorded call that no longer reproduces (missing/mutated response blob) — pinned to the first divergent call |

---

## Backward Compatibility

v1.0 ledgers are valid v2.0 ledgers. Missing fields default to null:

| v2.0 Field | Default when absent |
|------------|---------------------|
| `hash` | Implementation must compute on import |
| `prevHash` | Implementation must reconstruct chain |
| `workspace` | `"default"` |
| `syncScope` | `"local"` |
| `semantic` | `null` |
| `trust` | `null` |
| `trace` | `null` |
| `relations` | `[]` |
| `observationLevel` | `null` |
| `sourceIds` | `[]` |

v1.0 operations `link`, `dismiss`, `triage` are accepted as `annotate` with the corresponding `kind`.

---

## Conformance

A conforming v2.0 implementation MUST:

1. Store the ledger as append-only JSON Lines, at a location the implementation documents (Mentu uses `.mentu/ledger.jsonl`)
2. Implement all nine operations
3. Enforce all structural, state, and integrity invariants
4. Compute state by replay
5. Maintain Merkle chain integrity
6. Return specified error codes
7. Enforce citation gate (K1) on applicable signal kinds

A conforming v2.2 implementation additionally MUST:

8. Verify the chain by **canonical ancestry**, not line adjacency (§Merkle
   Integrity): a break is a missing ancestor; forks and the genesis/import anchor
   are not breaks; unhashed rows are the out-of-chain lane (fatal only after a
   `lane_cutover` marker)
9. Record injected inputs as events before consumption (**Invariant 6**) —
   `steer_message` for mid-run steering
10. Treat cached state as a **projection** — content-keyed, discarded on mismatch
    (§Projections); never reuse a step result by label without revalidating its key

A conforming v2.2 implementation MUST, **where it implements an execution plane**:

11. Record in-process model/tool calls as content-addressed `model_call` /
    `tool_call` events (§Execution Lane), within the documented in-process
    coverage boundary
12. Support strict run replay, reporting the first divergent call as
    `E_REPLAY_DIVERGED` (§Conformance / Run replay)
13. Anchor fork lineage in the chain via a `fork` signal carrying
    `prefix_head_hash` (§Fork Lineage)

An implementation without an execution plane (commitment-only) remains conformant
without items 11–13.

A conforming 2.5 implementation additionally MUST:

14. Preserve every field of a row it reads, including fields it does not know,
    and never fill an absent optional field with a default
15. Read typed evidence references, resolve `ledger` references backwards only
    (a writer refuses a forward one with `E_REF_FORWARD`; a replay reports it as
    unresolved), and read an untyped legacy string as establishing nothing
16. Compute a claim's generation by replay, and refuse a takeover of a holding
    whose lease has not ended
17. Compute state by the replay of §Replay: a row that is not admitted changes
    nothing and is reported
18. Return state with `as_of_head`, `as_of_time`, `reader_rules` and `gaps`, and
    never a bare state
19. Write a `regime` marker when it starts relying on reader rules that differ
    from those the ledger's earlier rows were written under

A conforming 2.5 implementation SHOULD record the operations it refuses
(`op_refused`) when the ledger is governed.

A conforming implementation SHOULD:
1. Compute mechanical trust scores
2. Support semantic context and relations
3. Support sync scope configuration

Two implementations are compatible if:
- Given identical ledger and as-of time, they compute identical state
- Given identical operation, they produce identical validation result
- Given identical signal content, they compute identical hash

### Run replay (v2.2)

Truth-by-replay extends to the execution plane. Given a run's recorded call lane
(§Execution Lane in [LEDGER.md](./LEDGER.md)) and its content-addressed response
store, a conforming implementation reproduces identical projections; **strict
replay** recomputes each response blob's digest against the recorded
`response_digest` and reports the **first** divergent call (a missing or mutated
blob) as `E_REPLAY_DIVERGED`. Where the run's manifest is chain-anchored (a
`call_lane` signal carrying `manifest_sha256`), strict replay also verifies the
manifest against the anchor — a mutated or missing manifest is likewise
`E_REPLAY_DIVERGED`.

This is a property of re-projecting an *already recorded* run — never a claim
that running an agent is reproducible. A model call is not a deterministic
function of its inputs; determinism is achieved by *recording* the response and
serving it on replay, not by assuming re-execution yields the same bytes. A green
strict replay is therefore a proof about the recording's integrity, and is the
mechanism that polices otherwise-unenforced determinism (a call whose input
embedded wall-clock time or a fresh UUID fails strict replay, named at the first
divergent call). Recording coverage is bounded by the in-process boundary
(§Execution Lane): calls made by a delegated child agent process are outside the
recorded lane and thus outside replay.

---

## The Sacred Invariant

Every module follows one rule:

**Read ledger, write ops.**

No component stores its own state *authoritatively*. State is always computed by
replaying the ledger. Caches are permitted only as **projections** — content-keyed,
discard-on-mismatch — never as a source of truth. See §Projections.

---

*Nine operations. One signal type. Three rules.*
