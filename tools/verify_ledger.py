#!/usr/bin/env python3
r"""Reference verifier for the Commitment Protocol ledger (spec/LEDGER.md).

Recomputes each signal's content hash and checks the merkle chain using the SAME
canonicalization the Mentu engine uses (EpistemicSignal.computeContentHash)
AND the same chain semantics the engine's own scanner uses
(Mentu engine: MerkleLedgerLineage.scan).

Content hash — SHA-256 over the signal serialized as JSON with:
  1. `hash` and `prevHash` set to "" — the KEYS ARE RETAINED (Swift zeroes the
     stored values before encoding), not removed;
  2. keys sorted recursively (JSONEncoder .sortedKeys);
  3. no insignificant whitespace (compact separators);
  4. forward slashes escaped as \/ (Swift JSONEncoder default), UTF-8 bytes.
The digest is lowercase hex, 64 chars.

Rows — which line of the file is a row is a rule of the specification (2.5.4), not a
habit of a JSON library: see `read_row`. All the reference tools read a ledger through
it, so they agree on it with each other and under every Python 3 from 3.9 on.

Chain — CANONICAL-ANCESTRY, not naive adjacency. A signal's `prevHash` is sound
if it resolves to the hash of ANY earlier hashed row (the engine links each
append to the head it read under an exclusive lock, tolerating interleaved
unhashed rows and concurrency forks). Therefore:
  - BREAK  = a `prevHash` that resolves to no earlier hashed row (a genuinely
             missing ancestor — tampering or truncation). This is fatal.
  - FORK   = two or more rows sharing one parent hash. Legitimate on a ledger
             shared by concurrent workspaces; reported, never fatal.
  - UNHASHED = the out-of-chain hook lane (rows with no `hash`). Content-
             uncheckable. Grandfathered UNLESS they appear after a `lane_cutover`
             marker (kind == "lane_cutover"), after which they are violations.
  - NO ROW = a line that is not blank and is no row. It is counted apart, and is read
             against the lane as a row with no `hash` is: reported before a cutover,
             a violation after it (2.5.4).
  - session_anchor markers (kind == "session_anchor") document an intentional
             re-anchor and are exempt from break counting.
  - regime markers (kind == "regime", 2.5) declare the reader rules a ledger's
             writers rely on from that row. One whose body says
             `closes_unhashed_lane: true` closes the unhashed lane exactly as a
             lane_cutover does. Every regime marker found is reported.
             A marker is an `annotate` row; a row of another operation that carries
             one of these kinds is no marker (2.5.4).
  - GENESIS/IMPORT ANCHOR = the FIRST hashed row of the file. On an imported or
             rotated ledger it legitimately links to the head of a prior file
             (a hash absent from this one). It is the file's genesis anchor, not
             a break. A missing-ancestor link on any LATER row — once the chain
             is established — is a genuine break.

Coverage (v2.3) — content hashes exclude `prevHash`, so they say nothing about
order. What the chain establishes is which hashed rows the head's ancestry
reaches (CANONICAL), and which others at least branch from it (FORK rows). A
hashed row that does neither sits on a DETACHED segment: every row it links to
is off the ancestry, back to genesis or an unknown hash. Its place in the
history is not established. Rewiring parent pointers without rehashing produces
exactly this, and so does a restarted history; the verifier cannot tell which.

Verdict, under a named profile:
  verified   — no failure, and the chain places every hashed row
               (profile v2.2: on the ancestry or on a branch from it;
                profile strict: on the ancestry, no branches)
  incomplete — no failure, but some hashed rows are detached. Not a pass.
  failed     — any content-hash mismatch, any missing-ancestor break (after the
               genesis anchor), any post-cutover unhashed row or line that is no
               row, or (strict) any branch or detached row.

Exit status: 0 verified, 1 failed, 2 incomplete.

Usage:
  python3 verify_ledger.py PATH       # the ledger to verify; there is no default
  python3 verify_ledger.py --json PATH
  python3 verify_ledger.py --profile strict PATH
"""
import hashlib
import json
import math
import re
import sys

GENESIS = "0" * 64
MAX_DEPTH = 512     # levels of arrays and objects in a row, the row itself being the first


