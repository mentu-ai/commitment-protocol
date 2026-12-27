#!/usr/bin/env python3
"""Reference replay for the Commitment Protocol (spec/PROTOCOL.md, Replay, 2.5).

Folds a ledger's rows in append order into the state of each commitment. A row
is either admitted, and changes the state as the specification's table says, or
it is not admitted: then it changes nothing and is reported with the code a
governed writer would have returned.

Every answer says what it rests on: the head and the time it was computed
against, the reader rules, and its gaps. The time is an input, because a lease
is live or ended only against a time.

Which line is a row is said by the specification and read by verify_ledger.py, for
both tools (2.5.4). A line that is no row changes nothing and is counted.

Rows are read as plain JSON objects, so a field this reader does not know is
kept out of the way and never dropped from the ledger. Both spellings in use are
read: the specification's (`payload.target`, a string `payload.evidence`) and the
Mentu engine's (`semantic.entities[0]`, a list). A field that the specification
gives as text and that holds something else is read as absent.

Usage:
  python3 replay_state.py PATH                      # a summary, as of now
  python3 replay_state.py --json PATH               # every commitment
  python3 replay_state.py --as-of 2026-12-07T20:00:00Z --json PATH
  python3 replay_state.py --commitment cmt_e5f6g7h8 --json PATH

Exit status: 0 when the ledger was read; 64 on a usage error. This tool reports
state. It does not verify the chain: run verify_ledger.py for that.
"""
import datetime
import heapq
import importlib.util
import json
import pathlib
import re
import sys

READER_RULES = "2.5"
LEDGER_PREFIXES = ("mem_", "cmt_", "op_", "ann_")

_spec = importlib.util.spec_from_file_location(
    "verify_ledger", pathlib.Path(__file__).resolve().parent / "verify_ledger.py")
verify_ledger = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify_ledger)
as_text, as_name = verify_ledger.as_text, verify_ledger.as_name


# The times this reader reads, whatever Python runs it (2.5.3). Every field is checked
# here and the moment is built from numbers: nothing is left to `datetime.fromisoformat`,
# which reads more forms on some versions of Python than on others (a fraction of one
# digit, an hour of 24, an offset of 60 minutes), so that the same ledger replayed to two
# states. The forms are the ones that function read on every Python 3 from 3.9 on, and a
# fraction of any length:
#   YYYY-MM-DD, then nothing, or one character of any kind and HH[:MM[:SS[.fraction]]],
#   then nothing, `Z`, or an offset +HH:MM[:SS[.ffffff]] (or with `-`).
# A writer writes RFC 3339 (`2026-12-09T12:00:00Z`); the looser forms are read because they
# were read before.
_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_CLOCK = re.compile(r"([0-9]{2})(?::([0-9]{2})(?::([0-9]{2})(?:\.([0-9]+))?)?)?")
_OFFSET = re.compile(r"([+-])([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{6}))?)?")


def parse_time(value):
    """An RFC 3339 UTC time, or None when it cannot be read."""
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    date = _DATE.match(text)
    if not date:
        return None
    year, month, day = (int(part) for part in date.groups())
    hour = minute = second = micro = 0
    zone = datetime.timezone.utc
    rest = text[10:]
    if rest:
        rest = rest[1:]     # one character stands between the date and the time
        signs = [at for at in (rest.find("+"), rest.find("-")) if at >= 0]
        cut = min(signs) if signs else len(rest)
        clock = _CLOCK.fullmatch(rest[:cut])
        if not clock and 0 < cut < len(rest):
            # `fromisoformat` let one character of any kind stand between the clock and an
            # offset (`12:00:00 +00:00`) on every version; it is read here too, so that no
            # ledger read alike everywhere before is read differently now.
            clock = _CLOCK.fullmatch(rest[:cut - 1])
            if clock and clock.group(4):
                return None     # it never let that pass after a fraction
        if not clock:
            return None
        hour, minute, second = (int(part or 0) for part in clock.groups()[:3])
        micro = int(((clock.group(4) or "") + "000000")[:6])     # cut at the microsecond
        if cut < len(rest):
            offset = _OFFSET.fullmatch(rest[cut:])
            if not offset:
                return None
            sign, hours, minutes, seconds, fraction = offset.groups()
            hours, minutes, seconds, fraction = int(hours), int(minutes), int(seconds or 0), int(fraction or 0)
            if hours > 23 or minutes > 59 or seconds > 59:
                return None
            delta = datetime.timedelta(hours=hours, minutes=minutes, seconds=seconds, microseconds=fraction)
            zone = datetime.timezone(-delta if sign == "-" else delta)
    if hour > 23 or minute > 59 or second > 59:
        return None
    try:
        return datetime.datetime(year, month, day, hour, minute, second, micro, tzinfo=zone)
    except ValueError:
        return None


