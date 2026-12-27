"""Tests for the reference support computation (spec/TRUST.md, Independent Support).

The histories come in pairs with the same number of citations and a different
number of independent roots. Counting citations, the v2.3 rule, scores each
pair alike. Counting roots must not.
"""
import importlib.util
import json
import pathlib
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "support_roots.py"
SAMPLE = ROOT / "examples" / "sample-ledger.jsonl"
spec = importlib.util.spec_from_file_location("support_roots", TOOL)
support_roots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(support_roots)


def signal(sid, parents=(), relations=()):
    """A capture with the given lineage. Support reads no hashes, so none are computed."""
    row = {"id": sid, "op": "capture", "ts": "2026-09-27T00:00:00Z", "actor": "human:test",
           "workspace": "test", "hash": "", "prevHash": "",
           "payload": {"body": f"signal {sid}", "kind": "observation"}}
    if parents:
        row["trace"] = {"parent": list(parents)}
    if relations:
        row["relations"] = [{"type": kind, "targetId": target} for kind, target in relations]
    return row


def ledger(*rows):
    return {row["id"]: row for row in rows}


def restatements(n=10):
    """History (a): A, and n signals whose only lineage edge is A."""
    return ledger(signal("A"), *(signal(f"copy{i}", ["A"], [("cites", "A")]) for i in range(n)))


def one_root(n=10):
    """History (c): A, an observation X, and n citers of A, each derived from its own restatement of X."""
    rows = [signal("A"), signal("X")]
    for i in range(n):
        rows += [signal(f"x{i}", ["X"]), signal(f"B{i}", ["A", f"x{i}"], [("cites", "A")])]
    return ledger(*rows)


def distinct_roots(n=10):
    """The pair of (a) and (c): A, n independent observations, and one citer of A from each."""
    rows = [signal("A")]
    for i in range(n):
        rows += [signal(f"X{i}"), signal(f"B{i}", ["A", f"X{i}"], [("cites", "A")])]
    return ledger(*rows)


def old_rule(led, target):
    """TRUST.md v2.3: each citation raised A, and further citations compounded the rise.

    It counts the signals that name A in `trace.parent` or in a `cites` relation."""
    count = 0
    for row in led.values():
        parents = row.get("trace", {}).get("parent", [])
        cited = [r["targetId"] for r in row.get("relations", []) if r["type"] == "cites"]
        count += target in parents or target in cited
    return count


def new_rule(led, target):
    """TRUST.md 2.5: only the number of distinct roots in A's support can raise it."""
    return len(support_roots.support(led, target))


def run_tool(*args):
    """The command line, under a timeout: a walk that never ends fails instead of hanging."""
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, timeout=60)


