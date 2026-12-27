"""Tests for the reference replay (spec/PROTOCOL.md, Replay and Reader rules, 2.5).

Run:   python3 -m unittest discover -s tests
The example ledger is built here, so it cannot drift from the rules:
       python3 tests/test_replay_state.py --write-example
"""
import datetime
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verify_ledger = _load("verify_ledger")
replay_state = _load("replay_state")

GENESIS = "0" * 64
EXAMPLE = ROOT / "examples" / "acceptance-ledger.jsonl"
AS_OF = datetime.datetime(2026, 12, 7, 23, 0, tzinfo=datetime.timezone.utc)


class Book:
    """Builds a ledger row by row. Rows are hashed unless hashed=False."""

    def __init__(self):
        self.rows = []
        self.head = GENESIS
        self.count = 0

    def add(self, op, actor, ts, payload, row_id=None, hashed=True, **extra):
        self.count += 1
        prefix = {"capture": "mem", "commit": "cmt", "annotate": "ann"}.get(op, "op")
        row = {"id": row_id or f"{prefix}_{self.count:08x}", "op": op, "ts": ts, "actor": actor,
               "workspace": "example", "payload": payload}
        row.update(extra)
        if hashed:
            row["hash"], row["prevHash"] = "", self.head
            row["hash"] = verify_ledger.content_hash(row)
            self.head = row["hash"]
        self.rows.append(row)
        return row["id"]

    def text(self):
        return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in self.rows)


def run(book, as_of=AS_OF):
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "ledger.jsonl"
        path.write_text(book.text())
        result = replay_state.replay(str(path), as_of)
    return result, {c["id"]: c for c in result["commitments"]}


def opened(book, ts="2026-12-07T18:00:00Z"):
    """A captured observation and a commitment made from it."""
    mem = book.add("capture", "human:ana", ts, {"body": "seen", "kind": "observation"})
    cmt = book.add("commit", "human:ana", ts, {"body": "do it", "kind": "commitment", "source": mem})
    return mem, cmt


def claim(book, cmt, actor, ts, **fields):
    payload = {"body": "claim", "kind": "claim", "commitment": cmt}
    payload.update(fields)
    return book.add("claim", actor, ts, payload)