def format_time(moment):
    return moment.astimezone(datetime.timezone.utc).replace(microsecond=0, tzinfo=None).isoformat() + "Z"


def _payload(row):
    payload = row.get("payload")
    return payload if isinstance(payload, dict) else {}


def _target(row):
    """The commitment a row names, in either spelling."""
    payload = _payload(row)
    for key in ("commitment", "target"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    semantic = row.get("semantic")
    if isinstance(semantic, dict):
        entities = semantic.get("entities")
        if isinstance(entities, list) and entities:
            return as_name(entities[0])
    return None


def evidence_refs(payload):
    """Typed references of a row, with legacy strings read by reader rule 2."""
    refs = []
    typed = payload.get("evidence_refs")
    if isinstance(typed, list):
        for ref in typed:
            if isinstance(ref, dict) and isinstance(ref.get("ns"), str) and as_name(ref.get("id")):
                refs.append(dict(ref))
    legacy = payload.get("evidence")
    legacy = [legacy] if isinstance(legacy, str) else (legacy if isinstance(legacy, list) else [])
    known = {(r.get("ns"), r.get("id")) for r in refs}
    for item in legacy:
        if not isinstance(item, str) or not item:
            continue
        ns = "ledger" if item.startswith(LEDGER_PREFIXES) else "untyped"
        if (ns, item) not in known:
            refs.append({"ns": ns, "id": item})
            known.add((ns, item))
    duplicate = payload.get("duplicate_of")
    if isinstance(duplicate, str) and duplicate and ("ledger", duplicate) not in known:
        refs.append({"ns": "ledger", "id": duplicate})
    return refs


def _is_generation(stated, expected):
    """Whether a stated generation is that number: 2 and 2.0 are, "2" and `true` are not."""
    return isinstance(stated, (int, float)) and not isinstance(stated, bool) and stated == expected


class Commitment:
    def __init__(self, row, line):
        self.id = row.get("id")
        self.line = line
        self.state = "open"
        self.holder = None            # who holds it, or held it when it closed
        self.generation = 0
        self.lease_until = None       # text, as written
        self.lease_legacy = False     # set by a regime's legacy_lease_until
        self.holding_claim = None     # id of the holder's latest claim
        self.outcome = None
        self.closed_by = None
        self.close_id = None
        self.close_line = None
        self.close_refs = []
        self.close_ref_lines = []   # for each of close_refs, the line of the row that carries it
        self.submitted = None         # payload of the open submission
        self.inadmissible = []
        self.declines = []
        self.established_by = []      # actors of outcome records with value established
        self.lines = {line}           # every line this answer rests on

    def lease_ended_at(self, moment):
        """Whether the holder's lease had ended at a time. No lease never ends."""
        until = parse_time(self.lease_until)
        return until is not None and moment is not None and moment >= until


def _first_closed_by(row_id, closed):
    """The first of the commitments that closures of one id closed, less those reopened since."""
    while closed and closed[0][1].close_id != row_id:
        heapq.heappop(closed)
    return closed[0][1] if closed else None


def replay(path, as_of=None):
    """Replay a ledger. Returns {"summary": ..., "commitments": [...]}."""
    as_of_given = as_of is not None
    as_of = as_of or datetime.datetime.now(datetime.timezone.utc)

    commitments = {}
    order = []
    closures = {}                 # id of a row that closed -> heap of (line, commitment) it closed
    seen_ids = {}                 # id -> line of the first row that carries it
    hashed_rows = []              # (line, hash, prevHash)
    unhashed_lines = set()
    lane_closed_at = None         # line from which a row without a hash is a violation
    regimes = []
    governed = False
    orphans = []
    violations = []
    head = None
    unreadable = 0

    for line, row in verify_ledger.read_ledger(path):
        if row is None:
            unreadable += 1
            continue

        payload = _payload(row)
        kind = as_text(payload.get("kind"))
        op = as_text(row.get("op"))
        actor = as_text(row.get("actor"))
        row_id = as_name(row.get("id"))
        row_hash = as_name(row.get("hash"))
        moment = parse_time(row.get("ts"))

        def refuse(commitment, code):
            commitment.inadmissible.append({"id": row_id, "op": op, "code": code})

        if row_hash:
            hashed_rows.append((line, row_hash, as_text(row.get("prevHash"))))
            head = row_hash
        else:
            if lane_closed_at is not None:
                # Reader rule 5: after the lane was closed, such a row is not read.
                violations.append({"line": line, "id": row_id, "op": op, "code": "E_CHAIN_BROKEN"})
                target = _target(row) if op != "commit" else None
                if target in commitments:
                    refuse(commitments[target], "E_CHAIN_BROKEN")
                continue
            unhashed_lines.add(line)

        if op == "annotate" and kind == "lane_cutover":
            lane_closed_at = line
        if op == "annotate" and kind == "governance":
            governed = True
        if op == "annotate" and kind == "regime":
            body = payload.get("regime") if isinstance(payload.get("regime"), dict) else {}
            closes = body.get("closes_unhashed_lane") is True
            legacy_until = as_text(body.get("legacy_lease_until"))
            regimes.append({"line": line, "id": row_id,
                            "spec_version": as_text(body.get("spec_version")),
                            "reader_rules_version": as_text(body.get("reader_rules_version")),
                            "closes_unhashed_lane": closes,
                            "legacy_lease_until": legacy_until})
            if closes:
                lane_closed_at = line
            if parse_time(legacy_until) is not None:
                # Reader rule 4: holdings without a lease, from before this marker.
                for held in commitments.values():
                    if held.state in ("claimed", "in_review") and held.lease_until is None:
                        held.lease_until = legacy_until
                        held.lease_legacy = True
                        held.lines.add(line)

        if op == "commit":
            if not row_id:
                # A commitment needs an id to be named by. This row creates nothing.
                orphans.append({"line": line, "id": None, "op": op, "names": None,
                                "code": "E_MISSING_FIELD"})
                continue
            if row_id in seen_ids:
                if row_id in commitments:
                    refuse(commitments[row_id], "E_DUPLICATE_ID")
            else:
                commitments[row_id] = Commitment(row, line)
                order.append(row_id)
            seen_ids.setdefault(row_id, line)
            continue

        if row_id:
            seen_ids.setdefault(row_id, line)

        if op not in ("claim", "release", "submit", "approve", "reopen", "close", "annotate"):
            continue
        target = _target(row)
        if op == "annotate" and kind not in ("progress", "outcome"):
            continue
        c = commitments.get(target)
        if c is None:
            if op == "annotate" and kind == "outcome" and target:
                # An outcome record may name a closure; find its commitment.
                c = _first_closed_by(target, closures.get(target))
            if c is None:
                if op != "annotate":
                    orphans.append({"line": line, "id": row_id, "op": op, "names": target,
                                    "code": "E_REF_NOT_FOUND"})
                continue

        if op == "claim":
            stated = payload.get("generation")
            if c.state == "closed":
                refuse(c, "E_ALREADY_CLOSED")
                continue
            if c.holder is None or c.state == "open":
                expected = c.generation + 1
                if stated is not None and not _is_generation(stated, expected):
                    refuse(c, "E_STALE_GENERATION")
                    continue
                c.state, c.holder, c.generation = "claimed", actor, expected
            elif c.holder == actor:
                if stated is not None and not _is_generation(stated, c.generation):
                    refuse(c, "E_STALE_GENERATION")
                    continue
            else:
                takes_over = as_text(payload.get("takes_over"))
                if c.state != "claimed" or not c.lease_ended_at(moment) or not takes_over:
                    refuse(c, "E_ALREADY_CLAIMED")
                    continue
                expected = c.generation + 1
                if takes_over != c.holding_claim or (stated is not None and not _is_generation(stated, expected)):
                    refuse(c, "E_STALE_GENERATION")
                    continue
                c.holder, c.generation = actor, expected
            c.holding_claim = row_id
            c.lease_until = payload.get("lease_until") if parse_time(payload.get("lease_until")) else None
            c.lease_legacy = False
            c.lines.add(line)

        elif op == "release":
            disposition = as_text(payload.get("disposition"))
            if c.holder == actor and c.state in ("claimed", "in_review"):
                pass
            elif disposition == "refused" and c.state == "open":
                c.declines.append({"id": row_id, "by": actor})
                c.lines.add(line)
                continue
            elif disposition == "expired" and c.state == "claimed" and c.lease_ended_at(moment):
                pass
            else:
                refuse(c, "E_ALREADY_CLOSED" if c.state == "closed" else "E_NOT_OWNER")
                continue
            c.state, c.holder, c.holding_claim = "open", None, None
            c.lease_until, c.lease_legacy, c.submitted = None, False, None
            c.lines.add(line)

        elif op == "annotate" and kind == "progress":
            if c.holder == actor and c.state == "claimed" and parse_time(payload.get("lease_until")):
                c.lease_until = payload["lease_until"]
                c.lease_legacy = False
                c.lines.add(line)

        elif op == "annotate" and kind == "outcome":
            if actor and payload.get("value") == "established" and target in (c.id, c.close_id):
                c.established_by.append(actor)
                c.lines.add(line)

        elif op == "submit":
            if c.state == "closed":
                refuse(c, "E_ALREADY_CLOSED")
            elif c.state != "claimed" or c.holder != actor:
                refuse(c, "E_NOT_OWNER")
            else:
                c.state, c.submitted = "in_review", {"id": row_id, "line": line, "payload": payload}
                c.lines.add(line)

        elif op == "approve":
            if c.state != "in_review":
                refuse(c, "E_ALREADY_CLOSED" if c.state == "closed" else "E_CONSTRAINT_VIOLATED")
            else:
                submitted = c.submitted or {}
                c.state, c.closed_by, c.close_id, c.close_line = "closed", actor, row_id, line
                from_submission = evidence_refs(submitted.get("payload", {}))
                from_approval = evidence_refs(payload)
                c.close_refs = from_submission + from_approval
                # Each reference is resolved against the row that carries it (2.5.2): a
                # submission's references name rows before the submission, not before
                # the approval that closes on them.
                c.close_ref_lines = ([submitted.get("line", line)] * len(from_submission)
                                     + [line] * len(from_approval))
                c.outcome = as_text(payload.get("outcome"))
                c.established_by = []
                c.lines.add(line)
                heapq.heappush(closures.setdefault(row_id, []), (c.line, c))

        elif op == "reopen":
            if c.state not in ("in_review", "closed"):
                refuse(c, "E_CONSTRAINT_VIOLATED")
            else:
                c.state = "claimed" if c.holder else "open"
                c.outcome = c.closed_by = c.close_id = c.close_line = c.submitted = None
                c.close_refs, c.close_ref_lines, c.established_by = [], [], []
                c.lines.add(line)

        elif op == "close":
            if c.state == "closed":
                refuse(c, "E_ALREADY_CLOSED")
            elif not evidence_refs(payload):
                refuse(c, "E_MISSING_FIELD")
            else:
                c.state, c.closed_by, c.close_id, c.close_line = "closed", actor, row_id, line
                c.close_refs = evidence_refs(payload)
                c.close_ref_lines = [line] * len(c.close_refs)
                outcome = as_text(payload.get("outcome"))
                if outcome is None and as_text(payload.get("duplicate_of")):
                    outcome = "duplicate"
                c.outcome = outcome
                c.established_by = []
                c.submitted = None
                c.lines.add(line)
                heapq.heappush(closures.setdefault(row_id, []), (c.line, c))

    placement = verify_ledger.placement(hashed_rows)
    detached_lines = {line for line, where in placement.items() if where == "detached"}

    results = []
    for cid in order:
        c = commitments[cid]
        gaps = []
        if c.lines & unhashed_lines:
            gaps.append("unhashed_rows")
        if c.lines & detached_lines:
            gaps.append("detached_rows")
        if c.inadmissible:
            gaps.append("inadmissible_rows")

        attainment = None
        refs = c.close_refs if c.state == "closed" else []
        if c.state == "closed":
            typed = [r for r in refs if r.get("ns") != "untyped"]
            carried_at = dict(zip(map(id, refs), c.close_ref_lines))
            unresolved_ledger = [r for r in typed if r.get("ns") == "ledger"
                                 and not (r.get("id") in seen_ids
                                          and seen_ids[r["id"]] < carried_at.get(id(r), c.close_line))]
            if any(r.get("ns") == "untyped" for r in refs):
                gaps.append("untyped_refs")
            if unresolved_ledger or any(r.get("ns") != "ledger" for r in typed):
                gaps.append("unresolved_refs")
            if not typed or unresolved_ledger:
                attainment = "unknown"
            elif any(actor not in (c.closed_by, c.holder) for actor in c.established_by):
                attainment = "verified"
            else:
                attainment = "cited"
        if not regimes:
            gaps.append("no_regime_marker")
        if not governed:
            gaps.append("ungoverned")

        if c.state in ("claimed", "in_review") and c.holder is not None:
            lease = "none" if c.lease_until is None else ("ended" if c.lease_ended_at(as_of) else "live")
        else:
            lease = None
        results.append({
            "id": c.id,
            "state": c.state,
            "holder": c.holder,
            "generation": c.generation,
            "lease_until": c.lease_until if lease else None,
            "lease": lease,
            "lease_from_regime": bool(c.lease_legacy) if lease else False,
            "outcome": c.outcome if c.state == "closed" else None,
            "evidence_refs": refs,
            "attainment": attainment,
            "inadmissible": c.inadmissible,
            "declines": c.declines,
            "as_of_head": head,
            "as_of_time": format_time(as_of),
            "reader_rules": READER_RULES,
            "gaps": gaps,
        })

    by_state = {}
    for item in results:
        by_state[item["state"]] = by_state.get(item["state"], 0) + 1
    summary = {
        "path": str(path),
        "reader_rules": READER_RULES,
        "as_of_time": format_time(as_of),
        "as_of_time_given": as_of_given,
        "as_of_head": head,
        "commitments": len(results),
        "by_state": by_state,
        "leases": {key: sum(1 for item in results if item["lease"] == key) for key in ("none", "live", "ended")},
        "with_inadmissible_rows": sum(1 for item in results if item["inadmissible"]),
        "inadmissible_rows": sum(len(item["inadmissible"]) for item in results),
        "orphans": orphans,
        "violations": violations,
        "regimes": regimes,
        "governed": governed,
        "unreadable_lines": unreadable,
    }
    return {"summary": summary, "commitments": results}


def main():
    argv = sys.argv[1:]
    if "-h" in argv or "--help" in argv:
        print(__doc__.strip())
        return
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    as_of = None
    only = None
    for flag in ("--as-of", "--commitment"):
        if flag in argv:
            i = argv.index(flag)
            value = argv[i + 1] if i + 1 < len(argv) else ""
            del argv[i:i + 2]
            if flag == "--as-of":
                as_of = parse_time(value)
                try:
                    readable = as_of is not None and bool(format_time(as_of))
                except OverflowError:       # in UTC it falls outside the years 1 to 9999
                    readable = False
                if not readable:
                    print(f"--as-of needs an RFC 3339 time, got {value!r}", file=sys.stderr)
                    sys.exit(64)
            else:
                only = value
    if len(argv) != 1:
        print("usage: replay_state.py [--json] [--as-of TIME] [--commitment ID] PATH", file=sys.stderr)
        sys.exit(64)
    result = replay(argv[0], as_of)
    if only is not None:
        result["commitments"] = [c for c in result["commitments"] if c["id"] == only]
    if as_json:
        if hasattr(sys.stdout, "reconfigure"):      # JSON is UTF-8, whatever the locale
            sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    s = result["summary"]
    print(f"Ledger: {s['path']}  (reader rules {s['reader_rules']})")
    print(f"  as of                : {s['as_of_time']}"
          + ("" if s["as_of_time_given"] else "  (no --as-of given: the present)"))
    print(f"  head                 : {(s['as_of_head'] or 'none')[:16]}")
    print(f"  commitments          : {s['commitments']}  "
          + ", ".join(f"{k} {v}" for k, v in sorted(s["by_state"].items())))
    print(f"  leases               : {s['leases']['live']} live, {s['leases']['ended']} ended, "
          f"{s['leases']['none']} without a lease")
    print(f"  rows not admitted    : {s['inadmissible_rows']} on {s['with_inadmissible_rows']} commitments")
    print(f"  rows naming no commitment: {len(s['orphans'])}")
    print(f"  rows without a hash after the lane closed: {len(s['violations'])}")
    print(f"  regime markers       : {len(s['regimes'])}"
          + ("" if s["regimes"] else "  (none: the rules applied are this reader's choice)"))
    print(f"  governed             : {'yes' if s['governed'] else 'no'}")
    if s["unreadable_lines"]:
        print(f"  lines that are no row: {s['unreadable_lines']}")


if __name__ == "__main__":
    main()
