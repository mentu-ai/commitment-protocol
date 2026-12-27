"""Tests for the reference verifier (spec/LEDGER.md, Verdict and coverage)."""
import base64
import copy
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
VERIFIER = ROOT / "tools" / "verify_ledger.py"
spec = importlib.util.spec_from_file_location("verify_ledger", VERIFIER)
verify_ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify_ledger)

GENESIS = "0" * 64


def chain(n=3):
    """A synthetic, correctly hashed chain of n capture signals."""
    rows, prev = [], GENESIS
    for i in range(n):
        row = {"id": f"mem_row{i}", "op": "capture", "ts": f"2026-09-24T00:00:0{i}Z",
               "actor": "human:test", "workspace": "test", "hash": "", "prevHash": prev,
               "payload": {"body": f"row {i}", "kind": "event"}}
        row["hash"] = verify_ledger.content_hash(row)
        prev = row["hash"]
        rows.append(row)
    return rows


class VerdictTests(unittest.TestCase):
    def verify(self, rows, profile="v2.2"):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "ledger.jsonl"
            path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
            return verify_ledger.verify(str(path), profile)

    def test_intact_chain_is_verified(self):
        result = self.verify(chain())
        self.assertEqual(result["verdict"], "verified")
        self.assertEqual(result["coverage"]["canonical_rows"], 3)

    def test_parents_rewired_to_genesis_are_incomplete_not_verified(self):
        rows = chain()
        for row in rows:
            row["prevHash"] = GENESIS
        result = self.verify(rows)
        self.assertEqual(result["verdict"], "incomplete")
        self.assertFalse(result["ok"])
        self.assertEqual(result["coverage"]["detached_rows"], 2)
        self.assertEqual(self.verify(rows, "strict")["verdict"], "failed")

    def test_branch_is_permitted_under_v22_and_fails_under_strict(self):
        rows = chain()
        rows[2]["prevHash"] = rows[0]["hash"]
        self.assertEqual(self.verify(rows)["verdict"], "verified")
        self.assertEqual(self.verify(rows)["coverage"]["fork_rows"], 1)
        self.assertEqual(self.verify(rows, "strict")["verdict"], "failed")

    def test_an_unhashed_marker_after_the_lane_was_closed_is_a_row_after_the_cutover(self):
        # 2.5.2: a later marker with no hash does not move the cutover to itself.
        rows = chain(2)
        closing = {"id": "ann_close", "op": "annotate", "ts": "2026-09-24T00:00:05Z", "actor": "human:test",
                   "workspace": "test", "hash": "", "prevHash": rows[-1]["hash"],
                   "payload": {"body": "closed", "kind": "regime", "regime": {"closes_unhashed_lane": True}}}
        closing["hash"] = verify_ledger.content_hash(closing)
        for kind, extra in (("lane_cutover", {}), ("regime", {"regime": {"closes_unhashed_lane": True}})):
            payload = {"body": "again", "kind": kind}
            payload.update(extra)
            late = {"id": "ann_late", "op": "annotate", "ts": "2026-09-24T00:00:06Z", "actor": "human:test",
                    "workspace": "test", "payload": payload}
            result = self.verify(rows + [closing, late])
            self.assertEqual(result["unhashed_post_cutover"], 1, kind)
            self.assertNotEqual(result["verdict"], "verified", kind)

    def test_the_first_marker_without_a_hash_is_a_row_before_the_cutover(self):
        first = {"id": "ann_first", "op": "annotate", "ts": "2026-09-24T00:00:00Z", "actor": "human:test",
                 "workspace": "test", "payload": {"body": "closed", "kind": "lane_cutover"}}
        result = self.verify([first] + chain(2))
        self.assertEqual((result["unhashed_pre_cutover"], result["unhashed_post_cutover"]), (1, 0))
        self.assertEqual(result["verdict"], "verified")

    def test_a_line_that_is_json_and_no_object_is_skipped(self):
        rows = chain(2)
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "ledger.jsonl"
            path.write_text(json.dumps(rows[0], sort_keys=True) + "\n[]\n7\n\"text\"\n" + json.dumps(rows[1], sort_keys=True) + "\n")
            result = verify_ledger.verify(str(path), "v2.2")
        self.assertEqual(result["verdict"], "verified")
        self.assertEqual(result["coverage"]["canonical_rows"], 2)

    def test_changed_content_fails(self):
        rows = chain()
        rows[1] = copy.deepcopy(rows[1])
        rows[1]["payload"]["body"] = "row X"
        self.assertEqual(self.verify(rows)["verdict"], "failed")

    def test_sample_ledger_is_verified(self):
        result = verify_ledger.verify(str(ROOT / "examples" / "sample-ledger.jsonl"))
        self.assertEqual(result["verdict"], "verified")


