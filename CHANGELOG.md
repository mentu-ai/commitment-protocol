# Changelog

## Unreleased

No spec file, tool or test changes.

- [CONTRIBUTING.md](CONTRIBUTING.md) says what a correction (a patch version) may change. Where the entry for 2.5.4 says that CONTRIBUTING.md calls its change breaking, it means the text before this one.
- An erratum to the entry for 2.5.3. Its last sentence says that the replay's output changes only for a time that two versions of Python read differently. It also changes for the three forms that 2.5.2 had stopped reading, which that entry names.

## v2.5.4 — 2026-12-27 (one rule for which line of the file is a row, and the reference tools read by it)

Found by comparing the reference tools with another implementation on 45,000 generated ledgers. No ledger is rewritten, and no hash changes. The reader rules stay `2.5`.

- **What was missing.** The specification said "each line is a complete JSON object" and not which JSON. Every reader took what its JSON library took, and the libraries differ: on a name written twice in one object, on `NaN` and `1e999`, on half of a surrogate pair, on depth. So two conforming readers could take different lines for rows, and compute different states and different verdicts from one file. The reference tools differed from each other, and from themselves under another version of Python, and some lines stopped them with a traceback.
- **The rule** ([spec/LEDGER.md](spec/LEDGER.md) §Which line is a row). A line is a row when it holds one JSON object that every reader reads the same: valid UTF-8 and no byte order mark, no name twice in one object, no surrogate without its pair, every number finite as a double, at most 512 levels. A line ends at a line feed only. Any other line that is not blank is no row: it changes nothing, nothing can name it, and a reader says how many there are. A field whose value is of another type than the tables give it reads as absent.
- **The hash in words** (§Hash Computation). The section gave the algorithm as Python code. It now also says how names are ordered and how numbers and strings are written, for an implementation in another language.
- **The tools.** All three read a ledger through one function (`read_row` in `tools/verify_ledger.py`), under every Python 3 from 3.9 on.
- **Test vectors.** [tests/row_vectors.json](tests/row_vectors.json) holds lines of each kind with the answer, and for each row its hash, for any implementation to run against.

