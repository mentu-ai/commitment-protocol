# Ledger Format

**Version**: 2.5

---

## Overview

The ledger is an append-only, hash-chained sequence of signals stored in JSON Lines format.

**Location**: documented by the implementation (Mentu uses `.mentu/ledger.jsonl`)

---

## JSON Lines Format

Each line is a complete JSON object representing one EpistemicSignal.

```jsonl
{"id":"mem_a1b2c3d4","op":"capture","ts":"2026-04-02T10:30:00Z","actor":"human:rashid","workspace":"my-project","hash":"a7f3...","prevHash":"0000...0000","payload":{"body":"Customer reported bug","kind":"observation"}}
{"id":"cmt_e5f6g7h8","op":"commit","ts":"2026-04-02T10:31:00Z","actor":"human:rashid","workspace":"my-project","hash":"b8e4...","prevHash":"a7f3...","payload":{"body":"Fix the bug","kind":"commitment","source":"mem_a1b2c3d4"}}
```

---

### Which line is a row (2.5.4)

Two readers that take different lines for rows compute different states and
different verdicts from one file. This section says which line is a row. It
changes no hash.

**Lines.** The file is UTF-8 without a byte order mark. A line ends at a line
feed (U+000A), and the end of the file ends the last line. White space is
JSON's: space, tab, carriage return and line feed. So a file whose lines end in
CR LF is read like one whose lines end in LF, and a carriage return alone ends
no line. A line of white space only is blank: it is not a row, and it is not
counted.