def report_on(rows, signal_id):
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "ledger.jsonl"
        path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
        done = run_tool(str(path), signal_id)
    if done.returncode != 0:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class PairedHistoryTests(unittest.TestCase):
    def test_a_restatements_are_use_not_support(self):
        led = restatements()
        self.assertEqual(support_roots.support(led, "A"), set())
        self.assertEqual(len(support_roots.citers(led, "A")), 10)
        self.assertEqual(old_rule(led, "A"), 10)
        self.assertNotEqual(old_rule(led, "A"), new_rule(led, "A"))

    def test_b_a_citer_brings_its_independent_observation(self):
        led = ledger(signal("A"), signal("X"), signal("B", ["A", "X"]))
        self.assertEqual(support_roots.new_roots(led, "B", "A"), {"X"})
        self.assertEqual(support_roots.support(led, "A"), {"X"})

    def test_c_citers_derived_from_one_root_count_once(self):
        led = one_root()
        self.assertEqual(support_roots.support(led, "A"), {"X"})
        self.assertEqual(old_rule(led, "A"), 10)
        self.assertNotEqual(old_rule(led, "A"), new_rule(led, "A"))

    def test_d_citers_derived_from_two_roots_count_twice(self):
        rows = [signal("A"), signal("X"), signal("Y")]
        rows += [signal(f"BX{i}", ["A", "X"]) for i in range(5)]
        rows += [signal(f"BY{i}", ["A", "Y"]) for i in range(5)]
        self.assertEqual(support_roots.support(ledger(*rows), "A"), {"X", "Y"})

    def test_e_a_cites_relation_alone_is_a_lineage_edge(self):
        led = ledger(signal("A"), signal("B", relations=[("cites", "A")]))
        self.assertEqual(support_roots.roots(led, "B"), {"A"})
        self.assertEqual(support_roots.citers(led, "A"), ["B"])
        self.assertEqual(support_roots.support(led, "A"), set())

    def test_f_an_unresolved_id_is_its_own_root(self):
        ext = "doi:10.0000/external"
        led = ledger(signal("A"), signal("B", ["A", ext]), signal("C", ["A", ext]))
        self.assertEqual(support_roots.roots(led, ext), {ext})
        self.assertEqual(support_roots.roots(led, "B"), {"A", ext})
        self.assertEqual(support_roots.support(led, "A"), {ext})

    def test_g_a_cycle_ends_and_brings_nothing(self):
        # A names B and ten R signals as parents, and each of them names A back.
        rows = [signal("A", ["B"] + [f"R{i}" for i in range(10)]), signal("B", ["A"])]
        rows += [signal(f"R{i}", ["A"]) for i in range(10)]
        out = report_on(rows, "A")
        self.assertEqual(out["roots"], [])
        self.assertEqual(out["cited_by"], 11)
        self.assertEqual(out["support"], 0)

    def test_the_old_rule_scores_each_pair_alike_and_support_does_not(self):
        independent = distinct_roots()
        self.assertEqual(new_rule(independent, "A"), 10)
        for duplicated in (restatements(), one_root()):
            self.assertEqual(old_rule(duplicated, "A"), old_rule(independent, "A"))
            self.assertNotEqual(new_rule(duplicated, "A"), new_rule(independent, "A"))


class LineageTests(unittest.TestCase):
    def test_extends_and_refines_are_lineage_edges(self):
        for kind in ("extends", "refines"):
            led = ledger(signal("A"), signal("X"), signal("B", ["X"], [(kind, "A")]))
            self.assertEqual(support_roots.citers(led, "A"), ["B"])
            self.assertEqual(support_roots.support(led, "A"), {"X"})

    def test_a_relation_named_target_is_read_as_targetId(self):
        # 2.5.1: some writers have always written `target`; the name is under their rows' hashes.
        b = signal("B")
        b["relations"] = [{"type": "cites", "target": "A"}]
        led = ledger(signal("A"), b)
        self.assertEqual(support_roots.lineage_edges(b), ["A"])
        self.assertEqual(support_roots.citers(led, "A"), ["B"])
        self.assertEqual(support_roots.lineage_edges(b),
                         support_roots.lineage_edges(signal("B", relations=[("cites", "A")])))

    def test_targetId_is_read_first_when_a_row_carries_both_names(self):
        b = signal("B")
        b["relations"] = [{"type": "cites", "targetId": "A", "target": "Z"}]
        self.assertEqual(support_roots.lineage_edges(b), ["A"])

    def test_an_empty_targetId_falls_back_to_target(self):
        b = signal("B")
        b["relations"] = [{"type": "extends", "targetId": "", "target": "A"}]
        self.assertEqual(support_roots.lineage_edges(b), ["A"])

    def test_contradicts_is_not_a_lineage_edge(self):
        led = ledger(signal("A"), signal("X"), signal("C", ["X"], [("contradicts", "A")]))
        self.assertEqual(support_roots.citers(led, "A"), [])
        self.assertEqual(support_roots.support(led, "A"), set())

    def test_a_root_the_target_already_has_is_not_new(self):
        led = ledger(signal("P"), signal("A", ["P"]), signal("Q", ["P"]), signal("B", ["A", "Q"]))
        self.assertEqual(support_roots.roots(led, "A"), {"P"})
        self.assertEqual(support_roots.support(led, "A"), set())

    def test_a_long_chain_does_not_exhaust_the_stack(self):
        rows = [signal("s0")] + [signal(f"s{i}", [f"s{i - 1}"]) for i in range(1, 5000)]
        self.assertEqual(support_roots.roots(ledger(*rows), "s4999"), {"s0"})

    def test_support_is_the_union_of_what_each_citer_brings(self):
        # Random ledgers with forward references (so cycles), unresolved IDs and
        # contradictions: the one-walk form must equal the definition in TRUST.md.
        rng = random.Random(24)
        for _ in range(200):
            n = rng.randint(1, 25)
            names = [f"s{i}" for i in range(n)] + ["ext:1", "ext:2"]
            rows = []
            for i in range(n):
                parents = rng.sample(names, rng.randint(0, 3))
                relations = [(rng.choice(["cites", "extends", "refines", "contradicts"]), rng.choice(names))
                             for _ in range(rng.randint(0, 2))]
                rows.append(signal(f"s{i}", parents, relations))
            led = ledger(*rows)
            for target in names:
                by_definition = set()
                for citer in support_roots.citers(led, target):
                    by_definition |= support_roots.new_roots(led, citer, target)
                self.assertEqual(support_roots.support(led, target), by_definition)

    def test_sample_ledger_observation_is_cited_twice_and_supported_by_nothing(self):
        led = support_roots.load(str(SAMPLE))
        self.assertEqual(support_roots.citers(led, "mem_a1b2c3d4"), ["cmt_e5f6g7h8", "mem_m3n4o5p6"])
        self.assertEqual(old_rule(led, "mem_a1b2c3d4"), 2)
        self.assertEqual(support_roots.support(led, "mem_a1b2c3d4"), set())


