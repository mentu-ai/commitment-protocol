# The Commitment Protocol

**An accountability ledger for agent work.** Observations become obligations. Obligations require evidence. Evidence is hash-chained, trust-scored, and append-only. State is never stored. It is computed by replaying the ledger.

```jsonl
{"id":"mem_a1b2c3d4","op":"capture","hash":"5173eb47...","prevHash":"00000000...","payload":{"body":"Customer reported checkout fails on empty cart","kind":"observation"}}
{"id":"cmt_e5f6g7h8","op":"commit","hash":"2c7a0154...","prevHash":"5173eb47...","payload":{"body":"Fix empty cart checkout bug","kind":"commitment","source":"mem_a1b2c3d4"}}
{"id":"op_i9j0k1l2","op":"claim","hash":"b238a07f...","prevHash":"2c7a0154...","payload":{"kind":"claim","commitment":"cmt_e5f6g7h8"}}
{"id":"mem_m3n4o5p6","op":"capture","hash":"f7658824...","prevHash":"b238a07f...","payload":{"body":"Fixed null check in cart.ts:42","kind":"evidence"}}
{"id":"op_q7r8s9t0","op":"submit","hash":"389f98fe...","prevHash":"f7658824...","payload":{"kind":"submission","commitment":"cmt_e5f6g7h8","evidence":"mem_m3n4o5p6"}}
{"id":"op_u1v2w3x4","op":"approve","hash":"c7fa6811...","prevHash":"389f98fe...","payload":{"kind":"approval","commitment":"cmt_e5f6g7h8"},"trust":{"confidence":0.95,"verification":"human_verified"}}
```

Those hash prefixes are the real ones from
[examples/sample-ledger.jsonl](./examples/sample-ledger.jsonl). Payloads are
abbreviated here; the file carries the full rows.

Six signals. One unbroken hash chain. Observation → obligation → claim → evidence → submission → approval. That's the whole protocol.

This repository is the specification, not an implementation. It holds the
specs, an agent instruction template, a sample ledger, and a reference
verifier. It is for anyone building an agent framework, a ledger, or a trust
model who wants agent work to close against evidence rather than assertion.

Verify the sample chain in one command. Python 3 is the only requirement:

```bash
git clone https://github.com/mentu-ai/commitment-protocol && cd commitment-protocol
python3 tools/verify_ledger.py examples/sample-ledger.jsonl
```