# Which line is a row (spec/LEDGER.md, 2.5.4). Python's `json` accepts more than JSON (NaN,
# Infinity), keeps the last of two members with one name, turns 1e999 into infinity, and
# stops at a depth and at a length of number that depend on its version. What another
# reader would read another way, or not at all, is refused here, so that nothing about a
# line is left to the library or to the interpreter.
_NESTING = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*(?:"|\\?\Z)|[\[\]{}]', re.DOTALL)    # a string, or a bracket
_SURROGATE = re.compile(r"\\u[dD][89a-fA-F]")


def _members(pairs):
    members = dict(pairs)
    if len(members) != len(pairs):
        raise ValueError("a name twice in one object")
    return members


def _finite(token):
    if not token.isascii() or math.isinf(float(token)):
        raise ValueError("a number that no double holds")
    return token


def _refused(token):
    raise ValueError(f"{token} is not JSON")


_decoder = json.JSONDecoder(object_pairs_hook=_members, parse_constant=_refused,
                            parse_float=lambda token: float(_finite(token)),
                            parse_int=lambda token: int(_finite(token)))


def _depth(text):
    """How deep the arrays and objects of a JSON text nest."""
    depth = deepest = 0
    for found in _NESTING.finditer(text):
        if found.group() in ("[", "{"):
            depth += 1
            deepest = max(deepest, depth)
        elif found.group() in ("]", "}"):
            depth -= 1
    return deepest


def read_row(line):
    """The row that a line holds, or None when the line is no row. `line` is bytes.

    A row is one JSON object (RFC 8259) that every reader reads the same: valid UTF-8 and
    no byte order mark, no name twice in one object, no surrogate without its pair, every
    number finite as a double, and at most MAX_DEPTH levels. Integers keep every digit."""
    try:
        text = line.decode("utf-8")
        if text.count("[") + text.count("{") > MAX_DEPTH and _depth(text) > MAX_DEPTH:
            return None
        row = _decoder.decode(text)
        if _SURROGATE.search(text):
            json.dumps(row, ensure_ascii=False).encode("utf-8")     # one without its pair has no UTF-8
    except ValueError:      # and its kinds: not UTF-8, not JSON, refused above
        return None
    return row if isinstance(row, dict) else None


def read_ledger(path):
    """(line number, row) for every line that is not blank; the row is None for a line that is no row.

    A line ends at a line feed, and at the end of the file. A carriage return ends no line:
    it is white space, as a space and a tab are."""
    with open(path, "rb") as f:
        for lineno, line in enumerate(f, 1):
            if line.strip(b" \t\r\n"):
                yield lineno, read_row(line)


def as_text(value):
    """A field that the specification gives as text. One that holds anything else reads as absent (2.5.4)."""
    return value if isinstance(value, str) else None


def as_name(value):
    """The text of a hash or an ID. An empty one reads as absent (2.5.4)."""
    return as_text(value) or None


def content_hash(signal):
    """Engine-equivalent content hash. Mirrors EpistemicSignal.computeContentHash."""
    obj = dict(signal)
    obj["hash"] = ""
    obj["prevHash"] = ""
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    canonical = canonical.replace("/", "\\/")
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _marker(s):
    """The kind of an `annotate` row. No row of another operation is a marker."""
    p = s.get("payload")
    return as_text(p.get("kind")) if s.get("op") == "annotate" and isinstance(p, dict) else None


def verify(path, profile="v2.2"):
    total = hashed = content_ok = content_bad = unhashed = 0
    canonical_ok = breaks = forks = 0
    unhashed_pre_cutover = unhashed_post_cutover = 0
    unreadable = unreadable_post_cutover = 0    # lines that are no row (2.5.4)
    first_unreadable = None
    first_bad = []
    first_break = []
    seen_hashes = {}        # hash -> first line it appeared on
    parent_children = {}    # prevHash -> count of rows claiming it as parent
    cutover_line = None     # line index of the most recent lane_cutover marker
    regimes = []            # every regime marker (2.5), in file order
    genesis_anchor = None   # {line, prevHash} of the file's first hashed row
    first_hashed_seen = False
    rows = []               # (line, hash, prevHash) of every hashed row, in file order

    for lineno, s in read_ledger(path):
        # Whether the lane was closed before this line. A marker closes the lane for the
        # rows after it, so a marker row itself is read against the lane as it stood: an
        # unhashed marker after an earlier one is a row without a hash after the cutover
        # (2.5.2; before, it moved the cutover to itself and counted as before it).
        lane_was_closed = cutover_line is not None
        if s is None:
            unreadable += 1
            if first_unreadable is None:
                first_unreadable = lineno
            if lane_was_closed:
                unreadable_post_cutover += 1
            continue

        total += 1
        row_hash = as_name(s.get("hash"))
        row_id = as_name(s.get("id"))
        marker = _marker(s)

        if marker == "lane_cutover":
            cutover_line = lineno
        if marker == "regime":
            body = s["payload"].get("regime")
            body = body if isinstance(body, dict) else {}
            closes = body.get("closes_unhashed_lane") is True
            regimes.append({"line": lineno, "id": row_id, "hashed": bool(row_hash),
                            "spec_version": as_text(body.get("spec_version")),
                            "reader_rules_version": as_text(body.get("reader_rules_version")),
                            "closes_unhashed_lane": closes})
            if closes:
                cutover_line = lineno

        if not row_hash:
            unhashed += 1
            if lane_was_closed:
                unhashed_post_cutover += 1
            else:
                unhashed_pre_cutover += 1
            continue

        hashed += 1
        # content integrity
        if content_hash(s) == row_hash:
            content_ok += 1
        else:
            content_bad += 1
            if len(first_bad) < 5:
                first_bad.append({"line": lineno, "id": row_id, "op": as_text(s.get("op"))})

        # canonical-ancestry chain check
        ph = as_text(s.get("prevHash")) or ""
        if ph in (GENESIS, ""):
            canonical_ok += 1  # genesis anchor
        elif ph in seen_hashes:
            canonical_ok += 1  # resolves to an earlier row (canonical or skip-link)
            parent_children[ph] = parent_children.get(ph, 0) + 1
        elif marker == "session_anchor":
            canonical_ok += 1  # documented intentional re-anchor — exempt
        elif not first_hashed_seen:
            # First hashed row of the file: genesis/import anchor, not a break.
            canonical_ok += 1
            genesis_anchor = {"line": lineno, "prevHash": ph[:16]}
        else:
            breaks += 1
            if len(first_break) < 5:
                first_break.append({"line": lineno, "id": row_id, "prevHash": ph[:16]})

        first_hashed_seen = True
        seen_hashes.setdefault(row_hash, lineno)
        rows.append((lineno, row_hash, ph))

    forks = sum(n - 1 for n in parent_children.values() if n > 1)

    coverage = _coverage(rows)
    failed = content_bad > 0 or breaks > 0 or unhashed_post_cutover > 0 or unreadable_post_cutover > 0
    if profile == "strict":
        failed = failed or coverage["fork_rows"] > 0 or coverage["detached_rows"] > 0
    verdict = "failed" if failed else ("incomplete" if coverage["detached_rows"] else "verified")
    return {
        "path": path,
        "signals_total": total,
        "hashed": hashed,
        "unhashed": unhashed,
        "unhashed_pre_cutover": unhashed_pre_cutover,
        "unhashed_post_cutover": unhashed_post_cutover,
        "unreadable_lines": unreadable,
        "unreadable_post_cutover": unreadable_post_cutover,
        "first_unreadable_line": first_unreadable,
        "content_ok": content_ok,
        "content_bad": content_bad,
        "content_integrity": (content_ok / hashed) if hashed else None,
        "chain_canonical_ok": canonical_ok,
        "chain_breaks": breaks,
        "chain_forks": forks,
        "genesis_anchor": genesis_anchor,
        "cutover_present": cutover_line is not None,
        "regimes": regimes,
        "first_bad": first_bad,
        "first_break": first_break,
        "coverage": coverage,
        "profile": profile,
        "verdict": verdict,
        "ok": verdict == "verified",
    }


def placement(rows):
    """Where the chain places each hashed row, relative to the ancestry of the last one.

    rows: (line, hash, prevHash) of every hashed row, in file order.
    Returns {line: "canonical" | "branch" | "detached"}.
    """
    by_hash = {}
    for line, h, _ in rows:
        by_hash.setdefault(h, line)
    prev_of = {line: ph for line, _, ph in rows}
    canonical = set()
    if rows:
        line = rows[-1][0]
        while line is not None and line not in canonical:
            canonical.add(line)
            parent = by_hash.get(prev_of[line])
            line = parent if parent is not None and parent < line else None
    reaches = {line: True for line in canonical}

    def reaches_ancestry(line):
        path = []
        answer = False
        while True:
            if line in reaches:
                answer = reaches[line]
                break
            path.append(line)
            parent = by_hash.get(prev_of[line])
            if parent is None or parent >= line:
                break
            line = parent
        for seen in path:
            reaches[seen] = answer
        return answer

    placed = {}
    for line, _, _ in rows:
        if line in canonical:
            placed[line] = "canonical"
        else:
            placed[line] = "branch" if reaches_ancestry(line) else "detached"
    return placed


def _coverage(rows):
    """Count the rows by where the chain places them."""
    placed = placement(rows)
    detached = [line for line, _, _ in rows if placed[line] == "detached"]
    return {
        "hashed_rows": len(rows),
        "canonical_rows": sum(1 for where in placed.values() if where == "canonical"),
        "fork_rows": sum(1 for where in placed.values() if where == "branch"),
        "detached_rows": len(detached),
        "first_detached_line": detached[0] if detached else None,
        "order_bound_by_content_hash": False,
    }


EXIT = {"verified": 0, "failed": 1, "incomplete": 2}
PROFILES = ("v2.2", "strict")


def main():
    argv = sys.argv[1:]
    if "-h" in argv or "--help" in argv:
        print(__doc__.strip())
        return
    as_json = "--json" in argv
    profile = "v2.2"
    if "--profile" in argv:
        i = argv.index("--profile")
        profile = argv[i + 1] if i + 1 < len(argv) else ""
        del argv[i:i + 2]
    if profile not in PROFILES:
        print(f"unknown profile {profile!r}; valid: {', '.join(PROFILES)}", file=sys.stderr)
        sys.exit(64)
    args = [a for a in argv if a != "--json"]
    if not args:
        print("usage: verify_ledger.py [--json] [--profile v2.2|strict] PATH", file=sys.stderr)
        sys.exit(64)
    path = args[0]
    r = verify(path, profile)
    if as_json:
        print(json.dumps(r, indent=2))
        sys.exit(EXIT[r["verdict"]])
    ci = r["content_integrity"]
    cov = r["coverage"]
    print(f"Ledger: {r['path']}  (profile {r['profile']})")
    print(f"  signals total        : {r['signals_total']}")
    print(f"  hashed / unhashed    : {r['hashed']} / {r['unhashed']}"
          + (f"  (pre/post cutover: {r['unhashed_pre_cutover']}/{r['unhashed_post_cutover']})"
             if r["cutover_present"] else ""))
    print(f"  content hash verified: {r['content_ok']}/{r['hashed']}"
          + (f"  ({100*ci:.2f}%)" if ci is not None else ""))
    if r["content_bad"]:
        print(f"  content MISMATCH     : {r['content_bad']}  e.g. {r['first_bad']}")
    print(f"  chain canonical ok   : {r['chain_canonical_ok']}")
    if r["genesis_anchor"]:
        print(f"  genesis/import anchor: line {r['genesis_anchor']['line']} "
              f"(prevHash {r['genesis_anchor']['prevHash']}… — prior ledger, expected)")
    print(f"  chain breaks         : {r['chain_breaks']} (missing ancestor)"
          + (f"  e.g. {r['first_break']}" if r["chain_breaks"] else ""))
    print(f"  chain forks          : {r['chain_forks']} (concurrency artifact"
          + (", fatal under strict)" if r["profile"] == "strict" else ", non-fatal)"))
    print(f"  placed by the chain  : {cov['canonical_rows']} on the ancestry, "
          f"{cov['fork_rows']} on branches, {cov['detached_rows']} detached"
          + (f" (first at line {cov['first_detached_line']})" if cov["detached_rows"] else ""))
    if r["regimes"]:
        last = r["regimes"][-1]
        print(f"  regime markers       : {len(r['regimes'])}  (latest at line {last['line']}: "
              f"spec {last['spec_version']}, reader rules {last['reader_rules_version']}"
              + (", closes the unhashed lane" if last["closes_unhashed_lane"] else "") + ")")
    else:
        print("  regime markers       : none (the reader rules are the reader's choice)")
    if r["cutover_present"] and r["unhashed_post_cutover"]:
        print(f"  POST-CUTOVER unhashed: {r['unhashed_post_cutover']}  (chain violations)")
    if r["unreadable_lines"]:
        print(f"  lines that are no row: {r['unreadable_lines']}  (first at line {r['first_unreadable_line']}"
              + (f"; {r['unreadable_post_cutover']} after the cutover: chain violations)"
                 if r["unreadable_post_cutover"] else ")"))
    result = {
        "verified": "VERIFIED — content matches and the chain places every hashed row "
                    "(parent links are not covered by content hashes)",
        "incomplete": "INCOMPLETE — not a pass: detached rows have no established order",
        "failed": "LEDGER INTEGRITY FAILED",
    }[r["verdict"]]
    print(f"  RESULT               : {result}")
    sys.exit(EXIT[r["verdict"]])


if __name__ == "__main__":
    main()