class CommandLineTests(unittest.TestCase):
    def test_a_ledger_and_a_signal_are_required(self):
        self.assertEqual(run_tool().returncode, 64)
        self.assertEqual(run_tool(str(SAMPLE)).returncode, 64)

    def test_sample_ledger(self):
        done = run_tool(str(SAMPLE), "mem_a1b2c3d4")
        self.assertEqual(done.returncode, 0)
        out = json.loads(done.stdout)
        self.assertEqual((out["cited_by"], out["support"], out["support_roots"]), (2, 0, []))

    def test_a_cycle_that_reaches_a_root_ends(self):
        # A -> B -> C -> A, and C also derives from X. D restates A.
        rows = [signal("A", ["B"]), signal("B", ["C"]), signal("C", ["A", "X"]), signal("X"),
                signal("D", ["A"])]
        out = report_on(rows, "A")
        self.assertEqual(out["roots"], ["X"])
        self.assertEqual(out["citers"], ["C", "D"])
        self.assertEqual(out["support"], 0)


class RowTests(unittest.TestCase):
    def test_a_line_that_is_no_row_is_no_signal(self):
        """Which line is a row is one rule for every tool (LEDGER.md, 2.5.4)."""
        rows = [json.dumps(r) for r in (signal("A"), signal("X"), signal("B", ["A", "X"], [("cites", "A")]))]
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "ledger.jsonl"
            path.write_text("\n".join(rows))
            self.assertEqual(support_roots.report(support_roots.load(path), "A")["support"], 1)
            path.write_text("\n".join([rows[0], rows[1], rows[2][:-1] + ', "id": "B"}', "[]", "\ufeff" + rows[2]]),
                            encoding="utf-8")
            self.assertEqual(list(support_roots.load(path)), ["A", "X"])

    def test_a_parent_is_a_list_of_ids_or_one_id(self):
        """`trace.parent` is read in both forms, and a value of another type is absent."""
        for parent, edges in ((["A", 7, "", None, "X"], ["A", "X"]), ("A", ["A"]), ("", []), (None, []),
                              (7, []), (True, []), ({"A": 1}, [])):
            row = dict(signal("B"), trace={"parent": parent})
            self.assertEqual(support_roots.lineage_edges(row), edges, parent)

    def test_an_empty_id_is_no_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "ledger.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in (signal(""), signal("A"), signal(["A"]))))
            self.assertEqual(list(support_roots.load(path)), ["A"])


if __name__ == "__main__":
    unittest.main()