For a working CLI, see [Agent Workflow](#agent-workflow) below.

---

## Three Rules

1. **Commitments trace to observations.** Every obligation has an origin.
2. **Closure requires evidence.** Proving done, not marking done.
3. **Append-only, hash-chained.** Nothing edited. Nothing deleted. Every entry carries the hash of the ledger head it was appended after (with one writer, the line above it).

---

## Who This Is For

| You are | Start here |
|---------|------------|
| **Building an agent framework** | [Protocol Spec](./spec/PROTOCOL.md): nine operations, state machine, Merkle chain |
| **Implementing a ledger** | [Ledger Format](./spec/LEDGER.md): signal schema, hash computation algorithm |
| **Adding trust scoring** | [Trust Spec](./spec/TRUST.md): seven-weight model, three confidence values, decay |
| **Orchestrating multi-step work** | [Execution Algebra](./spec/EXECUTION.md): ten composable primitives |
| **Teaching an agent the protocol** | [Agent Instructions](./agents/AGENTS.md): drop-in template for any AI agent |
| **Exploring by example** | [Sample Ledger](./examples/sample-ledger.jsonl): six signals with real SHA-256 hashes |

---

## One Signal Type

Everything in the ledger is an **EpistemicSignal**. Observations, commitments, evidence, approvals. One type, one schema, one chain.

```json
{
  "id": "mem_a1b2c3d4",
  "op": "capture",
  "ts": "2026-04-02T10:30:00Z",
  "actor": "human:rashid",
  "workspace": "my-project",
  "hash": "<sha256 of this signal>",
  "prevHash": "<hash of the signal before it>",
  "payload": {
    "body": "Customer reported checkout fails on empty cart",
    "kind": "observation"
  },
  "semantic": { "entities": ["checkout"], "domain": ["bug"] },
  "trust": { "confidence": 0.85, "verification": "machine_verified" },
  "trace": { "parent": [], "causalDepth": 0 },
  "relations": [],
  "observationLevel": "explicit"
}
```

The block above shows the full field set. `id`, `op`, `ts`, `actor`,
`workspace`, `hash`, `prevHash`, and `payload.body` are required. `semantic`,
`trust`, `trace`, and `relations` are optional and are omitted when unused. For
rows whose hashes you can recompute yourself, read the sample ledger.
[LEDGER.md](./spec/LEDGER.md) carries the field-by-field table.

---

## Nine Operations

| Operation | What it does |
|-----------|-------------|
| `capture` | Record an observation |
| `commit` | Create an obligation from an observation |
| `claim` | Take responsibility |
| `release` | Give it back |
| `close` | Resolve with evidence |
| `submit` | Request closure, entering `in_review` |
| `approve` | Accept a submission |
| `reopen` | Reject, returning to `claimed` |
| `annotate` | Attach a note to any signal |

State machine:

```
  open ──claim──▶ claimed ──submit──▶ in_review ──approve──▶ closed
    ▲              │ │ ▲                  │                    ▲
    └──release─────┘ │ └─────reopen───────┘                    │
                     └───────────close (direct path)───────────┘
```

---

## Acceptance (2.5)

Since 2.5 a ledger can say what a closure rests on, who holds a commitment and
until when, and how a holding or a commitment ended. Every one of these fields is
optional, and an absent field means "not stated".

| Field | What it says |
|-------|--------------|
| `evidence_refs` | Evidence by namespace: a row of this ledger, a commit, a URL, an observation of the [Monitor Protocol](https://github.com/mentu-ai/monitor-protocol) |
| `claim.generation`, `lease_until`, `takes_over` | Which holding this is, when it ends, and which ended holding it takes over |
| `annotate` of kind `progress` | What changed and what is next; from the holder of a claimed commitment it renews the lease |
| `release.disposition` | `relinquished`, `blocked`, `refused`, `expired` or `interrupted` |
| `close.outcome` | `fulfilled`, `not_fulfilled`, `withdrawn`, `superseded` or `duplicate` |
| `commit.work_ref`, `criteria`, `plan` | What the work is, what "done" meant, and which observation would settle it |

Replay says what it does not know. A row that the rules do not admit changes
nothing and is reported. Every computed state carries the head and the time it
was computed against, the reader rules, and its gaps.
[tools/replay_state.py](./tools/replay_state.py) is the reference, and
[examples/acceptance-ledger.jsonl](./examples/acceptance-ledger.jsonl) is a
ledger that uses the fields.

A change in how rows are read is written into the ledger as a `regime` marker,
so a reader can tell which rules a row was written under.

[Acceptance fields →](./spec/LEDGER.md) · [Replay and reader rules →](./spec/PROTOCOL.md)

---

## Mechanical Trust

Trust is computed from observation, never self-reported. Seven weighted signals (exit code, test pass rate, context utilization, completion detection, duration, error state, evidence depth) produce a confidence score between 0 and 1.

Three values track how trust evolves:

| Value | Lifecycle |
|-------|-----------|
| **Asserted** | Frozen at creation. What the mechanical model computed. |
| **Effective** | Evolves. Independent support increases it; being cited does not. Contradictions decrease it. |
| **Current** | Read-time only. Effective × temporal decay. Never stored. |

Evidence fades: `2^(−age_days / half_life_days)`. A 90-day-old signal at half-life retains 50% confidence. Fresh evidence always weighs more.

Support is counted in independent sources, not in citations: ten signals that
only restate a signal add nothing to it, and ten derived from one other source
add one. [tools/support_roots.py](./tools/support_roots.py) computes a signal's
support from a ledger.

[Full trust specification →](./spec/TRUST.md)

---

## Execution Algebra

Ten composable primitives. Each one accepts an intent, produces evidence, and records both to the ledger.

| Primitive | Signature |
|-----------|-----------|
| **Step** | `S: (Intent, Context) → (Evidence, Trust)` |
| **Formula** | `fold(S₁, S₂, …, Sₙ)`: ordered steps, knowledge accumulates |
| **Pipeline** | `F₁ ; F₂ ; … ; Fₙ`: sequential formulas, conditional routing |
| **Parallel** | `‖{F₁, F₂, …, Fₙ}`: concurrent, isolated |
| **Compound** | `G = (V, E)`: dependency graph, topological execution |
| **Adversarial** | `A(F_blue, F_red)`: Blue defends, Red attacks, trust adjusts |
| **Convergent** | `C({F₁…Fₙ}, σ)`: N strategies, selector picks the winner |
| **Temporal** | Scheduled execution with evidence TTL |
| **Sentinel** | Continuous monitoring with progressive escalation |
| **Substrate** | Meta-operations on trust weights and configuration |

They form a closed algebra. Any primitive embeds any other without modification. A step runs identically alone or inside a 200-step compound.

[Full execution specification →](./spec/EXECUTION.md)

---

## Merkle Chain

Every signal carries the SHA-256 hash of the ledger head it was appended after (with one writer, the line above it). The genesis signal links to 64 zeros. A signal's own hash covers its content but not that link, so what a verifier can establish about order is which rows the chain places, and it says so ([LEDGER.md §Verdict and coverage](./spec/LEDGER.md)).

```python
import hashlib, json

def compute_hash(signal):
    obj = dict(signal)
    obj["hash"] = ""          # keys are retained and zeroed, not removed
    obj["prevHash"] = ""
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    canonical = canonical.replace("/", "\\/")   # Swift JSONEncoder escapes slashes
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

Both details matter. Dropping the two keys instead of zeroing them, or leaving
forward slashes unescaped, produces a different digest for every signal.

The [sample ledger](./examples/sample-ledger.jsonl) ships with real hashes, and
[tools/verify_ledger.py](./tools/verify_ledger.py) is the reference verifier:

```bash
python3 tools/verify_ledger.py examples/sample-ledger.jsonl
```

It recomputes every content hash, places every hashed row on the chain, and
returns `verified` (exit 0), `failed` (exit 1: a mismatch, a missing ancestor,
or a post-cutover unhashed row) or `incomplete` (exit 2: rows the chain does
not place, which is not a pass). `--profile strict` also refuses branches. On
the sample ledger it reports 6 of 6 rows on the ancestry, verified.

---

## Agent Workflow

Any agent that can read a file and run shell commands can follow the protocol. No SDK. No integration. Drop [AGENTS.md](./agents/AGENTS.md) into the workspace's ledger directory (`.mentu/` in Mentu) and the agent knows what to do.

This repository is the specification. `mentu` is one implementation of it, and
it is what the commands below invoke:

```bash
npm install -g mentu

mentu status                                    # read the ledger
mentu claim cmt_e5f6g7h8                        # take responsibility
# ... do the work ...
mentu capture "Fixed null check" --kind evidence  # record what happened
mentu submit cmt_e5f6g7h8 --evidence mem_xyz789   # submit for review
```

The protocol does not require it. A ledger is JSON Lines and the hash algorithm
is a few lines of Python, so any agent that can append to a file can participate.

---

## Six Invariants

1. **Append-only.** Signals are never updated or deleted.
2. **Chain integrity.** Every `prevHash` resolves to an earlier hashed row, and a verifier states which rows the chain places ([LEDGER.md](./spec/LEDGER.md) §Verdict and coverage).
3. **Citation gate.** Findings must reference their source.
4. **Mechanical trust.** Computed from observation, never self-reported.
5. **Read before act.** Query prior evidence before acting. *(recommended)*
6. **Inputs are events.** Content injected into a run is recorded as a signal before it is consumed.

[Full invariant specification →](./spec/INVARIANTS.md)

---

## Workspace

An implementation chooses where the ledger lives and documents it. Mentu, one implementation, uses:

```
.mentu/
├── ledger.jsonl    # append-only, hash-chained
├── config.yaml     # workspace configuration
├── AGENTS.md       # agent instruction template
└── genesis.key     # constitutional identity (optional)
```

The ledger is the source of truth. State is always computed by replaying it. Nothing else stores state.

---

## Specifications

| Spec | What it covers |
|------|---------------|
| [PROTOCOL.md](./spec/PROTOCOL.md) | Nine operations, state machine, replay and reader rules, signal envelope, conformance |
| [LEDGER.md](./spec/LEDGER.md) | EpistemicSignal schema, acceptance fields, hash algorithm, chain markers, JSON Lines format |
| [TRUST.md](./spec/TRUST.md) | Seven-weight model, three confidences, temporal decay |
| [EXECUTION.md](./spec/EXECUTION.md) | Ten primitives, composition algebra, embedding principle |
| [INVARIANTS.md](./spec/INVARIANTS.md) | Six structural guarantees, five of them required |
| [GENESIS.md](./spec/GENESIS.md) | Workspace constitution, permissions, trust weights |
| [OKF.md](./spec/OKF.md) | The Open Knowledge Format and the `x-mentu` extension profile: portable knowledge bundles on the protocol's signal graph |

---

## Why Open

A substrate for accountable action that isn't itself accountable is a contradiction. The protocol is MIT-licensed, inspectable, auditable, and forkable. If you can improve it, do.

---

## Citing and contributing

To cite the specification, use [CITATION.cff](./CITATION.cff) (GitHub shows it
as "Cite this repository"). Questions, ambiguities and proposed changes are
welcome: see [CONTRIBUTING.md](./CONTRIBUTING.md). Report a security problem
privately, as [SECURITY.md](./SECURITY.md) describes.

---

## License

[MIT](./LICENSE)

---

*A Merkle-chained ledger where commitments require evidence.*