class ClaimTests(unittest.TestCase):
    def test_a_claim_gives_a_holder_and_generation_one(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z", lease_until="2026-12-07T18:46:00Z")
        _, by = run(book, datetime.datetime(2026, 12, 7, 18, 30, tzinfo=datetime.timezone.utc))
        self.assertEqual((by[cmt]["state"], by[cmt]["holder"], by[cmt]["generation"]), ("claimed", "agent:a", 1))
        self.assertEqual(by[cmt]["lease"], "live")

    def test_the_as_of_time_decides_whether_a_lease_is_live(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z", lease_until="2026-12-07T18:46:00Z")
        _, late = run(book, datetime.datetime(2026, 12, 7, 19, 0, tzinfo=datetime.timezone.utc))
        self.assertEqual(late[cmt]["lease"], "ended")
        self.assertEqual(late[cmt]["state"], "claimed", "an ended lease changes no state")
        self.assertEqual(late[cmt]["holder"], "agent:a")

    def test_a_second_claim_on_a_live_holding_is_not_admitted(self):
        book = Book()
        _, cmt = opened(book)
        first = claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z", lease_until="2026-12-07T18:46:00Z")
        claim(book, cmt, "agent:b", "2026-12-07T18:10:00Z", takes_over=first)
        _, by = run(book)
        self.assertEqual(by[cmt]["holder"], "agent:a")
        self.assertEqual(by[cmt]["inadmissible"][0]["code"], "E_ALREADY_CLAIMED")
        self.assertIn("inadmissible_rows", by[cmt]["gaps"])

    def test_a_takeover_needs_an_ended_lease_and_the_claim_it_takes_over(self):
        book = Book()
        _, cmt = opened(book)
        first = claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z", lease_until="2026-12-07T18:46:00Z")
        claim(book, cmt, "agent:b", "2026-12-07T19:00:00Z")                      # no takes_over
        claim(book, cmt, "agent:b", "2026-12-07T19:01:00Z", takes_over="op_deadbeef")  # the wrong claim
        claim(book, cmt, "agent:b", "2026-12-07T19:02:00Z", takes_over=first, generation=2)
        _, by = run(book)
        self.assertEqual((by[cmt]["holder"], by[cmt]["generation"]), ("agent:b", 2))
        self.assertEqual([r["code"] for r in by[cmt]["inadmissible"]], ["E_ALREADY_CLAIMED", "E_STALE_GENERATION"])

    def test_a_claim_without_a_lease_cannot_be_taken_over(self):
        book = Book()
        _, cmt = opened(book)
        first = claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z")
        claim(book, cmt, "agent:b", "2026-12-09T18:01:00Z", takes_over=first)
        _, by = run(book)
        self.assertEqual(by[cmt]["holder"], "agent:a")
        self.assertEqual(by[cmt]["lease"], "none")

    def test_a_stated_generation_that_is_not_the_computed_one_is_refused(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z", generation=3)
        _, by = run(book)
        self.assertEqual(by[cmt]["state"], "open")
        self.assertEqual(by[cmt]["inadmissible"][0]["code"], "E_STALE_GENERATION")

    def test_the_holder_renews_and_keeps_the_generation(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z", lease_until="2026-12-07T18:46:00Z")
        claim(book, cmt, "agent:a", "2026-12-07T18:40:00Z", lease_until="2026-12-07T19:25:00Z", generation=1)
        _, by = run(book)
        self.assertEqual((by[cmt]["generation"], by[cmt]["lease_until"]), (1, "2026-12-07T19:25:00Z"))
        self.assertEqual(by[cmt]["inadmissible"], [])

    def test_progress_by_the_holder_renews_and_by_another_does_not(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z", lease_until="2026-12-07T18:46:00Z")
        book.add("annotate", "agent:b", "2026-12-07T18:20:00Z",
                 {"body": "note", "kind": "progress", "target": cmt, "lease_until": "2026-12-08T00:00:00Z"})
        book.add("annotate", "agent:a", "2026-12-07T18:30:00Z",
                 {"body": "half done", "kind": "progress", "target": cmt, "lease_until": "2026-12-07T19:15:00Z"})
        _, by = run(book)
        self.assertEqual(by[cmt]["lease_until"], "2026-12-07T19:15:00Z")

    def test_progress_in_the_engine_spelling_is_read(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z", lease_until="2026-12-07T18:46:00Z")
        book.add("annotate", "agent:a", "2026-12-07T18:30:00Z",
                 {"body": "half done", "kind": "progress", "lease_until": "2026-12-07T19:15:00Z"},
                 semantic={"entities": [cmt], "domain": []})
        _, by = run(book)
        self.assertEqual(by[cmt]["lease_until"], "2026-12-07T19:15:00Z")


class ReleaseTests(unittest.TestCase):
    def test_the_holder_releases_with_a_disposition(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z")
        book.add("release", "agent:a", "2026-12-07T18:05:00Z",
                 {"body": "blocked", "kind": "release", "commitment": cmt, "disposition": "blocked", "party": "team:x"})
        _, by = run(book)
        self.assertEqual((by[cmt]["state"], by[cmt]["holder"], by[cmt]["generation"]), ("open", None, 1))

    def test_a_refusal_on_an_open_commitment_is_a_decline(self):
        book = Book()
        _, cmt = opened(book)
        book.add("release", "agent:a", "2026-12-07T18:05:00Z",
                 {"body": "not mine", "kind": "release", "commitment": cmt, "disposition": "refused"})
        _, by = run(book)
        self.assertEqual(by[cmt]["state"], "open")
        self.assertEqual(by[cmt]["declines"][0]["by"], "agent:a")
        self.assertEqual(by[cmt]["inadmissible"], [])

    def test_another_actor_releases_only_an_ended_lease(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z", lease_until="2026-12-07T18:46:00Z")
        expired = {"body": "lapsed", "kind": "release", "commitment": cmt, "disposition": "expired"}
        book.add("release", "system:keeper", "2026-12-07T18:30:00Z", dict(expired))
        book.add("release", "system:keeper", "2026-12-07T18:50:00Z", dict(expired))
        _, by = run(book)
        self.assertEqual(by[cmt]["state"], "open")
        self.assertEqual([r["code"] for r in by[cmt]["inadmissible"]], ["E_NOT_OWNER"])

    def test_the_next_claim_after_a_release_is_a_new_generation(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z")
        book.add("release", "agent:a", "2026-12-07T18:05:00Z", {"body": "back", "kind": "release", "commitment": cmt})
        claim(book, cmt, "agent:a", "2026-12-07T18:06:00Z", generation=2)
        _, by = run(book)
        self.assertEqual(by[cmt]["generation"], 2)


class ClosureTests(unittest.TestCase):
    def closed(self, payload_extra, with_outcome_by=None):
        book = Book()
        mem, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z")
        proof = book.add("capture", "agent:a", "2026-12-07T18:10:00Z", {"body": "proof", "kind": "evidence"})
        payload = {"body": "done", "kind": "verdict", "commitment": cmt}
        payload.update({k: (proof if v == "PROOF" else v) for k, v in payload_extra.items()})
        if "evidence_refs" in payload:
            payload["evidence_refs"] = [dict(r, id=proof) if r.get("id") == "PROOF" else r
                                        for r in payload["evidence_refs"]]
        close_id = book.add("close", "agent:a", "2026-12-07T18:11:00Z", payload)
        if with_outcome_by:
            book.add("annotate", with_outcome_by, "2026-12-07T18:20:00Z",
                     {"body": "checked", "kind": "outcome", "target": close_id, "value": "established",
                      "checked": "content"})
        _, by = run(book)
        return by[cmt]

    def test_a_close_without_evidence_is_not_admitted(self):
        got = self.closed({})
        self.assertEqual(got["state"], "claimed")
        self.assertEqual(got["inadmissible"][0]["code"], "E_MISSING_FIELD")

    def test_a_legacy_ledger_string_reads_as_a_ledger_reference(self):
        got = self.closed({"evidence": "PROOF"})
        self.assertEqual((got["state"], got["outcome"], got["attainment"]), ("closed", None, "cited"))
        self.assertEqual(got["evidence_refs"][0]["ns"], "ledger")

    def test_the_engine_spelling_of_evidence_is_read(self):
        got = self.closed({"evidence": ["PROOF"]})
        self.assertEqual(got["state"], "closed")

    def test_an_untyped_string_establishes_nothing(self):
        got = self.closed({"evidence": "PR 8027 merged"})
        self.assertEqual((got["state"], got["attainment"]), ("closed", "unknown"))
        self.assertIn("untyped_refs", got["gaps"])

    def test_a_reference_the_ledger_cannot_resolve_is_said(self):
        got = self.closed({"outcome": "fulfilled", "evidence_refs": [
            {"ns": "ledger", "id": "PROOF"}, {"ns": "git", "source": "example.com/r", "id": "a.py", "rev": "4fcde24"}]})
        self.assertEqual((got["outcome"], got["attainment"]), ("fulfilled", "cited"))
        self.assertIn("unresolved_refs", got["gaps"])

    def test_a_ledger_reference_to_no_earlier_row_leaves_attainment_unknown(self):
        got = self.closed({"evidence_refs": [{"ns": "ledger", "id": "mem_ffffffff"}]})
        self.assertEqual(got["attainment"], "unknown")
        self.assertIn("unresolved_refs", got["gaps"])

    def test_an_outcome_record_by_another_actor_verifies(self):
        self.assertEqual(self.closed({"evidence": "PROOF"}, with_outcome_by="human:rev")["attainment"], "verified")

    def test_an_outcome_record_by_the_closer_does_not(self):
        self.assertEqual(self.closed({"evidence": "PROOF"}, with_outcome_by="agent:a")["attainment"], "cited")

    def test_duplicate_of_reads_as_a_duplicate(self):
        got = self.closed({"duplicate_of": "cmt_00000002"})
        self.assertEqual((got["state"], got["outcome"]), ("closed", "duplicate"))

    def test_a_row_after_the_close_is_not_admitted(self):
        book = Book()
        mem, cmt = opened(book)
        book.add("close", "agent:a", "2026-12-07T18:11:00Z", {"body": "done", "kind": "verdict", "commitment": cmt, "evidence": mem})
        claim(book, cmt, "agent:b", "2026-12-07T18:12:00Z")
        _, by = run(book)
        self.assertEqual(by[cmt]["state"], "closed")
        self.assertEqual(by[cmt]["inadmissible"][0]["code"], "E_ALREADY_CLOSED")

    def test_review_path_and_reopen(self):
        book = Book()
        mem, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:01:00Z")
        book.add("submit", "agent:b", "2026-12-07T18:05:00Z", {"body": "s", "kind": "submission", "commitment": cmt, "evidence": mem})
        book.add("submit", "agent:a", "2026-12-07T18:06:00Z", {"body": "s", "kind": "submission", "commitment": cmt, "evidence": mem})
        book.add("approve", "human:ana", "2026-12-07T18:07:00Z", {"body": "ok", "kind": "approval", "commitment": cmt})
        _, by = run(book)
        self.assertEqual((by[cmt]["state"], by[cmt]["attainment"]), ("closed", "cited"))
        self.assertEqual(by[cmt]["inadmissible"][0]["code"], "E_NOT_OWNER")
        book.add("reopen", "human:ana", "2026-12-07T18:08:00Z", {"body": "no", "kind": "reopen", "commitment": cmt})
        _, by = run(book)
        self.assertEqual((by[cmt]["state"], by[cmt]["holder"]), ("claimed", "agent:a"))


class SubmissionReferenceTests(unittest.TestCase):
    """2.5.2: a reference is resolved against the row that carries it."""

    def _submitted(self, refs_of):
        book = Book()
        mem, cmt = opened(book)
        claim(book, cmt, "human:bob", "2026-12-07T18:10:00Z")
        submit_id = "op_submit01"
        book.add("submit", "human:bob", "2026-12-07T18:20:00Z",
                 {"body": "done", "kind": "submission", "commitment": cmt,
                  "evidence_refs": refs_of(mem, submit_id)}, row_id=submit_id)
        between = book.add("capture", "human:bob", "2026-12-07T18:25:00Z", {"body": "later", "kind": "evidence"},
                           row_id="mem_between")
        approve = book.add("approve", "human:ana", "2026-12-07T18:30:00Z",
                           {"body": "ok", "kind": "approval", "commitment": cmt})
        book.add("annotate", "human:eva", "2026-12-07T18:40:00Z",
                 {"body": "checked", "kind": "outcome", "target": cmt, "value": "established", "checked": "content"})
        _, by_id = run(book)
        return by_id[cmt]

    def test_a_submission_that_cites_an_earlier_row_is_verified(self):
        c = self._submitted(lambda mem, me: [{"ns": "ledger", "id": mem}])
        self.assertEqual((c["state"], c["attainment"]), ("closed", "verified"))
        self.assertNotIn("unresolved_refs", c["gaps"])

    def test_a_submission_that_cites_itself_establishes_nothing(self):
        c = self._submitted(lambda mem, me: [{"ns": "ledger", "id": me}])
        self.assertEqual((c["state"], c["attainment"]), ("closed", "unknown"))
        self.assertIn("unresolved_refs", c["gaps"])

    def test_a_submission_that_cites_a_row_written_after_it_establishes_nothing(self):
        c = self._submitted(lambda mem, me: [{"ns": "ledger", "id": "mem_between"}])
        self.assertEqual(c["attainment"], "unknown")
        self.assertIn("unresolved_refs", c["gaps"])


class TimeTests(unittest.TestCase):
    """2.5.2 and 2.5.3: one set of readable times on every Python 3."""

    def test_the_forms_that_are_read(self):
        utc = datetime.timezone.utc
        for text, expected in [
            ("2026-12-09T12:00:00Z", datetime.datetime(2026, 12, 9, 12, 0, 0, tzinfo=utc)),
            ("2026-12-09t12:00:00z", datetime.datetime(2026, 12, 9, 12, 0, 0, tzinfo=utc)),
            ("2026-12-09T12:00:00.5Z", datetime.datetime(2026, 12, 9, 12, 0, 0, 500000, tzinfo=utc)),
            ("2026-12-09T12:00:00.123Z", datetime.datetime(2026, 12, 9, 12, 0, 0, 123000, tzinfo=utc)),
            ("2026-12-09T12:00:00.1234567Z", datetime.datetime(2026, 12, 9, 12, 0, 0, 123456, tzinfo=utc)),
            ("2026-12-09T06:00:00-06:00", datetime.datetime(2026, 12, 9, 12, 0, 0, tzinfo=utc)),
            ("2026-12-09T12:00Z", datetime.datetime(2026, 12, 9, 12, 0, 0, tzinfo=utc)),
            ("2026-12-09 12:00:00", datetime.datetime(2026, 12, 9, 12, 0, 0, tzinfo=utc)),
            ("2026-12-09", datetime.datetime(2026, 12, 9, 0, 0, 0, tzinfo=utc)),
            # Forms the reader of 2.5.1 read on every Python, kept so that no ledger reads differently (2.5.3).
            ("2026-12-09T12:00:00+00:00:00.000000", datetime.datetime(2026, 12, 9, 12, 0, 0, tzinfo=utc)),
            ("2026-12-09T12:00:00+01:00:30", datetime.datetime(2026, 12, 9, 10, 59, 30, tzinfo=utc)),
            ("2026-12-09_12:00:00Z", datetime.datetime(2026, 12, 9, 12, 0, 0, tzinfo=utc)),
            ("2026-12-09 12:00:00 Z", datetime.datetime(2026, 12, 9, 12, 0, 0, tzinfo=utc)),
            ("2026-12-09T12Z", datetime.datetime(2026, 12, 9, 12, 0, 0, tzinfo=utc)),
            ("2026-12-09Z", datetime.datetime(2026, 12, 9, 0, 0, 0, tzinfo=utc)),
            ("2026-12-09T12:00:00-23:59", datetime.datetime(2026, 12, 10, 11, 59, 0, tzinfo=utc)),
        ]:
            self.assertEqual(replay_state.parse_time(text), expected, text)

    def test_the_forms_that_are_not(self):
        for text in ["", "tomorrow", "2026-02-30T00:00:00Z", "2026-12-09T24:00:00Z", "2026-12-09T12:00:60Z",
                     "20261209T120000Z", "2026-W50-3", "2026-12-09T12:00:00,5Z", "2026-12-09T12:00:00+0000",
                     "2026-12-09T12:00:00Z junk", "12026-01-01T00:00:00Z", "0000-01-01T00:00:00Z",
                     # Read by some versions of Python and not by others before 2.5.3: read by none now.
                     "2026-12-09T12:00:00+00:60", "2026-12-09T12:00:00+00:00:60", "2026-12-09T12:00:00+24:00",
                     "2026-12-09T12:00:00.5 Z", "2026-12-09T12:00:00+00",
                     "\uff12\uff10\uff12\uff16-12-09T12:00:00Z", 20261209, None]:
            self.assertIsNone(replay_state.parse_time(text), text)

    def test_the_reader_leaves_nothing_to_the_interpreter(self):
        # 2.5.3: the moment is built from checked numbers. `fromisoformat` reads different forms
        # on different versions of Python, so the reader does not call it.
        source = (ROOT / "tools" / "replay_state.py").read_text()
        body = source[source.index("def parse_time"):source.index("def format_time")]
        self.assertNotIn("fromisoformat(", body)

    def test_a_lease_with_an_offset_of_sixty_minutes_is_no_lease_on_any_python(self):
        # 2.5.2 left this to the interpreter: a lease to 13:00Z under most, no lease under the newest.
        book = Book()
        _, cmt = opened(book)
        first = claim(book, cmt, "agent:a", "2026-12-07T18:10:00Z", generation=1, lease_until="2026-12-07T18:30:00+00:60")
        claim(book, cmt, "agent:b", "2026-12-07T18:20:00Z", generation=2, takes_over=first)
        _, by_id = run(book)
        self.assertIsNone(by_id[cmt]["lease_until"])
        self.assertEqual(by_id[cmt]["holder"], "agent:a")

    def test_a_takeover_dated_with_a_short_fraction_is_one_state(self):
        book = Book()
        _, cmt = opened(book)
        first = claim(book, cmt, "agent:a", "2026-12-07T18:10:00Z", generation=1, lease_until="2026-12-07T18:30:00Z")
        claim(book, cmt, "agent:b", "2026-12-07T18:30:00.5Z", generation=2, takes_over=first)
        _, by_id = run(book)
        self.assertEqual((by_id[cmt]["holder"], by_id[cmt]["generation"]), ("agent:b", 2))


class RowTests(unittest.TestCase):
    """2.5.4: which line is a row, and a field of another type."""

    def test_a_line_that_is_no_row_changes_nothing_and_is_counted(self):
        book = Book()
        _, cmt = opened(book)
        claim(book, cmt, "agent:a", "2026-12-07T18:10:00Z")
        rows = book.text().encode("utf-8")
        release = json.dumps({"id": "op_x", "op": "release", "ts": "2026-12-07T18:20:00Z", "actor": "agent:a",
                              "payload": {"kind": "release", "commitment": cmt}}).encode("utf-8")
        for line in (release[:-1], b"\xef\xbb\xbf" + release, release[:-1] + b',"n":NaN}', release[:-1] + b',"n":1e999}',
                     release[:-1] + b',"op":"release"}', release[:-1] + b',"n":"\\ud800"}', release[:-1] + b',"n":"\xff"}',
                     release[:-1] + b',"n":' + b"9" * 5000 + b"}", release[:-1] + b',"n":' + b"[" * 600 + b"]" * 600 + b"}",
                     release + b"\r" + release):
            with self.subTest(line[-24:]), tempfile.TemporaryDirectory() as tmp:
                path = pathlib.Path(tmp) / "ledger.jsonl"
                path.write_bytes(rows + line + b"\n")
                result = replay_state.replay(str(path), AS_OF)
                self.assertEqual(result["commitments"][0]["state"], "claimed")
                self.assertEqual(result["summary"]["unreadable_lines"], 1)
                path.write_bytes(rows + b"\r\n" + release + b" \r\n")
                result = replay_state.replay(str(path), AS_OF)
                self.assertEqual(result["commitments"][0]["state"], "open")
                self.assertEqual(result["summary"]["unreadable_lines"], 0)

    def test_a_field_of_another_type_reads_as_absent(self):
        for value in (7, 1.5, True, ["agent:a"], {"a": 1}, None):
            with self.subTest(value):
                book = Book()
                mem, cmt = opened(book)
                claim(book, cmt, value, "2026-12-07T18:10:00Z", lease_until=value, takes_over=value)
                _, by = run(book)
                self.assertEqual((by[cmt]["state"], by[cmt]["holder"], by[cmt]["lease_until"]), ("claimed", None, None))
                claim(book, cmt, "agent:b", "2026-12-07T18:20:00Z")
                book.add("close", "agent:b", "2026-12-07T18:30:00Z",
                         {"kind": "verdict", "commitment": cmt, "evidence": mem, "outcome": value})
                book.add("reopen", "agent:b", "2026-12-07T18:40:00Z", {"kind": "reopen", "commitment": cmt})
                book.rows[-1]["op"] = value
                result, by = run(book)
                self.assertEqual((by[cmt]["state"], by[cmt]["outcome"]), ("closed", None))
                book.add("commit", "agent:b", "2026-12-07T18:50:00Z", {"body": "do"}, row_id="x")
                book.rows[-1]["id"] = value
                result, _ = run(book)
                self.assertEqual([o["code"] for o in result["summary"]["orphans"]], ["E_MISSING_FIELD"])

    def test_a_hash_of_another_type_is_no_hash(self):
        for value in (7, True, ["0" * 64], {"a": 1}, None, ""):
            book = Book()
            _, cmt = opened(book)
            head = book.rows[-1]["hash"]
            claim(book, cmt, "agent:a", "2026-12-07T18:10:00Z")
            book.rows[-1]["hash"] = value
            result, by = run(book)
            self.assertEqual(result["summary"]["as_of_head"], head)
            self.assertIn("unhashed_rows", by[cmt]["gaps"])

    def test_a_generation_is_a_number(self):
        for value, admitted in ((1, True), (1.0, True), (None, True), (2, False), ("1", False), (True, False), ([1], False)):
            book = Book()
            _, cmt = opened(book)
            claim(book, cmt, "agent:a", "2026-12-07T18:10:00Z", generation=value)
            _, by = run(book)
            self.assertEqual((value, by[cmt]["state"]), (value, "claimed" if admitted else "open"))
            self.assertEqual([r["code"] for r in by[cmt]["inadmissible"]], [] if admitted else ["E_STALE_GENERATION"])

    def test_an_empty_id_names_nothing(self):
        book = Book()
        mem, cmt = opened(book)
        book.add("claim", "agent:a", "2026-12-07T18:10:00Z", {"kind": "claim", "commitment": ""})
        book.rows[-1]["id"] = ""
        book.add("close", "human:ana", "2026-12-07T18:20:00Z",
                 {"kind": "verdict", "commitment": cmt, "evidence_refs": [{"ns": "git", "id": ""}]})
        result, by = run(book)
        self.assertEqual([(o["id"], o["names"], o["code"]) for o in result["summary"]["orphans"]],
                         [(None, None, "E_REF_NOT_FOUND")])
        self.assertEqual((by[cmt]["state"], by[cmt]["inadmissible"][0]["code"]), ("open", "E_MISSING_FIELD"))

    def test_an_array_that_holds_no_reference_is_no_evidence(self):
        for items, closed in (([False], False), ([{}], False), ([{"ns": "git"}], False), ([{"ns": "git", "id": 7}], False),
                              ([], False), ({"ns": "git", "id": "a"}, False), ([None, {"ns": "git", "id": "a"}], True)):
            book = Book()
            _, cmt = opened(book)
            book.add("close", "human:ana", "2026-12-07T18:20:00Z",
                     {"kind": "verdict", "commitment": cmt, "evidence_refs": items})
            _, by = run(book)
            self.assertEqual((items, by[cmt]["state"]), (items, "closed" if closed else "open"))
            self.assertEqual([r["code"] for r in by[cmt]["inadmissible"]], [] if closed else ["E_MISSING_FIELD"])

    def test_an_outcome_record_finds_the_closure_it_names(self):
        """By its id, the first commitment that a closure of that id closed, and no longer once it is reopened."""
        book = Book()
        mem, first = opened(book)
        _, second = opened(book)
        for cmt in (second, first):
            book.add("close", "human:ana", "2026-12-07T18:10:00Z",
                     {"kind": "verdict", "commitment": cmt, "evidence": mem}, row_id="op_same")
        book.add("annotate", "human:eva", "2026-12-07T18:20:00Z",
                 {"kind": "outcome", "target": "op_same", "value": "established"})
        _, by = run(book)
        self.assertEqual((by[first]["attainment"], by[second]["attainment"]), ("verified", "cited"))
        book.add("reopen", "human:ana", "2026-12-07T18:30:00Z", {"kind": "reopen", "commitment": first})
        book.add("annotate", "human:eva", "2026-12-07T18:40:00Z",
                 {"kind": "outcome", "target": "op_same", "value": "established"})
        _, by = run(book)
        self.assertEqual((by[first]["attainment"], by[second]["attainment"]), (None, "verified"))
        book.add("close", "human:ana", "2026-12-07T18:50:00Z",
                 {"kind": "verdict", "commitment": first, "evidence": mem}, row_id="op_same")
        book.add("annotate", "human:eva", "2026-12-07T19:00:00Z",
                 {"kind": "outcome", "target": "op_same", "value": "established"})
        _, by = run(book)
        self.assertEqual((by[first]["attainment"], by[second]["attainment"]), ("verified", "verified"))

    def test_an_outcome_record_that_names_no_actor_verifies_nothing(self):
        for actor, attainment in (("human:eva", "verified"), (None, "cited"), (7, "cited"), ("", "cited")):
            book = Book()
            mem, cmt = opened(book)
            close = book.add("close", "human:ana", "2026-12-07T18:10:00Z",
                             {"kind": "verdict", "commitment": cmt, "evidence": mem})
            book.add("annotate", actor, "2026-12-07T18:20:00Z",
                     {"kind": "outcome", "target": close, "value": "established"})
            _, by = run(book)
            self.assertEqual((actor, by[cmt]["attainment"]), (actor, attainment))

    def test_a_time_with_no_utc_form_is_refused_and_not_a_traceback(self):
        for value in ("0001-01-01T00:00:00+00:01", "9999-12-31T23:59:59-00:01", "tomorrow", ""):
            done = subprocess.run([sys.executable, str(ROOT / "tools" / "replay_state.py"), "--as-of", value, str(EXAMPLE)],
                                  capture_output=True, text=True)
            self.assertEqual((value, done.returncode, "Traceback" in done.stderr), (value, 64, False))
        first = datetime.datetime(1, 1, 1, tzinfo=datetime.timezone.utc)
        self.assertEqual(replay_state.format_time(first), "0001-01-01T00:00:00Z")


class LedgerLevelTests(unittest.TestCase):
    def test_rows_without_a_hash_are_read_and_the_gap_is_said(self):
        book = Book()
        mem = book.add("capture", "agent:a", "2026-12-01T10:00:00.123Z", {"body": "seen", "kind": "note"}, hashed=False)
        cmt = book.add("commit", "agent:a", "2026-12-01T10:00:01.123Z", {"body": "do", "source": mem, "tags": ["x"]}, hashed=False)
        book.add("claim", "agent:a", "2026-12-01T10:00:02.123Z", {"commitment": cmt}, hashed=False)
        result, by = run(book)
        self.assertEqual((by[cmt]["state"], by[cmt]["holder"], by[cmt]["lease"]), ("claimed", "agent:a", "none"))
        self.assertIn("unhashed_rows", by[cmt]["gaps"])
        self.assertIn("no_regime_marker", by[cmt]["gaps"])
        self.assertIsNone(result["summary"]["as_of_head"])

    def regime(self, book, ts, **body):
        base = {"spec_version": "2.5", "reader_rules_version": "2.5", "implementation": "test",
                "commit": "0000000", "effective_from": ts, "affects": ["claims"]}
        base.update(body)
        return book.add("annotate", "system:migration", ts, {"body": "regime", "kind": "regime", "regime": base})

    def test_a_regime_gives_older_claims_a_lease_and_they_can_be_taken_over(self):
        book = Book()
        mem = book.add("capture", "agent:a", "2026-12-01T10:00:00Z", {"body": "seen", "kind": "note"}, hashed=False)
        cmt = book.add("commit", "agent:a", "2026-12-01T10:00:01Z", {"body": "do", "source": mem}, hashed=False)
        old = book.add("claim", "agent:gone", "2026-12-01T10:00:02Z", {"commitment": cmt}, hashed=False)
        self.regime(book, "2026-12-07T21:00:00Z", closes_unhashed_lane=True,
                    legacy_lease_until="2026-12-07T21:00:00Z")
        _, by = run(book)
        self.assertEqual((by[cmt]["holder"], by[cmt]["lease"], by[cmt]["lease_from_regime"]),
                         ("agent:gone", "ended", True))
        self.assertNotIn("no_regime_marker", by[cmt]["gaps"])
        claim(book, cmt, "agent:new", "2026-12-07T21:30:00Z", takes_over=old, generation=2,
              lease_until="2026-12-07T22:15:00Z")
        _, by = run(book)
        self.assertEqual((by[cmt]["holder"], by[cmt]["generation"], by[cmt]["lease"]), ("agent:new", 2, "ended"))
        self.assertEqual(by[cmt]["inadmissible"], [])

    def test_a_claim_after_the_regime_without_a_lease_has_none(self):
        book = Book()
        self.regime(book, "2026-12-07T21:00:00Z", legacy_lease_until="2026-12-07T21:00:00Z")
        _, cmt = opened(book, "2026-12-07T21:10:00Z")
        claim(book, cmt, "agent:a", "2026-12-07T21:11:00Z")
        _, by = run(book)
        self.assertEqual(by[cmt]["lease"], "none")

    def test_after_the_lane_is_closed_a_row_without_a_hash_is_not_read(self):
        book = Book()
        _, cmt = opened(book)
        self.regime(book, "2026-12-07T21:00:00Z", closes_unhashed_lane=True)
        book.add("claim", "agent:a", "2026-12-07T21:05:00.000Z", {"commitment": cmt}, hashed=False)
        result, by = run(book)
        self.assertEqual(by[cmt]["state"], "open")
        self.assertEqual(by[cmt]["inadmissible"][0]["code"], "E_CHAIN_BROKEN")
        self.assertEqual(len(result["summary"]["violations"]), 1)

    def test_the_verifier_reads_a_regime_that_closes_the_lane_as_a_cutover(self):
        book = Book()
        _, cmt = opened(book)
        self.regime(book, "2026-12-07T21:00:00Z", closes_unhashed_lane=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "ledger.jsonl"
            path.write_text(book.text())
            before = verify_ledger.verify(str(path))
            book.add("claim", "agent:a", "2026-12-07T21:05:00Z", {"commitment": cmt}, hashed=False)
            path.write_text(book.text())
            after = verify_ledger.verify(str(path))
        self.assertEqual((before["verdict"], before["regimes"][0]["closes_unhashed_lane"]), ("verified", True))
        self.assertEqual((after["verdict"], after["unhashed_post_cutover"]), ("failed", 1))

    def test_a_row_naming_no_commitment_is_reported_apart(self):
        book = Book()
        claim(book, "cmt_0badc0de", "agent:a", "2026-12-07T18:01:00Z")
        result, _ = run(book)
        self.assertEqual(result["summary"]["orphans"][0]["code"], "E_REF_NOT_FOUND")

    def test_a_commit_without_an_id_creates_nothing_and_is_reported(self):
        book = Book()
        opened(book)
        book.add("commit", "human:ana", "2026-12-07T18:01:00Z",
                 {"body": "no id", "kind": "commitment"}, hashed=False)
        del book.rows[-1]["id"]
        book.add("commit", "human:ana", "2026-12-07T18:02:00Z",
                 {"body": "no id either", "kind": "commitment"}, hashed=False)
        del book.rows[-1]["id"]
        result, _ = run(book)
        self.assertEqual(len(result["commitments"]), 1)
        self.assertEqual([o["code"] for o in result["summary"]["orphans"]],
                         ["E_MISSING_FIELD", "E_MISSING_FIELD"])

    def test_an_outcome_record_that_names_nothing_touches_no_commitment(self):
        book = Book()
        _, cmt = opened(book)
        book.add("annotate", "agent:reviewer", "2026-12-07T18:01:00Z",
                 {"body": "checked something", "kind": "outcome", "value": "established"}, hashed=False)
        _, by_id = run(book)
        self.assertNotIn("unhashed_rows", by_id[cmt]["gaps"])

    def test_a_reference_whose_id_is_not_text_is_not_read(self):
        book = Book()
        mem, cmt = opened(book)
        book.add("close", "human:ana", "2026-12-07T18:05:00Z",
                 {"body": "done", "kind": "verdict", "commitment": cmt, "evidence": mem,
                  "evidence_refs": [{"ns": "git", "id": {"path": "a"}}, {"ns": "ledger", "id": mem}]})
        _, by_id = run(book)
        self.assertEqual(by_id[cmt]["evidence_refs"], [{"ns": "ledger", "id": mem}])
        self.assertEqual(by_id[cmt]["attainment"], "cited")

    def test_the_v23_function_agrees_where_no_row_is_refused(self):
        result = replay_state.replay(str(ROOT / "examples" / "sample-ledger.jsonl"), AS_OF)
        only = result["commitments"][0]
        self.assertEqual((only["state"], only["holder"], only["inadmissible"]), ("closed", "agent:claude", []))


def acceptance_example():
    """The example ledger: one commitment taken over and verified, one declined and blocked."""
    b = Book()
    b.add("annotate", "system:setup", "2026-12-07T18:00:00Z", {
        "body": "This ledger is written under the 2.5 reader rules from its first row", "kind": "regime",
        "regime": {"spec_version": "2.5", "reader_rules_version": "2.5", "implementation": "example",
                   "commit": "0000000", "effective_from": "2026-12-07T18:00:00Z",
                   "affects": ["claims", "closures", "evidence"], "closes_unhashed_lane": True}},
        row_id="ann_0000aa01")
    b.add("annotate", "system:setup", "2026-12-07T18:00:00Z", {
        "body": "Rows without a hash are not accepted after this row", "kind": "lane_cutover"},
        row_id="ann_0000aa0f")
    mem = b.add("capture", "human:ana", "2026-12-07T18:01:00Z",
                {"body": "Checkout fails on an empty cart", "kind": "observation"}, row_id="mem_0000aa02")
    cmt = b.add("commit", "human:ana", "2026-12-07T18:02:00Z", {
        "body": "Fix checkout on an empty cart", "kind": "commitment", "source": mem,
        "work_ref": {"authority": "tracker.example.com", "kind": "issue", "id": "SHOP-123"},
        "acceptor": "human:ana",
        "criteria": {"version": "1", "ref": "docs/checkout-acceptance.md"},
        "plan": {"property": "checkout succeeds on an empty cart",
                 "observation": {"ns": "monitor", "source": "monitor:checkout-probe", "id": "empty-cart"},
                 "window": "P7D", "verifier": "human:ana"}}, row_id="cmt_0000aa03")
    first = b.add("claim", "agent:alpha", "2026-12-07T18:05:00Z", {
        "body": "Taking the checkout fix", "kind": "claim", "commitment": cmt, "generation": 1,
        "lease_until": "2026-12-07T18:50:00Z"}, row_id="op_0000aa04")
    b.add("annotate", "agent:alpha", "2026-12-07T18:40:00Z", {
        "body": "Reproduced; the null check is next", "kind": "progress", "target": cmt, "commitment": cmt,
        "lease_until": "2026-12-07T19:25:00Z"}, row_id="ann_0000aa05")
    b.add("claim", "agent:beta", "2026-12-07T19:00:00Z", {
        "body": "Trying to take it while the lease is live", "kind": "claim", "commitment": cmt,
        "takes_over": first}, row_id="op_0000aa06")
    b.add("claim", "agent:beta", "2026-12-07T19:30:00Z", {
        "body": "Taking over: the lease ended at 19:25", "kind": "claim", "commitment": cmt, "generation": 2,
        "lease_until": "2026-12-07T20:15:00Z", "takes_over": first}, row_id="op_0000aa07")
    proof = b.add("capture", "agent:beta", "2026-12-07T19:50:00Z",
                  {"body": "Null check added in src/payment.ts; 42 of 42 tests pass", "kind": "evidence"},
                  row_id="mem_0000aa08")
    close = b.add("close", "agent:beta", "2026-12-07T19:55:00Z", {
        "body": "Merged and verified in staging", "kind": "verdict", "commitment": cmt, "evidence": proof,
        "outcome": "fulfilled", "evidence_refs": [
            {"ns": "ledger", "id": proof},
            {"ns": "git", "source": "example.com/acme/shop", "id": "src/payment.ts", "rev": "4fcde24"}]},
        row_id="op_0000aa09")
    b.add("annotate", "human:ana", "2026-12-07T20:30:00Z", {
        "body": "Reran the empty-cart probe against staging", "kind": "outcome", "target": close,
        "commitment": cmt, "value": "established", "checked": "content",
        "evidence_refs": [{"ns": "monitor", "source": "monitor:checkout-probe", "id": "empty-cart-871"}]},
        row_id="ann_0000aa0a")
    second = b.add("commit", "human:ana", "2026-12-07T20:35:00Z",
                   {"body": "Add a regression test for the empty cart", "kind": "commitment", "source": mem},
                   row_id="cmt_0000aa0b")
    b.add("release", "agent:alpha", "2026-12-07T20:40:00Z", {
        "body": "Not taking this one", "kind": "release", "commitment": second, "disposition": "refused"},
        row_id="op_0000aa0c")
    b.add("claim", "agent:gamma", "2026-12-07T20:45:00Z", {
        "body": "Taking the regression test", "kind": "claim", "commitment": second, "generation": 1,
        "lease_until": "2026-12-07T21:30:00Z"}, row_id="op_0000aa0d")
    b.add("release", "agent:gamma", "2026-12-07T21:00:00Z", {
        "body": "Waiting on the payments team's fixture", "kind": "release", "commitment": second,
        "disposition": "blocked", "party": "team:payments"}, row_id="op_0000aa0e")
    return b


class ExampleTests(unittest.TestCase):
    def test_the_stored_example_is_the_one_built_here(self):
        self.assertEqual(EXAMPLE.read_text(), acceptance_example().text())

    def test_the_example_verifies_and_replays_as_the_text_says(self):
        self.assertEqual(verify_ledger.verify(str(EXAMPLE), "strict")["verdict"], "verified")
        result = replay_state.replay(str(EXAMPLE), AS_OF)
        first, second = result["commitments"]
        self.assertEqual((first["state"], first["holder"], first["generation"], first["outcome"],
                          first["attainment"]), ("closed", "agent:beta", 2, "fulfilled", "verified"))
        self.assertEqual([r["code"] for r in first["inadmissible"]], ["E_ALREADY_CLAIMED"])
        self.assertEqual((second["state"], second["holder"], second["generation"]), ("open", None, 1))
        self.assertEqual(second["declines"][0]["by"], "agent:alpha")
        self.assertNotIn("no_regime_marker", first["gaps"])

    def test_the_sample_ledger_of_earlier_versions_is_untouched(self):
        rows = [json.loads(line) for line in (ROOT / "examples" / "sample-ledger.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 6)
        self.assertEqual(verify_ledger.verify(str(ROOT / "examples" / "sample-ledger.jsonl"))["verdict"], "verified")


if __name__ == "__main__":
    if "--write-example" in sys.argv:
        EXAMPLE.write_text(acceptance_example().text())
        print(f"wrote {EXAMPLE}")
    else:
        unittest.main()