class RowTests(unittest.TestCase):
    """Which line is a row (LEDGER.md, 2.5.4)."""

    vectors = json.loads((ROOT / "tests" / "row_vectors.json").read_text(encoding="ascii"))

    @staticmethod
    def data(vector):
        return base64.b64decode(vector["base64"]) if "base64" in vector else vector["text"].encode("utf-8")

    def verify(self, data, profile="v2.2"):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "ledger.jsonl"
            path.write_bytes(data)
            return verify_ledger.verify(str(path), profile)

    def test_the_lines_that_are_rows_and_their_hashes(self):
        for vector in self.vectors["rows"]:
            with self.subTest(vector["name"]):
                row = verify_ledger.read_row(self.data(vector))
                self.assertIsInstance(row, dict)
                self.assertEqual(verify_ledger.content_hash(row), vector["hash"])

    def test_the_lines_that_are_no_row(self):
        for vector in self.vectors["no_rows"]:
            with self.subTest(vector["name"]):
                self.assertIsNone(verify_ledger.read_row(self.data(vector)))

    def test_the_lines_of_a_file(self):
        for vector in self.vectors["files"]:
            with self.subTest(vector["name"]), tempfile.TemporaryDirectory() as tmp:
                path = pathlib.Path(tmp) / "ledger.jsonl"
                path.write_bytes(self.data(vector))
                read = list(verify_ledger.read_ledger(str(path)))
                self.assertEqual([n for n, row in read if row is not None], vector["rows"])
                self.assertEqual([n for n, row in read if row is None], vector["no_row"])

    def test_no_line_stops_the_verifier(self):
        """Neither the depth nor the length of a line decides whether the tool answers."""
        good = json.dumps(chain(1)[0]).encode()
        for line in (b"[" * 1000000, b'{"a":' * 200000, b'{"a":' + b"9" * 1000000 + b"}", b"\\" * 100000,
                     b'"' + b"\\" * 100001, b'{"a":"' + b"[" * 1000000):
            result = self.verify(good + b"\n" + line + b"\n")
            self.assertEqual((result["verdict"], result["signals_total"], result["unreadable_lines"]), ("verified", 1, 1))

    def test_a_line_that_is_no_row_is_counted_and_not_fatal_while_the_lane_is_open(self):
        lines = [json.dumps(r).encode() for r in chain(2)]
        result = self.verify(lines[0] + b"\nnot a row\n\n" + lines[1] + b"\n")
        self.assertEqual(result["verdict"], "verified")
        self.assertEqual((result["signals_total"], result["unhashed"]), (2, 0))
        self.assertEqual((result["unreadable_lines"], result["unreadable_post_cutover"]), (1, 0))
        self.assertEqual(result["first_unreadable_line"], 2)

    def test_after_the_lane_is_closed_it_fails_the_ledger(self):
        head = chain(1)[0]
        for payload in ({"body": "closed", "kind": "lane_cutover"},
                        {"body": "closed", "kind": "regime", "regime": {"closes_unhashed_lane": True}}):
            marker = {"id": "ann_00000002", "op": "annotate", "ts": head["ts"], "actor": "human:test",
                      "workspace": "test", "payload": payload, "prevHash": head["hash"], "hash": ""}
            marker["hash"] = verify_ledger.content_hash(marker)
            sound = json.dumps(head).encode() + b"\n" + json.dumps(marker).encode() + b"\n"
            self.assertEqual(self.verify(sound)["verdict"], "verified")
            result = self.verify(sound + b"{\n")
            self.assertEqual((result["verdict"], result["unreadable_post_cutover"]), ("failed", 1))
            self.assertEqual(self.verify(b"{\n" + sound)["verdict"], "verified")

    def test_a_row_made_unreadable_is_missed_by_the_row_after_it(self):
        lines = [json.dumps(r).encode() for r in chain(3)]
        lines[1] = lines[1].replace(b'"op":', b'"op": "capture", "op":')
        result = self.verify(b"\n".join(lines) + b"\n")
        self.assertEqual((result["verdict"], result["chain_breaks"], result["unreadable_lines"]), ("failed", 1, 1))

    def test_only_an_annotation_is_a_marker(self):
        head = chain(1)[0]
        unhashed = {"id": "ann_00000009", "op": "annotate", "actor": "hook:test", "payload": {"body": "x"}}
        for op, verdict in (("annotate", "failed"), ("capture", "verified")):
            marker = {"id": "mem_00000002", "op": op, "ts": head["ts"], "actor": "human:test", "workspace": "test",
                      "payload": {"body": "closed", "kind": "lane_cutover"}, "prevHash": head["hash"], "hash": ""}
            marker["hash"] = verify_ledger.content_hash(marker)
            result = self.verify("".join(json.dumps(r) + "\n" for r in (head, marker, unhashed)).encode())
            self.assertEqual((op, result["verdict"]), (op, verdict))
            self.assertEqual(result["cutover_present"], op == "annotate")

    def test_a_field_of_another_type_reads_as_absent(self):
        rows = chain(2)
        for value in (7, True, None, ["0" * 64], {"a": 1}, ""):
            with self.subTest(value):
                other = dict(rows[1], hash=value, prevHash=value)
                result = self.verify("".join(json.dumps(r) + "\n" for r in (rows[0], other)).encode())
                self.assertEqual((result["hashed"], result["unhashed"], result["verdict"]), (1, 1, "verified"))
        closing = {"id": "ann_00000002", "op": "annotate", "payload": {"kind": "regime", "regime": {}}}
        for value, closes in ((True, True), (False, False), (1, False), ("true", False), (None, False)):
            closing["payload"]["regime"]["closes_unhashed_lane"] = value
            self.assertEqual(self.verify(json.dumps(closing).encode())["cutover_present"], closes)

    def test_a_hash_on_two_rows_names_the_first(self):
        rows = chain(3)
        twice = self.verify("".join(json.dumps(r) + "\n" for r in (rows[0], rows[1], rows[1], rows[2])).encode())
        self.assertEqual((twice["verdict"], twice["coverage"]["canonical_rows"], twice["coverage"]["fork_rows"]),
                         ("verified", 3, 1))


class CommandLineTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(VERIFIER), *args], capture_output=True, text=True)

    def test_a_path_is_required(self):
        self.assertEqual(self.run_cli().returncode, 64)

    def test_exit_codes_follow_the_verdict(self):
        rows = chain()
        for row in rows:
            row["prevHash"] = GENESIS
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "ledger.jsonl"
            path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
            self.assertEqual(self.run_cli("--json", str(path)).returncode, 2)
            self.assertEqual(self.run_cli("--json", "--profile", "strict", str(path)).returncode, 1)
        self.assertEqual(self.run_cli(str(ROOT / "examples" / "sample-ledger.jsonl")).returncode, 0)


if __name__ == "__main__":
    unittest.main()