**A row** is a line that holds one JSON object
([RFC 8259](https://www.rfc-editor.org/rfc/rfc8259)), with nothing around it but
white space, and that meets these conditions. They follow I-JSON
([RFC 7493](https://www.rfc-editor.org/rfc/rfc7493)), the part of JSON that
every reader reads the same.

1. The line is valid UTF-8 and does not begin with a byte order mark.
2. No object in it, at any depth, has two members with one name. Names are
   compared by code point, after their escapes are read: `"id"` and
   `"\u0069d"` are one name.
3. No string in it, and no name, holds a surrogate without its pair
   (`"\ud800"`).
4. Every number in it, read as an IEEE 754 double, is finite. A line with
   `1e999` is no row. (`NaN` and `Infinity` are not JSON at all.)
5. Its arrays and objects nest at most 512 levels deep. The row itself is the
   first level.

An integer beyond 2^53 − 1 does not stop a line from being a row. The content
hash keeps all its digits, but many readers lose the last ones, so a writer
SHOULD write such a value as a string.

**Any other line is no row.** A reader MUST NOT repair it or read a part of it.
It changes no state and nothing can name it. If it carries a `hash`, that is no
hash of the chain, and a later row whose `prevHash` names it has a missing
ancestor. A reader MUST report how many such lines the file holds. A verifier
reads such a line against the unhashed lane as it reads a row without a hash
(§Chain integrity): before the lane was closed it is reported and is not fatal;
after the lane was closed it is a chain violation.

A writer MUST write only rows. When it appends to a file whose last line has no
line feed, it ends that line first; otherwise two rows become one line that is
no row.

**A field of another type.** The tables below give each field a type. A reader
reads a field whose value is `null`, or is of another type, as it reads a field
that is absent, and converts nothing: `"hash": 7` is no hash, and
`"actor": ["human:ana"]` names nobody. An empty `hash`, an empty `prevHash` and
an empty ID are absent too. Of an array only this is asked: that it is one. Its
items are read where they are used, and an item of another type is passed over.
Five fields need a sentence of their own:

- `payload.evidence` is a string and `trace.parent` is an array of strings, and
  a reader reads either field in both forms: one string is read as an array that
  holds it. At least one implementation has always written `payload.evidence` as
  an array.
- An item of `payload.evidence_refs` is a reference when it is an object whose
  `ns` is a string and whose `id` is a string that is not empty. An array that
  holds no reference is no evidence.
- A `claim` whose `generation` is present, is not `null` and is not the expected
  number is not admitted (`E_STALE_GENERATION`). `2` and `2.0` are the same
  number; `"2"` and `true` are no number.
- `closes_unhashed_lane` closes the lane when it is `true`, and on no other
  value.

[tests/row_vectors.json](../tests/row_vectors.json) holds lines of each kind,
each with the answer, and for a row its content hash.

---

## Signal Schema

### Identity

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `id` | Yes | string | Unique identifier (`mem_`, `cmt_`, `op_`, `ann_` prefix + 8 hex chars) |
| `op` | Yes | string | Operation: `capture`, `commit`, `claim`, `release`, `close`, `submit`, `approve`, `reopen`, `annotate` |
| `ts` | Yes | string | ISO 8601 timestamp in UTC |
| `actor` | Yes | string | Who performed the operation |
| `workspace` | Yes | string | Workspace name |

### Merkle Chain

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `hash` | Yes | string | SHA-256 content hash of this signal |
| `prevHash` | Yes | string | `hash` of the ledger head this signal was appended after. Genesis: 64 zeros. |

### Sync

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `syncScope` | No | string | `local`, `anonymous`, `full`, `cloud`. Default: implementation-defined. |

### Payload

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `payload.body` | Yes | string | Content: observation, obligation, evidence, annotation |
| `payload.kind` | No | string | Signal kind: `observation`, `commitment`, `evidence`, `step_result`, `finding`, `learning`, `event`, `claim`, `submission`, `approval`, `verdict`, `reopen`, `session_anchor`, `lane_cutover` (v2.2 chain markers), `steer_message` (v2.2 Invariant 6), `model_call`, `tool_call`, `call_lane` (v2.2 execution lane), `fork` (v2.2 fork lineage), `progress`, `outcome`, `regime`, `profile`, `governance`, `op_refused` (2.5, §Acceptance fields and §Regime, profile and governance markers) |
| `payload.source` | Conditional | string | Source signal ID. Required for `commit`. |
| `payload.commitment` | Conditional | string | Commitment ID. Required for `claim`, `release`, `submit`, `approve`, `close`, `reopen`. |
| `payload.evidence` | Conditional | string | Evidence signal ID. Required for `close` and `submit`, unless `evidence_refs` (or, on `close`, `duplicate_of`) is present (2.5). |
| `payload.summary` | No | string | Summary text for `submit`. |
| `payload.reason` | No | string | Reason for `release`, `reopen`. |
| `payload.comment` | No | string | Comment for `approve`. |
| `payload.target` | Conditional | string | Target signal ID. Required for an `annotate` that is about one row. An annotation about the ledger itself, or about no row of it (`session_anchor`, `lane_cutover`, `regime`, `profile`, `governance`, `call_lane`, `fork`, `op_refused`), may omit it (2.5.2). |
| `payload.tags` | No | string[] | Labels for filtering. |
| `payload.refs` | No | string[] | Related signal IDs. |
| `payload.meta` | No | object | Arbitrary metadata. |
| `payload.duplicate_of` | No | string | Commitment ID for duplicate closure. |
| `payload.evidence_refs` | No | object[] | Typed evidence references (2.5). On `close`, `submit`, `approve` and on `annotate` of kind `progress` or `outcome`. |
| `payload.outcome` | No | string | On `close` (2.5): `fulfilled`, `not_fulfilled`, `withdrawn`, `superseded`, `duplicate`. |
| `payload.disposition` | No | string | On `release` (2.5): `relinquished`, `blocked`, `refused`, `expired`, `interrupted`. |
| `payload.party` | No | string | On `release` with `disposition: blocked` (2.5): who or what blocks. |
| `payload.generation` | No | integer | On `claim` (2.5): which holding of the commitment this is. |
| `payload.lease_until` | No | string | On `claim` and on `annotate` of kind `progress` (2.5): when the holder's lease ends. |
| `payload.takes_over` | No | string | On `claim` (2.5): the ID of the claim whose ended lease this claim takes over. |
| `payload.work_ref` | No | object | On `commit` (2.5): `{authority, kind, id}`, the piece of work in the system that owns it. |
| `payload.acceptor` | No | string | On `commit` (2.5): who is expected to accept the result. |
| `payload.criteria` | No | object | On `commit` (2.5): `{version, digest, ref}`, the acceptance criteria as pinned at commit. |
| `payload.plan` | No | object | On `commit` (2.5): how fulfilment would be observed. |
| `payload.value` | No | string | On `annotate` of kind `outcome` (2.5): `established`, `refuted`, `unknown`. |
| `payload.checked` | No | string | On `annotate` of kind `outcome` (2.5): `form` or `content`. |
| `payload.regime`, `payload.profile`, `payload.governance`, `payload.refused` | No | object | The body of the marker of the same kind (2.5). |

Every field marked 2.5 is optional. **An absent field means "not stated".** A
reader treats it as unknown and never fills in a default.

No key inside a signal, at any depth, may be named `hash` or `prevHash` other
than the two envelope fields. Implementations that verify a row from its raw
bytes blank every string value under those two names, so a nested key with
either name would make them reject a sound ledger. A content digest inside a
payload is written under `digest`.

This binds rows written under 2.5 (2.5.2). A row written before 2.5 that holds
such a key, for example inside `payload.meta`, stays valid as it is and is not
rewritten: renaming the key would change the row's content hash.

### Semantic Context

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `semantic.entities` | No | string[] | Named things: function names, file paths, concepts |
| `semantic.intent` | No | string | What this signal is about: `fix_bug`, `implement_feature`, `verify_build` |
| `semantic.domain` | No | string[] | Domain tags: `security`, `testing`, `performance` |

### Trust Metadata

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `trust.confidence` | No | number | Asserted confidence (0.0–1.0). Frozen at creation. |
| `trust.verification` | No | string | `unverified`, `partially_verified`, `machine_verified`, `human_verified` (defined in [TRUST.md](./TRUST.md)) |
| `trust.chain` | No | string[] | Mechanical checks that produced the confidence score |
| `trust.decayHalfLifeDays` | No | integer | Decay half-life in days |

See [TRUST.md](./TRUST.md) for the trust computation model.

### Epistemic Trace

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `trace.parent` | No | string[] | IDs of signals this one derives from |
| `trace.children` | No | string[] | IDs of signals derived from this one (updated by later signals) |
| `trace.causalDepth` | No | integer | How many causal links from raw observation. Default: 0. |

### Relations

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `relations` | No | array | Typed relationships to other signals |
| `relations[].type` | Yes | string | `cites`, `extends`, `contradicts`, `refines` |
| `relations[].targetId` | Yes | string | Target signal ID |

**A relation's target under either name (2.5.1).** A reader MUST read a relation's
target from `targetId` and, when that is absent, from `target`. A new writer
writes `targetId`. A writer that has written `target` may go on writing it: the
name is inside the content hash of the rows it wrote, so those rows cannot be
renamed, and a ledger that mixed both names without saying so would be harder
to read than one that keeps one. When such a writer changes to `targetId`, it
SHOULD say so with a `regime` marker (§Regime, profile and governance markers).
A reader preserves whichever name a row carries.

### Observation Level

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `observationLevel` | No | string | `explicit`, `deductive`, `inductive`, `contradiction` |
| `sourceIds` | No | string[] | Premise signal IDs for this observation |

---

## Execution Lane (v2.2)

Extends truth-by-replay from the commitment plane to the execution plane:
individual model and tool calls become content-addressed events, so lineage
reaches the specific call that produced an artifact, not just the step.

Two payload kinds record a completed call:

| Kind | Meaning |
|------|---------|
| `model_call` | One completed model request/response. |
| `tool_call` | One completed tool request/response. |

Each carries, in `payload.body` and `semantic.entities`:

| Field | Meaning |
|-------|---------|
| `request_hash` | SHA-256 over the **canonical** request — sorted-key, compact JSON of `{model, system, messages, tool_definitions, output_schema}` (models) or `{tool, arguments}` (tools). Same canonicalization as the signal content hash. This is the blob key. |
| `response_digest` | SHA-256 of the stored response body. Lets strict replay detect a mutated blob. |
| `model` / `tool` | The callee. |
| `run_id` / `step` | The run and step the call belongs to (the CIR `run_id` column + step label). |
| `cost` | Optional cost estimate. |

**Storage is dual-lane.** Response bodies live OUT of the chain, content-addressed
at `.mentu/cache/model-responses/<request_hash>.json` (workspace-relative), and
the run's calls are listed in an append-only per-run **manifest** co-located with
the blobs. Only digests and hashes enter signals, so the tamper-evident ledger
anchors the lane without absorbing its volume. Bodies are size-capped (2 MB
default, truncated with a marker; the digest is over what is stored). Per-run
aggregation is a CIR query on `(run_id, step)` — an implementation MAY also
denormalize the per-step list of `request_hash` values onto the step's
`step_result` signal.

**The chain anchors the lane.** At the sequence-end boundary, a run that recorded
calls appends a `call_lane` annotation (`payload.kind: "call_lane"`) carrying
`manifest_sha256` — the digest of the run's manifest — into the merkle chain.
The manifest and blobs are out-of-chain files; the anchor is what makes them
tamper-evident: strict replay recomputes the manifest digest against the anchored
one and reports a mismatch as `E_REPLAY_DIVERGED`.

**Retention.** Blobs and manifests are prunable by age like any cache; wiring
their pruning into the vacuum cadence (`cir-vacuum-cycle`) is a named follow-up.
Pruning removes replayability for the affected runs but never touches chain
integrity — anchors remain valid history.

**Coverage boundary (honest).** A conforming implementation records the calls it
makes **in-process**. Where a step delegates to a child agent *process* (e.g. a
CLI backend), that child's own model/tool calls are outside the recorder's view;
recording MUST NOT attempt to intercept child-process traffic, and the boundary
MUST be documented. In this engine's v2.2, the recorded in-process calls are the
semantic gate and the completion verifier; the delegated agent step's internal
calls are out of lane. Default on; opt out with `MENTU_NO_CALL_LANE=1`.

---

## Fork Lineage (v2.2)

When a run is forked from another at a chosen step, the lineage is anchored in
the chain by a `fork` annotation (`payload.kind: "fork"`), not merely in mutable
run metadata. It records, in `payload.body` and `semantic.entities`:

| Field | Meaning |
|-------|---------|
| `parent_run_id` | The run this one branched from. |
| `fork_at_step` | The step index the fork branched at. |
| `prefix_head_hash` | The chain head hash at fork creation — the exact ledger state the fork inherited. |

Because `prefix_head_hash` is a hash of the shared chain, fork lineage is
cryptographically verifiable rather than assertable metadata that can drift out
of sync. A reader confirms a fork's claimed ancestry by checking that
`prefix_head_hash` names a real earlier row on the chain.

---

## Operation Schemas

### capture

Creates a signal from observation.

```json
{
  "id": "mem_a1b2c3d4",
  "op": "capture",
  "ts": "2026-04-02T10:30:00Z",
  "actor": "human:rashid",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": {
    "body": "Customer reported checkout bug",
    "kind": "observation"
  }
}
```

### commit

Creates a commitment from a source signal.

```json
{
  "id": "cmt_e5f6g7h8",
  "op": "commit",
  "ts": "2026-04-02T10:31:00Z",
  "actor": "human:rashid",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": {
    "body": "Fix checkout bug",
    "kind": "commitment",
    "source": "mem_a1b2c3d4",
    "tags": ["bug", "checkout"]
  }
}
```

### claim

Takes responsibility for a commitment.

```json
{
  "id": "op_i9j0k1l2",
  "op": "claim",
  "ts": "2026-04-02T10:32:00Z",
  "actor": "agent:claude",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": {
    "body": "Claiming checkout bug fix",
    "kind": "claim",
    "commitment": "cmt_e5f6g7h8"
  }
}
```

### release

Gives up responsibility.

```json
{
  "id": "op_xxxxxxxx",
  "op": "release",
  "ts": "2026-04-02T11:00:00Z",
  "actor": "agent:claude",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": {
    "body": "Blocked on external dependency",
    "kind": "release",
    "commitment": "cmt_e5f6g7h8",
    "reason": "Blocked on external dependency"
  }
}
```

### close

Resolves with evidence (direct path).

```json
{
  "id": "op_xxxxxxxx",
  "op": "close",
  "ts": "2026-04-02T12:00:00Z",
  "actor": "agent:claude",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": {
    "body": "Closing with evidence",
    "kind": "verdict",
    "commitment": "cmt_e5f6g7h8",
    "evidence": "mem_xyz789"
  }
}
```

### submit

Requests closure, enters review.

```json
{
  "id": "op_xxxxxxxx",
  "op": "submit",
  "ts": "2026-04-02T12:00:00Z",
  "actor": "agent:claude",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": {
    "body": "Fixed null check in payment.ts:42",
    "kind": "submission",
    "commitment": "cmt_e5f6g7h8",
    "evidence": "mem_xyz789",
    "summary": "Fixed checkout bug"
  }
}
```

### approve

Accepts submission.

```json
{
  "id": "op_xxxxxxxx",
  "op": "approve",
  "ts": "2026-04-02T13:00:00Z",
  "actor": "human:rashid",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": {
    "body": "Verified fix works",
    "kind": "approval",
    "commitment": "cmt_e5f6g7h8",
    "comment": "Verified fix works"
  }
}
```

### reopen

Rejects submission or disputes closure.

```json
{
  "id": "op_xxxxxxxx",
  "op": "reopen",
  "ts": "2026-04-02T13:00:00Z",
  "actor": "human:rashid",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": {
    "body": "Edge case not handled",
    "kind": "reopen",
    "commitment": "cmt_e5f6g7h8",
    "reason": "Edge case not handled"
  }
}
```

### annotate

Attaches note to any signal. Subsumes v1.0 `link`, `dismiss`, `triage`.

```json
{
  "id": "ann_xxxxxxxx",
  "op": "annotate",
  "ts": "2026-04-02T10:35:00Z",
  "actor": "human:rashid",
  "workspace": "my-project",
  "hash": "...",
  "prevHash": "...",
  "payload": {
    "body": "High priority",
    "kind": "priority",
    "target": "cmt_e5f6g7h8"
  }
}
```

---

## Acceptance fields (2.5)

These fields let a ledger say what a commitment's closure rests on, who holds it
and until when, and how a holding or a commitment ended. They are optional on
every ledger. A ledger that declares a profile (§Regime, profile and governance
markers) may require them.

The words are shared with the layers that already use them: the lease and
generation follow the lease of the
[Monitor Protocol](https://github.com/mentu-ai/monitor-protocol), and the outcome
and disposition values are the ones the tools of the
[Desk Protocol](https://github.com/mentu-ai/desk-protocol) write.

### Evidence references

`payload.evidence_refs` is a list of typed references. It may appear beside the
older `payload.evidence` string, which is kept for readers that know only it.

```json
"evidence_refs": [
  {"ns": "ledger",  "id": "mem_xyz789"},
  {"ns": "git",     "source": "example.com/acme/shop", "id": "src/payment.ts", "rev": "4fcde24"},
  {"ns": "url",     "id": "https://ci.example.com/builds/412", "digest": "sha256:9f2c…"},
  {"ns": "monitor", "source": "monitor:ci", "id": "412"}
]
```

| Key | Required | Meaning |
|-----|----------|---------|
| `ns` | Yes | The namespace the `id` belongs to. |
| `id` | Yes | The thing referred to, as its namespace names it. |
| `source` | No | The place the `id` lives in, where the namespace needs one: a repository, a monitor. |
| `rev` | No | The revision of the thing: a commit, a version, an `updated` stamp. |
| `digest` | No | `<algorithm>:<hex>` of the content referred to. SHOULD be present when the content can be addressed by its bytes. |

The registry of namespaces is open. These are defined:

| `ns` | `id` names | Who can resolve it |
|------|-----------|--------------------|
| `ledger` | a row of this ledger | the ledger itself. It MUST name an **earlier** row. A reference to a later row, or to the row that carries it, is `E_REF_FORWARD`; one that names no row is `E_REF_NOT_FOUND` |
| `cir` | a signal in the implementation's context store | that store |
| `git` | a path or object; `source` is the repository and `rev` the commit | a verifier with the repository |
| `url` | a URL | a verifier that can fetch it |
| `file` | a path | a verifier with the file |
| `monitor` | an observation; `source` is the monitor that emitted it | a Monitor Protocol server |

A reader preserves a reference whose namespace it does not know and reads it as
unresolved. The ledger resolves only `ledger` references. For the others it
records the reference and says that it did not resolve it.

**Reader rule.** A legacy `payload.evidence` string with a ledger prefix (`mem_`,
`cmt_`, `op_`, `ann_`) reads as `{"ns": "ledger", "id": <string>}`. Any other
legacy string reads as `{"ns": "untyped", "id": <string>}`. An untyped reference
establishes nothing: it does not count as evidence that resolves.

### Claims with a generation and a lease

```json
"payload": {
  "body": "Taking over the checkout fix",
  "kind": "claim",
  "commitment": "cmt_e5f6g7h8",
  "generation": 2,
  "lease_until": "2026-12-07T19:45:00Z",
  "takes_over": "op_i9j0k1l2"
}
```

- **`generation`** counts the holdings of a commitment. The first claim that
  gives it a holder is generation 1. Each later claim that gives it a different
  holder, or a holder after it had none, adds one. A claim by the current holder
  renews the holding and keeps its generation. The value is computable by replay.
  A claim that states a generation other than the computed one is not admitted
  (`E_STALE_GENERATION`): its writer read a ledger that has since moved.
- **`lease_until`** is when the holding ends unless it is renewed. A lease has
  ended at a time `T` when `T` is at or after `lease_until`. A claim with no
  `lease_until` has no lease: it does not end by time.
- **`takes_over`** names the claim row whose lease ended. A claim on a commitment
  that another actor holds is admitted only if that holder's lease had ended at
  the claiming row's own `ts` and the row names the holder's latest claim in
  `takes_over`. A claim on a live holding, or one that names no `takes_over`, is
  `E_ALREADY_CLAIMED`. One whose `takes_over` names a claim other than the
  holder's latest is `E_STALE_GENERATION`.

The end of a lease does not change the commitment's state. The commitment stays
`claimed`, with a holder whose lease has ended, until a row changes it. A reader
reports the lease; it does not write on the holder's behalf.

The holder renews a lease with another `claim`, or, while the commitment is
`claimed`, with a `progress` annotation.

### Progress

An `annotate` of kind `progress` says what changed and what comes next, without
closing anything.

```json
"payload": {
  "body": "Null check fixed in payment.ts; the regression test is next",
  "kind": "progress",
  "target": "cmt_e5f6g7h8",
  "commitment": "cmt_e5f6g7h8",
  "lease_until": "2026-12-07T20:30:00Z",
  "evidence_refs": [{"ns": "git", "source": "example.com/acme/shop", "id": "src/payment.ts", "rev": "4fcde24"}]
}
```

Written by the holder with a `lease_until` while the commitment is `claimed`,
it renews the lease. Written by anyone else, or while the commitment is in
review, it is a note and renews nothing ([PROTOCOL.md](./PROTOCOL.md) §Replay;
stated here in 2.5.2). A holder renews a holding in review with a `claim`.

### Releases with a disposition

```json
"payload": {
  "body": "Waiting on the payments team's schema",
  "kind": "release",
  "commitment": "cmt_e5f6g7h8",
  "disposition": "blocked",
  "party": "team:payments"
}
```

| `disposition` | Meaning | Who may write it |
|---------------|---------|------------------|
| `relinquished` | The holder gives the work back | the holder |
| `blocked` | The holder cannot go on; `party` says who or what blocks | the holder |
| `interrupted` | The holder was stopped before finishing | the holder |
| `refused` | The actor will not do this work | the holder; or any actor on an `open` commitment, which is a **decline**: it is recorded and changes no state |
| `expired` | The holder's lease ended and nobody took the work over | any actor, once the holder's lease had ended at the row's `ts` |

A release without a disposition reads as disposition unknown.

The holder's own release is admitted whatever disposition it states
([PROTOCOL.md](./PROTOCOL.md) §Replay). The condition on `expired` binds an
actor that is not the holder: such a release is admitted only once the
holder's lease had ended at the row's `ts` (2.5.2).

### Closures with an outcome

```json
"payload": {
  "body": "Merged and verified in staging",
  "kind": "verdict",
  "commitment": "cmt_e5f6g7h8",
  "evidence": "mem_xyz789",
  "outcome": "fulfilled",
  "evidence_refs": [
    {"ns": "ledger", "id": "mem_xyz789"},
    {"ns": "git", "source": "example.com/acme/shop", "id": "src/payment.ts", "rev": "4fcde24"}
  ]
}
```

| `outcome` | Meaning |
|-----------|---------|
| `fulfilled` | What was committed to was done |
| `not_fulfilled` | The commitment ends without it being done |
| `withdrawn` | Whoever asked no longer wants it |
| `superseded` | Another commitment replaces it |
| `duplicate` | It repeats another commitment, named in `duplicate_of` |

A close without an `outcome` reads as outcome unknown. A legacy close that
carries `duplicate_of` and no `outcome` reads as `duplicate`.

What a closure attained is **computed by readers and never written**
([PROTOCOL.md](./PROTOCOL.md) §Replay): `unknown`, `cited` or `verified`.

### What a commitment is about, and how it would be accepted

```json
"payload": {
  "body": "Fix checkout on an empty cart",
  "kind": "commitment",
  "source": "mem_a1b2c3d4",
  "work_ref": {"authority": "tracker.example.com", "kind": "issue", "id": "SHOP-123"},
  "acceptor": "human:rashid",
  "criteria": {"version": "1", "ref": "docs/checkout-acceptance.md", "digest": "sha256:1c7e…"},
  "plan": {
    "property": "checkout succeeds on an empty cart",
    "observation": {"ns": "monitor", "source": "monitor:checkout-probe", "id": "empty-cart"},
    "window": "P7D",
    "verifier": "agent:reviewer"
  }
}
```

- **`work_ref`** names the piece of work in the system that owns it, so that two
  paths to the same work can be seen as one. A ledger does not copy the other
  system's record; it refers to it.
- **`acceptor`** is who is expected to accept the result.
- **`criteria`** pins what "done" meant when the commitment was made.
- **`plan`** says how fulfilment would be observed. Its keys are `property`,
  `observation`, `window`, `bound`, `unresolved_when` and `verifier`; all are
  optional. `observation` may be an evidence reference. With `ns: monitor` it
  names the observation that would settle the commitment: this is how a
  commitment is tied to a probe. The ledger keeps the reference only. Schedules,
  delivery, cursors and leases on a feed belong to the Monitor Protocol.

The ledger records the criteria and the plan. It does not evaluate them.

### Outcome records

An `annotate` of kind `outcome` records what a check found about a closure, a
submission or a commitment.

```json
"payload": {
  "body": "Reran the empty-cart probe against staging",
  "kind": "outcome",
  "target": "op_q7r8s9t0",
  "commitment": "cmt_e5f6g7h8",
  "value": "established",
  "checked": "content",
  "evidence_refs": [{"ns": "monitor", "source": "monitor:checkout-probe", "id": "empty-cart-871"}]
}
```

`value` is `established`, `refuted` or `unknown`; `unknown` SHOULD say in `body`
what is missing. `checked` says whether the check read the form of the evidence
or its content. The verifier is the row's `actor`.

---

## Hash Computation

The `hash` field is computed as follows:

1. Take the signal object and set the `hash` and `prevHash` fields to the empty
   string `""`. **The keys are retained** (the values are zeroed); they are not
   removed from the object.
2. Serialize to JSON with **recursively sorted keys** and **no insignificant
   whitespace** (compact separators), escaping forward slashes as `\/` and
   emitting UTF-8 bytes. This matches the engine's `JSONEncoder` with
   `.sortedKeys` (the Mentu engine's `EpistemicSignal.computeContentHash`).
3. Compute SHA-256 of the resulting bytes.
4. Encode as lowercase hexadecimal (64 characters).

```python
import hashlib, json

def compute_hash(signal):
    obj = dict(signal)
    obj["hash"] = ""          # zero the value; KEEP the key
    obj["prevHash"] = ""      # zero the value; KEEP the key
    canonical = json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    canonical = canonical.replace("/", "\\/")   # JSONEncoder escapes forward slashes
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

> **Canonicalization note.** Two details are load-bearing and were previously
> under-specified: (a) `hash`/`prevHash` are **zeroed to `""` with the keys
> kept**, not stripped from the object; and (b) forward slashes are **escaped
> as `\/`**, matching the engine's Swift `JSONEncoder`. A `compute_hash` that
> strips the keys or omits the slash escaping will fail to reproduce
> engine-written hashes even though it produces a valid-looking digest. The
> reference verifier (`tools/verify_ledger.py`) and the worked example
> (`examples/sample-ledger.jsonl`) are both computed with this
> algorithm; run the verifier against a real `.mentu/ledger.jsonl` to confirm.

**The same algorithm in words (2.5.4).** Languages write the same JSON value in
different ways, so an implementation that does not use Python's `json` follows
this. It is what the code above does.

- **The object** that is hashed is the row with `hash` and `prevHash` set to the
  empty string, and added when the row has none. It is written with no white
  space and encoded in UTF-8.
- **Members** of every object are sorted by name, by Unicode code point: not by
  UTF-16 unit, and not by the rules of a locale.
- **An integer**, a number written with no fraction and no exponent, keeps its
  digits. `-0` is written `0`.
- **Any other number** is written as the IEEE 754 double nearest to it (of two
  equally near, the one whose last bit is 0), with the fewest digits that read
  back as that double, and of two such texts the nearer. If its decimal exponent
  is from −4 to 15 it is written without an exponent and with at least one digit
  after the point (`1e2` as `100.0`, `-0.0` as `-0.0`); otherwise with an exponent
  that has a sign and at least two digits, and no `.0` (`1e-05`, `1e+16`,
  `1.5e+300`).
- **A string** is written with `"` and `\` escaped; the characters U+0008,
  U+0009, U+000A, U+000C and U+000D as `\b`, `\t`, `\n`, `\f` and `\r`; every
  other character below U+0020 as `\u00` and two lower-case hexadecimal digits;
  `/` as `\/`; and every other character as itself. Nothing is normalised.

The numbers `1` and `1.0` are equal and are written differently, so two rows that
differ only in that have different hashes. A writer hashes the row as it writes
it.

The `prevHash` field is the `hash` of the ledger head the signal was appended after. With one writer that is the line above it; with several, see §Chain integrity. For the first signal (genesis), `prevHash` is:

```
0000000000000000000000000000000000000000000000000000000000000000
```

### Chain integrity — canonical-ancestry, not adjacency (v2.2)

A verifier checks the chain by **canonical ancestry**, not by comparing each row
to the line immediately above it. Each append links its `prevHash` to the head
the writer read under an exclusive lock; interleaved rows from concurrent writers
or the out-of-chain lane mean the linked head is often *not* the adjacent line. A
`prevHash` is sound when it resolves to the `hash` of **any earlier hashed row**.

A conforming verifier classifies each row into exactly one of:

1. **Canonical / skip-link** — `prevHash` resolves to an earlier hashed row (or
   is genesis). Sound.

2. **Genesis / import anchor** — the **first hashed row of the file**. On an
   imported or rotated ledger it legitimately links to the head of a prior file
   (a hash absent from this one). It is the file's genesis anchor, **not** a
   break. A missing-ancestor link on any *later* row — once the chain is
   established — is a genuine break.

3. **Fork** — two or more rows sharing one parent hash. Legitimate on a ledger
   shared by concurrent workspaces; reported, **never fatal**. (The engine keys
   its append lock on the symlink-*resolved* real ledger path, so one physical
   ledger has one lock and new forks do not occur; historical forks are frozen,
   content-valid append-only bytes.)

4. **Break** — a `prevHash` (on a non-genesis, non-`session_anchor` row) that
   resolves to no earlier hashed row: a missing ancestor. **Fatal** — tampering
   or truncation. `E_CHAIN_BROKEN`.

5. **Out-of-chain lane** — a row with no `hash` field. **Content-uncheckable**,
   not a chain anchor. Hook-authored annotations (`actor: hook:*`, `op: annotate`
   at session-end / pre-compact / post-compact) and non-signal telemetry (e.g.
   MCP tool-call rows) live here. A verifier MUST count hashed and unhashed rows
   separately and MUST NOT report an unhashed row as a hash failure.

When two rows carry the same hash, a `prevHash` that names it names the first of
them (2.5.4). The rows are counted as any others are.

#### Typed markers (v2.2)

Two optional `op: annotate` markers convert previously-tolerated artifacts into
checkable structure. Both are written through the hashed merkle path (`mentu
ledger anchor` / `mentu ledger cutover`), so they are themselves chain anchors.
A row of another operation that carries one of these kinds is no marker, and the
same holds for the markers of 2.5 below (2.5.4).

- **`session_anchor`** (`payload.kind: "session_anchor"`) — documents an
  intentional re-anchor (e.g. resuming against a ledger a different machine
  advanced). The head it re-anchored from is recorded in `semantic.entities[0]`.
  A verifier treats a `session_anchor`'s own `prevHash` discontinuity as expected,
  exempt from break counting.

- **`lane_cutover`** (`payload.kind: "lane_cutover"`) — declares that unhashed
  rows appended **after** this marker are chain violations (not the grandfathered
  out-of-chain lane). Before any `lane_cutover`, unhashed rows are grandfathered;
  after it, an unhashed row is fatal. Drop this once external hook writers have
  migrated onto a hashed append path.

A conforming verifier fails a ledger on any content-hash mismatch, any break
(missing ancestor after the genesis anchor), or any unhashed row, or line that is
no row, after a `lane_cutover`. Forks, the genesis/import anchor, pre-cutover
unhashed rows and pre-cutover lines that are no row are reported but never fatal
under the default profile. The reference implementation is
`tools/verify_ledger.py`; run it against a real `.mentu/ledger.jsonl`, always
with an explicit path.

#### Verdict and coverage (v2.3)

The content hash excludes `prevHash`, so it says nothing about order: rewriting
parent pointers leaves every content hash intact. What the chain does establish
is which hashed rows the head's ancestry reaches. A v2.2 verifier that passed
every row whose `prevHash` resolved (or was genesis) reported a ledger with all
its parent pointers rewired to genesis as valid. From v2.3 a conforming verifier
places every hashed row relative to the ancestry of the last hashed row:

- **canonical** — on that ancestry;
- **branch** — off it, but its parent links lead back onto it (a fork tail);
- **detached** — off it, and its parent links never reach it (they end at
  genesis or at an unknown hash). Its place in the history is not established.
  A restarted history and rewired parent pointers both look like this; a
  verifier cannot tell which.

It MUST report these counts, and how many lines are no row, and MUST return one
of three verdicts under a named profile, never a bare "valid":

| Verdict | Meaning | Exit |
|---|---|---|
| `verified` | No failure, and the chain places every hashed row | 0 |
| `incomplete` | No failure, but some hashed rows are detached. **Not a pass** | 2 |
| `failed` | A failure as above, or a row the profile forbids | 1 |

| Profile | Branches | Detached rows | For |
|---|---|---|---|
| `v2.2` (default) | permitted | `incomplete` | ledgers with historical concurrency forks |
| `strict` | `failed` | `failed` | ledgers written only under the resolved-path append lock |

No profile detects a rewrite that keeps every row placed: that needs a
construction binding each row to its ancestry, which this version does not
define. A `verified` verdict states coverage; it does not attest to order
beyond it.

#### Regime, profile and governance markers (2.5)

A change in how rows are read is a change in what the ledger says. It is
recorded in the ledger, at the point from which it applies. These markers are
`op: annotate` rows written through the hashed path. Their fields sit in an
object named after the kind.

- **`regime`** (`payload.kind: "regime"`) declares the specification and the
  reader rules that the ledger's writers rely on from this row on.

  ```json
  "payload": {
    "body": "This ledger's writer is the hashed writer from here on",
    "kind": "regime",
    "regime": {
      "spec_version": "2.5",
      "reader_rules_version": "2.5",
      "implementation": "mentu-engine",
      "commit": "0123abc",
      "effective_from": "2026-12-07T21:00:00Z",
      "affects": ["claims", "closures", "evidence", "unhashed_lane"],
      "closes_unhashed_lane": true,
      "legacy_lease_until": "2026-12-07T21:00:00Z"
    }
  }
  ```

  | Key | Meaning |
  |-----|---------|
  | `spec_version` | The version of this specification the writers follow. |
  | `reader_rules_version` | The reader rules ([PROTOCOL.md](./PROTOCOL.md) §Reader rules) that apply from this row. |
  | `implementation`, `commit` | The writer that made the change, and its build. |
  | `effective_from` | The time of the change, for readers that index by time. Append order decides: the regime applies to the rows after this one. |
  | `affects` | What the rules read differently. An open list. |
  | `closes_unhashed_lane` | If `true`, a row without a `hash` after this row is a chain violation, as after a `lane_cutover`. |
  | `legacy_lease_until` | Optional. Claims written before this row that carry no lease are read as leased until this time. It lets holdings that predate leases be taken over, by a declared rule. |

  `regime` generalises `lane_cutover`. A writer that closes the unhashed lane
  with a regime marker SHOULD also write a `lane_cutover` row directly after it,
  so that verifiers of earlier versions apply the same boundary.

  A marker closes the lane for the rows after it, and is itself read against
  the lane as it stood before it. A marker row with no `hash`, written after
  the lane was closed, is a row without a hash after the cutover: it does not
  move the cutover to itself (2.5.2).

- **`profile`** (`payload.kind: "profile"`, `payload.profile: {name, version}`)
  declares that the ledger follows a named profile from this row on. A profile
  may turn a SHOULD of this specification into a MUST, for example by refusing a
  direct close. The specification defines no ledger profile. (The verifier's
  profiles, `v2.2` and `strict` in §Verdict and coverage, are a different thing:
  they say how a verifier reads branches, and no row declares them.)

- **`governance`** (`payload.kind: "governance"`) pins the key that governs the
  ledger ([GENESIS.md](./GENESIS.md)).

  | Key | Meaning |
  |-----|---------|
  | `digest` | `<algorithm>:<hex>` of the key that governs from this row. It is domain-separated: computed over the key as the implementation documents, never the bare hash of a file. |
  | `mode` | `enforce` or `record`: whether the writer refuses a row the key forbids, or admits it and records the finding. |
  | `previous` | The digest it replaces, when it replaces one. |
  | `revision` | The kind of change: `promote`, `demote`, `narrow`, `coarsen`, `suspend`, `retract` or `restate`. |
  | `reason` | Why. |

  A ledger that declared governance and cannot read the key fails closed. A
  ledger that never declared it is ungoverned, and a reader says so.

  Failing closed binds a writer, and a reader that enforces the key. A reader
  that does not hold the key reports the ledger as governed on the marker's
  word and checks nothing against the key; the reference replay is such a
  reader (2.5.2).

- **`op_refused`** (`payload.kind: "op_refused"`, `payload.refused: {code,
  payload_digest}`) records that a writer refused an operation, with the error
  code and a digest of the refused payload. A governed writer SHOULD record its
  refusals. The refused operation itself is not in the ledger.

A verifier reports the regime markers it finds, with their line and versions. A
ledger with no regime marker is read by the rules its reader chooses, and the
reader names them.

---

## ID Format

IDs use the format: `{prefix}_{8hex}`

| Prefix | Signal Type |
|--------|-------------|
| `mem` | Memory (capture) |
| `cmt` | Commitment (commit) |
| `op` | Operation (claim, release, close, submit, approve, reopen) |
| `ann` | Annotation (annotate) |

Example: `mem_a1b2c3d4`, `cmt_e5f6g7h8`, `op_i9j0k1l2`, `ann_m3n4o5p6`

---

## Timestamp Format

All timestamps use ISO 8601 format in UTC:

```
2026-04-02T10:30:00Z
2026-04-02T10:30:00.123Z
```

**Note**: Timestamps are metadata. Append order is truth.

---

## Actor Format

| Format | Example |
|--------|---------|
| Human | `human:rashid` |
| Agent | `agent:claude` |
| System | `system:sync` |
| Email | `rashid@example.com` |

---

## Idempotency

The `source_key` field enables safe replay:

```json
{
  "id": "op_xxxxxxxx",
  "op": "capture",
  "source_key": "github:issue:123",
  "payload": { "body": "Issue from GitHub", "kind": "observation" }
}
```

If `source_key` is present, it MUST be unique. Duplicate `source_key` operations are rejected.

---

## File Structure

```
.mentu/
├── ledger.jsonl    # The append-only, hash-chained ledger
├── config.yaml     # Workspace configuration
├── genesis.key     # Constitutional identity (optional)
├── AGENTS.md       # Instructions for AI agents
└── .lock           # Write lock (runtime)
```

---

## Backward Compatibility

v1.0 signals that lack v2.0 fields are valid. On import:

- `hash` and `prevHash` must be computed and the chain reconstructed
- `workspace` defaults to `"default"`
- All optional v2.0 fields default to `null` or `[]`
- v1.0 operations `link`, `dismiss`, `triage` map to `annotate` with the corresponding `kind`

---

*Append-only. Hash-chained. Truth by replay.*
