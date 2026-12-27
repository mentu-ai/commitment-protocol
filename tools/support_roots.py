#!/usr/bin/env python3
r"""Reference computation of independent support (spec/TRUST.md, 2.5).

A citation records that one signal depends on another. That measures use, not
support. What the ledger can establish about support is how many independent
sources stand behind the signals that cite a signal, so this counts sources,
not citers.

Lineage edges — the IDs in a signal's `trace.parent` and the targets of its
  relations of type `cites`, `extends` and `refines`. A `contradicts` relation
  is not a lineage edge, and no other field is one.
Lineage roots — the signals without lineage edges that a signal's lineage
  edges lead back to. A signal with no lineage edge is its own root. An ID that
  does not resolve to a signal in the ledger is its own root: an external
  source. The walk visits each signal once, so it ends even on a cycle, and a
  cycle that reaches no root contributes none.
Citers — B cites A when one of B's lineage edges names A.
Support — B brings to A only the roots it does not share with A:

    new_roots(B, A) = roots(B) \ roots(A)
    support(A)      = the union of new_roots(B, A) over every B that cites A
                    = roots(every B that cites A) \ roots(A)

The second form is one walk from all the citers together, so a query is linear
in the size of the ledger however many signals cite A.

What citations contribute to A's effective confidence depends only on the
number of distinct roots in support(A). The number of citers (`cited_by`) is a
measure of use, reported beside it and never folded into it.

Usage:
  python3 support_roots.py LEDGER SIGNAL_ID

Prints, as JSON, the signal's roots, its citers, the citation count and the
distinct support roots. Exit status: 0, or 64 on a usage error. SIGNAL_ID need
not be in the ledger: an external source can be cited too.
"""
import importlib.util
import json
import pathlib
import sys

LINEAGE_RELATIONS = ("cites", "extends", "refines")

_spec = importlib.util.spec_from_file_location(
    "verify_ledger", pathlib.Path(__file__).resolve().parent / "verify_ledger.py")
verify_ledger = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify_ledger)


def load(path):
    """Signals by ID, in ledger order. If an ID repeats, its first row is the signal."""
    ledger = {}
    for _, row in verify_ledger.read_ledger(path):     # which line is a row: LEDGER.md, 2.5.4
        if row is not None and verify_ledger.as_name(row.get("id")):
            ledger.setdefault(row["id"], row)
    return ledger


def lineage_edges(signal):
    """The IDs a signal derives from: `trace.parent`, then cites/extends/refines targets."""
    trace = signal.get("trace")
    parents = trace.get("parent") if isinstance(trace, dict) else None
    if not isinstance(parents, list):
        parents = [parents]     # one ID as text; anything else is passed over below
    edges = [p for p in parents if isinstance(p, str) and p]
    relations = signal.get("relations")
    for r in relations if isinstance(relations, list) else []:
        if isinstance(r, dict) and r.get("type") in LINEAGE_RELATIONS:
            # 2.5.1: `targetId`, or `target` where a writer has always used that name.
            target = r.get("targetId")
            if not (isinstance(target, str) and target):
                target = r.get("target")
            if isinstance(target, str) and target:
                edges.append(target)
    return list(dict.fromkeys(edges))


def roots(ledger, *signal_ids):
    """Lineage roots of one or more signals (for several, the union of their roots).

    Each signal is visited once, so a cycle ends the walk."""
    found, seen, stack = set(), set(signal_ids), list(signal_ids)
    while stack:
        sid = stack.pop()
        signal = ledger.get(sid)
        edges = lineage_edges(signal) if signal is not None else []
        if not edges:
            found.add(sid)  # no lineage edge, or not in the ledger: a root
            continue
        for parent in edges:
            if parent not in seen:
                seen.add(parent)
                stack.append(parent)
    return found


def citers(ledger, target):
    """IDs of the signals that cite target (one of their lineage edges names it), in ledger order."""
    return [sid for sid, s in ledger.items() if target in lineage_edges(s)]


def new_roots(ledger, citer, target):
    """The roots citer brings to target: those of its roots that target does not have."""
    return roots(ledger, citer) - roots(ledger, target)


def support(ledger, target):
    """The distinct roots brought to target by all the signals that cite it."""
    return roots(ledger, *citers(ledger, target)) - roots(ledger, target)


def report(ledger, signal_id):
    cited = citers(ledger, signal_id)
    brought = support(ledger, signal_id)
    return {
        "signal": signal_id,
        "in_ledger": signal_id in ledger,
        "roots": sorted(roots(ledger, signal_id)),
        "citers": cited,
        "cited_by": len(cited),
        "support_roots": sorted(brought),
        "support": len(brought),
    }


def main():
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__.strip())
        return
    if len(args) != 2:
        print("usage: support_roots.py LEDGER SIGNAL_ID", file=sys.stderr)
        sys.exit(64)
    print(json.dumps(report(load(args[0]), args[1]), indent=2))


if __name__ == "__main__":
    main()
