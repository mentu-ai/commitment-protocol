# Genesis Key

**Version**: 1.1
**Status**: 1.0 is stable; 1.1 adds the optional `principles` section

---

## Overview

The Genesis Key is an optional workspace constitution. It defines who owns the workspace, who can do what, and what requires approval.

**Location**: documented by the implementation (Mentu uses `.mentu/genesis.key`)
**Format**: YAML

---

## When to Use

**Without Genesis Key**: Anyone can do anything. No permissions. No constraints. Good for personal projects.

**With Genesis Key**: Boundaries become constitutional. Actors have roles. Operations have requirements. Good for teams.

---

## Schema

```yaml
# Identity
identity:
  name: "Acme Corp Engineering"
  owner: "human:rashid"
  created: "2026-04-02"

# Actors
actors:
  - id: "human:rashid"
    role: admin
  - id: "human:alice"
    role: contributor
  - id: "agent:claude"
    role: agent
  - id: "agent:*"
    role: agent

# Permissions
permissions:
  admin:
    - "*"
  contributor:
    - capture
    - commit
    - claim
    - release
    - close
    - annotate
    - submit
  agent:
    - capture
    - claim
    - release
    - submit
    - annotate
  reviewer:
    - approve
    - reopen

# Constraints
constraints:
  claim:
    require_claim: true
  close:
    require_evidence: true

# Trust weights (override defaults)
trust:
  weights:
    exit_code: 0.20
    test_pass_rate: 0.20
    context_utilization: 0.20
    loop_complete: 0.15
    duration_reasonable: 0.10
    no_errors: 0.10
    evidence_depth: 0.05
  decay:
    default_half_life_days: 90

# Validation tiers
validation:
  tiers:
    tier_1:
      auto_close: true
      validators: [technical]
    tier_2:
      auto_close: true
      review_window: 24h
      validators: [technical, safety]
    tier_3:
      auto_close: false
      require_human: true
      validators: [technical, safety, intent]

  classification:
    - match: { tags: [routine] }
      tier: tier_1
    - match: { tags: [new-pattern, migration] }
      tier: tier_2
    - match: { tags: [security, financial, production] }
      tier: tier_3
    - default: tier_2

# Federation
federation:
  enabled: false
  sync_target: "https://mentu.ai"
  workspaces: []
```

---

## Sections

### identity

Who owns this workspace.

```yaml
identity:
  name: "Project Name"
  owner: "human:rashid"
  created: "2026-04-02"
  description: "A brief description"
```

### actors

Who can operate in this workspace.

```yaml
actors:
  - id: "human:rashid"
    role: admin
  - id: "agent:claude"
    role: agent
  - id: "agent:*"         # Wildcard for any agent
    role: agent
  - id: "*"               # Wildcard for anyone
    role: contributor
```

### permissions

What each role can do. Operations reference the nine v2.0 operations.

```yaml
permissions:
  admin:
    - "*"                 # All operations
  contributor:
    - capture
    - commit
    - claim
    - release
    - close
    - annotate
    - submit
  agent:
    - capture
    - claim
    - release
    - submit             # Agents submit, don't close directly
    - annotate
  reviewer:
    - approve
    - reopen
```

### constraints

Rules that must be satisfied.

```yaml
constraints:
  claim:
    require_claim: true

  close:
    require_evidence: true

  commit:
    require_tags: true

  security:
    require_approval: true
    approvers: [human:*]
```

### trust

Override default trust computation weights. Weights MUST sum to 1.0.

```yaml
trust:
  weights:
    exit_code: 0.25
    test_pass_rate: 0.25
    context_utilization: 0.15
    loop_complete: 0.10
    duration_reasonable: 0.10
    no_errors: 0.10
    evidence_depth: 0.05
  decay:
    default_half_life_days: 90
```

See [TRUST.md](./TRUST.md) for the full trust computation model.

### validation

Tiered review requirements.

```yaml
validation:
  tiers:
    tier_1:
      auto_close: true
      validators: [technical]

    tier_2:
      auto_close: true
      review_window: 24h
      validators: [technical, safety]

    tier_3:
      auto_close: false
      require_human: true
      validators: [technical, safety, intent]

  classification:
    - match: { tags: [routine] }
      tier: tier_1
    - match: { tags: [database, external-api] }
      tier: tier_2
    - match: { tags: [security, financial] }
      tier: tier_3
    - default: tier_2
```