**What reads differently.** Only a ledger that holds one of the following. (Python's `json.dumps` writes `NaN`, which is not JSON, unless it is told `allow_nan=False`.)

- A line that one of the tools of 2.5.3 took for a row and that is no row now: with a byte that is not UTF-8; with a name twice in one object; with a surrogate without its pair; with `NaN`, `Infinity` or a number no double holds; nested deeper than 512 levels; or with white space around it that JSON does not know (a form feed, a no-break space). A later row whose `prevHash` names such a line now has a missing ancestor.
- A lone carriage return. It ended a line before and does not now, so the line numbers after it change too, and two rows that only it separates are one line that is no row.
- A line that is no row, after the unhashed lane was closed. The verifier passed over it; it is now a chain violation, as a row without a hash is there. Before that point it is counted and is not fatal. The verifier reports `unreadable_lines`, `unreadable_post_cutover` and `first_unreadable_line`.
- A field of another type: a `hash` that is a number or `true` is no hash; `closes_unhashed_lane` closes the lane on `true` alone (it did on `1` and on `"no"`); a `generation` of `true` is no number; an empty ID names nothing.
- A row of kind `lane_cutover`, `regime` or `session_anchor` written under an operation other than `annotate`. It is no marker, for the verifier as for the replay. This settles a difference that 2.5.2 left open.
- A `close` whose `evidence_refs` holds no reference (`[false]`, or an object without an `id`) and that carries no other evidence. It closed the commitment; it is now not admitted (`E_MISSING_FIELD`), as a close without evidence is.
- An `outcome` record that names no actor. It verified a closure, because its missing actor was not the actor that closed; it now verifies nothing ([spec/PROTOCOL.md](spec/PROTOCOL.md) §Replay).

Some ledgers that `tools/verify_ledger.py` of 2.5.3 verified fail now, and [CONTRIBUTING.md](CONTRIBUTING.md) calls a change of that kind breaking. This is published as a correction all the same, as 2.5.2 was: each of those ledgers holds something that the text of 2.5.3 did not say how to read, or that its tools read against the text, so its verdict already depended on the reader. An implementation whose ledger holds one of these computes a different state or verdict once it follows the text, and says so with a `regime` marker, as for any change of its reader.

**How it was checked.** 45,000 generated ledgers were read while the rule was written, and 74,422 new ones after the rule and the tools were done: 44,422 from the same generator with another seed, and 30,000 from a second generator aimed at the limits of the rule (512 levels, the edge of a double, names that look alike, a changed row under its old hash). These tools give one answer for each ledger under Python 3.9, 3.10, 3.11, 3.12, 3.13, 3.14 and 3.15, and none stops them. On the 2,500 of the first set that an honest writer would write, the answer is the one of 2.5.3. An implementation in Swift, by the same author, gives the same states, verdicts and counts on all 119,422. On 1,061 ledgers written before this rule (201,905 rows), no state and no verdict of the tools changed. The hashes of the test vectors were computed by one more implementation, written in JavaScript from the words.

`tools/replay_state.py --as-of` refuses a time that has no UTC form between the years 1 and 9999 (exit 64); it ended in a traceback. Over a ledger of n rows, the closures that outcome records name are found in time n log n at worst, also when rows of one ID closed several; it could take the outcome records times the commitments.

Left for a later release: the payload table of [spec/LEDGER.md](spec/LEDGER.md) asks a writer for evidence on a `submit`, and [spec/PROTOCOL.md](spec/PROTOCOL.md) says that every `approve` references proof, but the replay table refuses only a `close` without evidence. So a submission without evidence is admitted, and an approval that carries none either closes the commitment with an empty `evidence_refs`, as in 2.5.3. A replay that refused it could change the state of ledgers already written that hold such a submission: that is a change of its own, and not part of this correction.

## v2.5.3 — 2026-12-10 (the reference replay reads a time the same on every Python; 2.5.2 said it did, and it did not)

Found by a review after 2.5.2. No row of any ledger changes, and no hash. The reader rules stay `2.5`.

- **What 2.5.2 got wrong.** It said `tools/replay_state.py` now read one set of time forms on every Python 3. It still handed the offset to `datetime.fromisoformat`: a lease written with an offset of sixty minutes (`+00:60`) was a lease under Python 3.9 to 3.14 and no lease under 3.15, so a takeover was refused by one and admitted by the other. It also stopped reading three forms that the reader of 2.5.1 read on every version, without saying so: an offset with seconds and a fraction (`+00:00:00.000000`), a separator other than `T` or a space, and one character between the clock and the offset (`12:00:00 +00:00`).
- **What the tool does now.** It checks every field itself and builds the moment from numbers; nothing is left to `fromisoformat`. It reads a date; then nothing, or one character and `HH[:MM[:SS[.fraction]]]`, the fraction cut at the microsecond; then nothing, `Z`, or an offset `+HH:MM[:SS[.ffffff]]`. It does not read the forms only some versions read: no hyphens (`20261209T120000Z`), a week date, a comma before the fraction, `24:00:00`, an offset without a colon, a minute or a second of 60 in an offset.
- **How it was checked.** 65,827 generated strings were read by the reader of 2.5.1 and by this one under Python 3.9, 3.10, 3.11, 3.12, 3.13, 3.14 and 3.15. This reader gives one answer per string on all seven. On the 52,017 strings the reader of 2.5.1 read alike on all seven, it gives the same answer. Of the 13,810 that the reader of 2.5.1 read differently under different versions, it reads 2,194 and refuses the rest.
- **For a writer** nothing changes: write RFC 3339 with whole seconds or three digits of a fraction (`2026-12-09T12:00:00Z`), which every reader dates the same.

This changes the replay's output only for a ledger with a time in a form that two versions of Python read differently before.

## v2.5.2 — 2026-12-10 (the reference tools follow the text in four places; six passages say what the rules already were)

Found by reviews after the release. No row of any ledger changes, and no hash. The text of the reader rules does not change, and their version stays `2.5`. Two of the tool corrections change what the reference replay computes from some ledgers; they are named below.

Four faults of the reference tools:

- **A submission's references** ([spec/LEDGER.md](spec/LEDGER.md) §Evidence references; [spec/PROTOCOL.md](spec/PROTOCOL.md) §Replay). When an approval closed a commitment on a submission's evidence, `tools/replay_state.py` resolved the submission's `ledger` references against the approval's place in the ledger. A submission that cited itself, or a row written between it and the approval, resolved, and the closure read as `cited` or `verified`. Each reference is now resolved against the row that carries it. **This changes the replay's output for such a ledger:** the closure reads `unknown` and carries `unresolved_refs`. An implementation that had copied the tool computes a different state once it follows the text, and says so with a `regime` marker, as for any change of its reader.
- **A time, whatever Python reads it.** `tools/replay_state.py` read a time with `datetime.fromisoformat`, which reads more forms on a newer Python than on an older one. A takeover whose time carried a fraction of one digit was admitted under one and refused under the other. The tool now reads one set of forms on every Python 3: a date; then hours, minutes, seconds and a fraction of any length, cut at the microsecond; then `Z` or an offset. **This changes the output** for a ledger with a time in a form only one of the two read. A writer keeps to whole seconds or three digits of a fraction, which every reader dates the same.
- **An unhashed marker after the lane was closed** ([spec/LEDGER.md](spec/LEDGER.md) §Regime, profile and governance markers). `tools/verify_ledger.py` moved the cutover to a later `lane_cutover` or lane-closing `regime` row before it classified that row, so a marker with no hash, written after the lane was closed, counted as a row before the cutover and the ledger verified. A marker is now read against the lane as it stood before it. `tools/replay_state.py` already refused such a row.
- **A line that is JSON and not an object** (`[]`, a number) stopped `tools/verify_ledger.py` with an error. It is now skipped, as a line that is not JSON is.

Six passages now say what [spec/PROTOCOL.md](spec/PROTOCOL.md) §Replay and the reference tools already did:

- Progress renews a lease only while the commitment is `claimed` (LEDGER.md §Claims with a generation and a lease and §Progress, and the README's table, said it without that condition).
- The holder's own release is admitted whatever its disposition; the condition on `expired` binds an actor that is not the holder (LEDGER.md §Releases with a disposition).
- The rule against a nested key named `hash` or `prevHash` binds rows written under 2.5; an earlier row that holds one stays valid and is not rewritten (LEDGER.md §Signal Schema).
- An annotation about the ledger itself, or about no row of it, may omit `payload.target` (LEDGER.md §Signal Schema). The example ledger was already written that way.
- "Fails closed" binds a writer and a reader that enforces the key; a reader without the key, such as the reference replay, reports the ledger as governed on the marker's word (LEDGER.md §Regime, profile and governance markers).
- Actors and identifiers are compared by code point (PROTOCOL.md §Replay). Both tools did; the text did not say it.

LEDGER.md named the verifier and the sample ledger under a `protocol/` folder this repository does not have; the two paths are corrected.

Known differences between the text and the reference tools, left for a later release:

- A closure's gaps do not yet include the integrity of the rows its evidence references name (an unhashed or detached evidence row adds no gap to the closure that cites it), although reader rule 5 says every answer that rests on an unhashed row carries `unhashed_rows`. On a ledger whose earlier rows have no hash this would mark most closures, so it comes with its own notice and not inside an erratum.
- `legacy_lease_until` gives a lease to the holdings that stand at the marker. A commitment that was closed at the marker and is reopened after it returns to a holder whose claim still has no lease.
- A row of kind `lane_cutover` written under an operation other than `annotate` closes the lane for `tools/verify_ledger.py` and not for `tools/replay_state.py`.
- No test exercises conformance item 19 from the writer's side (a writer that changes its reader rules and omits the marker).

## v2.5.1 — 2026-12-08 (a relation's target, read under either name)

- **A reader accepts `relations[].target` where `targetId` is absent** ([spec/LEDGER.md](spec/LEDGER.md) §Relations, [spec/TRUST.md](spec/TRUST.md) conformance item 6). The specification has named the field `targetId`; at least one implementation has always written `target`, and that name is inside the content hash of its rows. Until now the reference tool for independent support read only `targetId`, so on such a ledger it found no relation and reported no support. `tools/support_roots.py` now reads either, with `targetId` first.
- New writers write `targetId`. A writer that has written `target` may keep it, and SHOULD mark a change of name with a `regime` marker.
- No row of any ledger changes, and no hash.

## v2.5 — 2026-12-07 (acceptance, independent support, principles)

This release follows v2.3. There is no v2.4.

The ledger format and the hash algorithm are unchanged. Every new field is
optional, and an absent field means "not stated". Every v2.3 ledger is a valid
2.5 ledger, and `examples/sample-ledger.jsonl` is byte-identical.

Two things change what is computed from an unchanged ledger, and both are
declared rather than applied in silence: replay no longer applies a row the
rules do not admit, and effective confidence counts independent support in
place of citations. A ledger records the first with a `regime` marker.

### Added: acceptance
- **Typed evidence references** ([spec/LEDGER.md](spec/LEDGER.md) §Evidence references): `evidence_refs: [{ns, id, source?, rev?, digest?}]`, with the namespaces `ledger`, `cir`, `git`, `url`, `file` and `monitor`. A `ledger` reference names an earlier row (`E_REF_FORWARD`). A legacy evidence string outside the ledger's prefixes is untyped and establishes nothing.
- **Claims with a generation and a lease** (§Claims with a generation and a lease): `generation`, `lease_until`, `takes_over`. A commitment another actor holds can be claimed only when that holder's lease has ended and the claim names it (`E_ALREADY_CLAIMED`, `E_STALE_GENERATION`). The end of a lease changes no state.
- **Progress** (§Progress): an `annotate` of kind `progress`. Written by the holder with a `lease_until`, it renews the lease.
- **Releases with a disposition** (§Releases with a disposition): `relinquished`, `blocked` (with `party`), `refused`, `expired`, `interrupted`. A refusal on an open commitment is a decline and changes no state.
- **Closures with an outcome** (§Closures with an outcome): `fulfilled`, `not_fulfilled`, `withdrawn`, `superseded`, `duplicate`. What a closure attained (`unknown`, `cited`, `verified`) is computed by readers and never written.
- **What a commitment is about** (§What a commitment is about, and how it would be accepted): `work_ref`, `acceptor`, `criteria`, `plan`. `plan.observation` may name a Monitor Protocol observation, which ties a commitment to a probe without moving schedules, delivery or cursors into the ledger.
- **Outcome records** (§Outcome records): an `annotate` of kind `outcome`, with `value` and `checked`.
- **Replay that says what it does not know** ([spec/PROTOCOL.md](spec/PROTOCOL.md) §Replay): a row is admitted or it changes nothing and is reported. State is returned with `as_of_head`, `as_of_time`, `reader_rules` and a closed list of gaps. The as-of time is an input, because a lease is live or ended only against a time.
- **Reader rules** (§Reader rules), version 2.5, and **regime, profile and governance markers** ([spec/LEDGER.md](spec/LEDGER.md) §Regime, profile and governance markers). `regime` generalises `lane_cutover`; `op_refused` records an operation a writer refused.
- **Conformance items 14 to 19** ([spec/PROTOCOL.md](spec/PROTOCOL.md) §Conformance).
- **Reference replay** (`tools/replay_state.py`) and an example ledger (`examples/acceptance-ledger.jsonl`). The reference verifier reports regime markers and reads one that closes the unhashed lane as a cutover.

### Changed: independent support
- **Independent support** ([spec/TRUST.md](spec/TRUST.md) §Effective Confidence): a signal's lineage edges are its `trace.parent` entries and its `cites`, `extends` and `refines` relations, and its lineage roots are the signals without lineage edges that those edges lead back to; an ID that does not resolve is its own root. A citer brings to A only the roots A does not already have, and A's support is the union of what its citers bring. What citations contribute to effective confidence depends only on the number of distinct roots in that support: a citation alone changes nothing, and any number of signals derived from one root count once. This replaces reinforcement. A citation count (`cited_by`) MAY be reported as a measure of use and MUST NOT be folded into confidence. The reference computation (`tools/support_roots.py`) implements it.
- **Trust events** ([spec/TRUST.md](spec/TRUST.md) §Trust Events): `support_added` replaces `citation_added` and `reinforcement_update`. Events written under v2.3 or earlier may record increases from citation alone; readers recompute effective confidence and do not rewrite them.
- **Conformance** ([spec/TRUST.md](spec/TRUST.md) §Conformance): an implementation that supports trust MUST treat `trace.parent` and `cites`, `extends` and `refines` relations as lineage edges, count support by distinct lineage roots, and never raise effective confidence from a citation alone.
- **Summaries:** the confidence tables in the README and [spec/PROTOCOL.md](spec/PROTOCOL.md) §Trust, the trust paragraph of [spec/OKF.md](spec/OKF.md) and the workflow example no longer say that citations raise confidence.

### Added: principles that say what holds them
- **Genesis Key 1.1, `principles`** ([spec/GENESIS.md](spec/GENESIS.md) §principles): an optional section that adopts a bundle of the owner's principles at a digest. It is declarative, and it is delivered to agent sessions with the holding each principle can establish.
- **OKF `x-mentu` 0.2, `held_by`** ([spec/OKF.md](spec/OKF.md) §Held by): what holds a document's statement. The kinds are `gate`, `constraint` (a Genesis Key path) and `monitor` (a Monitor Protocol monitor). A document without it is declared only.
- **One `governance` marker.** The pin of a governing key carries `digest` and `mode`, and, when it replaces an earlier pin, `previous`, `revision` and `reason`.

### Corrections (no change in meaning)
- The chain is described by the ledger head a row was appended after, in place of "the one before it" (PROTOCOL.md, LEDGER.md, README, the workflow example). Canonical ancestry has been normative since v2.2.
- Six invariants, five of them required; the README lists the sixth.
- `partially_verified` is in the ledger's field table.
- `reopen` returns to `claimed` (to `open` when nobody holds the commitment) in both diagrams, which now also show `release` and the direct close. EXECUTION.md no longer names a `reopened` state.
- `compute_state` stores the evidence of a submission.
- **The hash input.** PROTOCOL.md said the hash excludes `hash` and `prevHash`; LEDGER.md, the verifier and every existing ledger set both to the empty string and keep the keys. PROTOCOL.md now says what LEDGER.md says, and LEDGER.md is normative. An implementation written from PROTOCOL.md alone computed hashes the verifier rejects, and should check.
- No key inside a signal may be named `hash` or `prevHash` other than the two envelope fields; a digest inside a payload is written under `digest`.

### Left for a later version
- Attested authority and the reading of `human_verified` (the label's meaning is unchanged here).
- Approvals bound to the submission they accept.
- Supersession and demotion of signals, an order bound beyond the writer, and a named trust function.
- A profile for governed ledgers. The `profile` marker exists; the specification defines no ledger profile.

### Repository
- Tests for the support computation (`tests/test_support_roots.py`): paired histories with equal citation counts and different numbers of independent roots, on which the v2.3 rule, counting citations, and this one disagree.
- Tests for the replay and the example ledger (`tests/test_replay_state.py`). The example is built by the tests, so it cannot drift from the rules.

## v2.3 — 2026-09-24 (verdicts that state what they checked)

Closes three gaps found by a component audit (2026-09-22): a
verifier that called a rewired chain valid, a trust label that did not
separate failed tests from missing ones, and governance that accepted
references to rows that do not exist. The hash algorithm and the ledger
format are unchanged; every v2.2 ledger remains readable.

### Changed
- **Verification verdict** ([spec/LEDGER.md](spec/LEDGER.md) §Verdict and coverage): a verifier places every hashed row as canonical, branch or detached, reports the counts, and returns `verified`, `incomplete` or `failed` under a named profile (`v2.2` default, `strict`). Detached rows make the verdict `incomplete` (exit 2), not valid. The reference verifier (`tools/verify_ledger.py`) implements it; `--profile strict` refuses branches too. Content hashes still exclude `prevHash`, so no profile detects a rewrite that keeps every row placed; the spec says so.
- **Trust labels** ([spec/TRUST.md](spec/TRUST.md) §Verification Levels): tests are `tests:pass`, `tests:fail` or `tests:no_evidence`; only a passing test report can yield `machine_verified`, a failing one yields `unverified`, and none yields at most `partially_verified`. Earlier `machine_verified` records carrying `tests:inferred_from_build` read as `partially_verified`.
- **References and ownership** ([spec/PROTOCOL.md](spec/PROTOCOL.md) §Invariants): evidence IDs in the ledger's namespace must resolve (`E_REF_NOT_FOUND`); other namespaces are recorded, not resolved. Only the owner may `submit`.

### Renamed
- **The Commitment Protocol.** The specification is named for what it does, an accountability ledger for agent work, rather than after an implementation. `spec/PROTOCOL.md` was titled "The Mentu Protocol" while this README said "The Commitment Protocol"; both now say the latter, and the name's lineage in the multi-agent-systems literature on commitments is credited. Mentu is one implementation. Paths such as `.mentu/ledger.jsonl` and commands such as `mentu claim` are described as Mentu's, not as part of the protocol. The `x-mentu` OKF extension key is unchanged, so existing bundles stay valid. The repository moved from `mentu-ai/protocol` to `mentu-ai/commitment-protocol`; GitHub redirects the old address. Earlier entries below keep the names they were written with.
- **Conformance:** an implementation stores the ledger at a location it documents. It no longer MUST use `.mentu/ledger.jsonl`.
- **README:** the invariant "every `prevHash` matches the prior `hash`" now matches LEDGER.md: a `prevHash` resolves to an earlier hashed row, and a verifier states which rows the chain places.
- **Reference verifier:** it requires an explicit path. It no longer defaults to `~/.mentu/ledger.jsonl`, which pointed a first run at a live ledger.

### Repository
- Tests for the reference verifier (`tests/`, synthetic chains for each verdict and exit code) and a CI workflow that runs them and verifies the sample ledger.
- `CITATION.cff`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` and `SECURITY.md`. Releases are tagged from v2.2 on.

## v2.2 — 2026-07-05 (protocol & ledger hardening)

Extends truth-by-replay from the commitment plane to the execution plane and
closes the ledger chain's two measured integrity holes. Backward compatible:
every v2.0/v2.1 ledger remains valid; new signal kinds and invariants are
additive and the hash algorithm is unchanged.

### Added
- **Chain integrity, canonical-ancestry** ([spec/LEDGER.md](spec/LEDGER.md) §Chain integrity, [spec/INVARIANTS.md](spec/INVARIANTS.md) §2): a `prevHash` is sound when it resolves to *any* earlier hashed row (not only the adjacent line). Rows classify as canonical/skip-link, genesis/import anchor, fork (concurrency artifact, non-fatal), break (missing ancestor, `E_CHAIN_BROKEN`), or out-of-chain lane. The reference verifier (`tools/verify_ledger.py`) was reconciled to this definition — on the live 12,186-signal ledger it now reports 0 breaks + 62 forks instead of 109 false "breaks", still 100% content integrity.
- **Typed chain markers** — `session_anchor` (documents an intentional re-anchor; head recorded in `semantic.entities[0]`) and `lane_cutover` (unhashed rows after it are chain violations). Emitted through the hashed merkle path via `mentu ledger anchor` / `mentu ledger cutover`.
- **Invariant 6 — Inputs Are Events** ([spec/INVARIANTS.md](spec/INVARIANTS.md) §6, [spec/EXECUTION.md](spec/EXECUTION.md) §Step): content injected into an execution primitive (starting with mid-run steer messages) MUST be recorded as a signal before consumption. New `steer_message` kind. The engine now writes the full steer text as a hashed ledger signal at both the sequence-step and loop-beat drain boundaries before folding it into context — a steered run is now auditable and replayable, not just counted.
- **Execution lane** ([spec/LEDGER.md](spec/LEDGER.md) §Execution Lane): new `model_call` / `tool_call` kinds record the engine's in-process model/tool calls as content-addressed events — `request_hash` over the canonical request keys a response blob at `.mentu/cache/model-responses/<hash>.json`; only the hash + `response_digest` enter the (chain-anchored) CIR signal, linked by `run_id` + step. The semantic gate and completion verifier are instrumented. Coverage boundary documented: a step's delegated child-agent process makes its own calls, which are out of lane (no child-process interception). Default on; `MENTU_NO_CALL_LANE=1` opts out.
- **Verification-replay** ([spec/PROTOCOL.md](spec/PROTOCOL.md) §Conformance / Run replay, new error `E_REPLAY_DIVERGED`): `mentu runs replay <runId> [--strict]` walks a run's recorded call lane and content-addressed blobs. Permissive reports coverage; strict recomputes each blob's digest against the recorded `response_digest` and exits non-zero at the first divergence (missing or mutated blob), naming the call. Read-only; a green strict replay is a proof about the recording's integrity and the mechanism that polices determinism. Wired as a non-blocking sequence-end advisory.
- **Fork lineage anchored in the chain** ([spec/LEDGER.md](spec/LEDGER.md) §Fork Lineage, [spec/EXECUTION.md](spec/EXECUTION.md) §Parallel): new `fork` kind records `{parent_run_id, fork_at_step, prefix_head_hash}` where `prefix_head_hash` is the chain head the fork branched from. Fork ancestry is now cryptographically verifiable against the shared chain, not mutable beacon metadata that can drift.
- **Projections discipline** ([spec/PROTOCOL.md](spec/PROTOCOL.md) §Projections): cached state is conformant only as a content-keyed projection that is discarded on key mismatch — the Sacred Invariant now names this explicitly. Fixes the stale-step-cache hazard: `StepStatus.cacheKey` records the inputs a completed step folds from, and resume + fork inheritance reuse a prior result only when a freshly recomputed key matches. Reuse by label alone is now non-conformant; pre-v2.2 keyless statuses re-run (the one-time migration cost).

- **Call-lane chain anchor** ([spec/LEDGER.md](spec/LEDGER.md) §Execution Lane): at sequence end a `call_lane` annotation carrying `manifest_sha256` anchors the run's out-of-chain manifest in the merkle chain; strict replay verifies the manifest against the anchor. Retention note added (blobs/manifests age-prunable; vacuum-cadence wiring is a named follow-up).

### Fixed
- **Concurrency-fork root cause** (engine `Ledger.appendPermissionless`): the append lock is now keyed by the symlink-*resolved* real ledger path, so all workspaces sharing one physical ledger contend on one lock. Per-symlink locking was the root cause of 108 historical chain forks.
- **Hook lane closed for real**: the three repo hook sources that still appended raw unhashed rows (`session-end.sh`, `pre-compact.sh`, `post-compact.sh`) now route through `mentu cir capture --ledger-anchor` (hashed merkle path); MCP telemetry moved off the signal ledger to `.mentu/mcp-telemetry.jsonl`; the `lane_cutover` marker is live (unhashed rows after it are chain violations).

## v2.1 — 2026-06-13

### Added
- **OKF profile** ([spec/OKF.md](spec/OKF.md)): the Open Knowledge Format (Andrej Karpathy's *LLM Wiki* and Google Cloud's *Open Knowledge Format*) with the `x-mentu` profile, which maps portable knowledge bundles onto the protocol's signal graph. Identity (`ns:type.slug`), trust (`level`/`decay`), five typed relations (`extends`, `supersedes`, `reinforces`, `constrains`, `balances_with`) mapping to protocol edges, and machine-readable twins.
- **Projection**: non-mutating, lossless import of a corpus that already uses its own frontmatter schema, deriving a parallel OKF bundle without rewriting the source.

## v2.0 — 2026-04-02

### Added
- **EpistemicSignal**: Unified signal type replaces Memory + Commitment as separate objects
- **Merkle chain**: SHA-256 hash chaining from genesis (64 zeros). Every signal links to the one before it.
- **Trust computation**: Seven-weight mechanical model, three confidence values (asserted, effective, current), temporal decay
- **Execution algebra**: Ten composable primitives (Step, Formula, Pipeline, Parallel, Compound, Adversarial, Convergent, Temporal, Sentinel, Substrate)
- **Typed relations**: `cites`, `extends`, `contradicts`, `refines` between signals
- **Observation levels**: `explicit`, `deductive`, `inductive`, `contradiction`
- **Semantic context**: Entities, intent, and domain tags on any signal
- **Sync scope**: `local`, `anonymous`, `full`, `cloud` per signal
- **Epistemic trace**: Parent/child causal links with causal depth
- **Invariants spec**: Append-only, Merkle integrity, citation gate (K1), mechanical trust, read-before-act
- **Trust spec**: Full specification of the seven-weight model and confidence lifecycle
- **Execution spec**: Ten primitives, composition algebra, embedding principle
- **CHANGELOG**: This file

### Changed
- **Operations**: Twelve → nine. `link`, `dismiss`, `triage` become annotation kinds.
- **Signal envelope**: Now includes `hash`, `prevHash`, `workspace`, optional `semantic`, `trust`, `trace`, `relations`, `observationLevel`, `sourceIds`, `syncScope`
- **Genesis Key**: Promoted from Draft to v1.0 Stable. Added `trust` section for weight overrides.
- **Agent instructions**: Added citation requirements, epistemic awareness, trust guidance
- **Sample ledger**: Full v2.0 signals with real SHA-256 hash chain
- **Workflow example**: Shows trust computation, hash chain growth, citation

### Backward Compatibility
- v1.0 ledgers are valid v2.0 ledgers. Missing fields default to null/empty.
- v1.0 operations `link`, `dismiss`, `triage` accepted as `annotate` with corresponding kind.
- `hash` and `prevHash` must be computed on v1.0 import.

## v1.0 — 2025-12-31

- Initial release
- Twelve operations: capture, commit, claim, release, close, annotate, submit, approve, reopen, link, dismiss, triage
- Two objects: Memory, Commitment
- JSONL ledger format
- Genesis Key (Draft)
- Agent instruction template