### federation

Multi-workspace coordination.

```yaml
federation:
  enabled: true
  sync_target: "https://mentu.ai"
  workspaces:
    - "acme-corp/frontend"
    - "acme-corp/backend"
    - "acme-corp/mobile"
```

### principles

Optional (1.1). Adopts a bundle of the owner's principles, at a digest. The principles themselves are
OKF documents of type `Constitutional Principle`, each saying what holds it (`x-mentu.held_by`, see
[OKF.md](./OKF.md)). The key only adopts them.

```yaml
principles:
  bundle: "docs/principles"   # relative to the workspace root
  sha256: "ed31d485…"         # the bundle digest
```

The digest is the SHA-256 of the bundle's manifest. The manifest has one line for every `.md` file in
the bundle, sorted by bundle-relative path, in the form `shasum -a 256` prints:
`<sha256 of the file>  <path>`.

- **Declarative.** The section changes no permission, constraint, validation or trust outcome.
- **Adopted at a digest.** If the bundle no longer matches the digest, nothing in it is adopted, and a
  reader says so.
- **Delivered with its holding.** An implementation that starts agent sessions SHOULD present the
  adopted principles at session start. It shows each with the holding it can establish, never more.
  A principle whose holder it cannot resolve is shown as declared.
- **Amended like the rest of the key.** Changing a principle changes the digest, and so the key.
  An implementation that pins the key's hash needs a new pin before it accepts operations again.
  The pin is an `annotate` signal of kind `governance`
  ([LEDGER.md](./LEDGER.md) §Regime, profile and governance markers). When it replaces an earlier pin
  it SHOULD also carry:
  - `previous`, the digest it replaces;
  - `revision`, the verb: `promote`, `demote`, `narrow`, `coarsen`, `suspend`, `retract` or `restate`;
  - `reason`.

---

## Enforcement

When Genesis Key is present:

1. **Permission check** — Is actor allowed to perform this operation?
2. **Constraint check** — Are all constraints satisfied?
3. **Validation check** — Does this require review?

Operations failing these checks return:
- `E_PERMISSION_DENIED` — Actor lacks permission
- `E_CONSTRAINT_VIOLATED` — Constraint not satisfied

---

## Examples

### Personal Project

No Genesis Key needed. Full freedom.

### Small Team

```yaml
identity:
  name: "Team Project"
  owner: "human:lead"

actors:
  - id: "human:*"
    role: contributor
  - id: "agent:*"
    role: agent

permissions:
  contributor:
    - "*"
  agent:
    - capture
    - claim
    - release
    - submit
```

### Enterprise

```yaml
identity:
  name: "Corp Engineering"
  owner: "team:engineering-leads"

actors:
  - id: "human:lead-*"
    role: admin
  - id: "human:*"
    role: contributor
  - id: "agent:*"
    role: agent

permissions:
  admin:
    - "*"
  contributor:
    - capture
    - commit
    - claim
    - release
    - submit
  agent:
    - capture
    - claim
    - submit

constraints:
  close:
    require_evidence: true
  claim:
    require_claim: true

trust:
  weights:
    exit_code: 0.15
    test_pass_rate: 0.30
    context_utilization: 0.15
    loop_complete: 0.10
    duration_reasonable: 0.10
    no_errors: 0.10
    evidence_depth: 0.10
  decay:
    default_half_life_days: 60

validation:
  tiers:
    tier_1:
      auto_close: true
    tier_2:
      auto_close: true
      review_window: 24h
    tier_3:
      auto_close: false
      require_human: true

  classification:
    - match: { tags: [security, compliance] }
      tier: tier_3
    - match: { tags: [production] }
      tier: tier_2
    - default: tier_1

federation:
  enabled: true
  sync_target: "https://corp.mentu.ai"
```

---

## Validation

Genesis Key is validated on:
- initialization with a Genesis Key (in Mentu, `mentu init --genesis`)
- explicit validation (in Mentu, `mentu genesis validate`)
- the first operation after the Genesis Key is modified

Invalid Genesis Key blocks all operations.

---

*Constitutional governance for commitment ledgers.*
