# Contributing

The Commitment Protocol is a specification. Contributions are most useful when they make it more precise, or show where two implementations could read it differently.

## Questions and ambiguities

Open an issue. Quote the passage, say how it can be read two ways, and, if you can, give a ledger that the two readings treat differently.

## Changes to the specification

A pull request that changes a spec file:

1. States which documents change and which of three kinds the change is. If two kinds seem to fit, the higher number applies.
   - **Additive** (a minor version, 2.x): a ledger may hold something new, and every ledger written before keeps its state and its verdict.
   - **Correction** (a patch version, 2.x.y): a ledger may hold nothing new. The change settles how to read something that the files in `spec/` left open, or makes a reference tool follow them. Every stored line and every stored hash stays as it is. The state or the verdict may change only for a ledger that holds such a thing, and the changelog names each such thing.
   - **Breaking** (a major version): any other change after which a ledger, signal or verifier verdict that was valid before becomes invalid, or its meaning changes.
2. Uses the requirement keywords of [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) (MUST, SHOULD, MAY) for normative statements.
3. Updates [CHANGELOG.md](./CHANGELOG.md).
4. Keeps the reference verifier and the sample ledger consistent with the text, and adds a test for any new verdict.

## Running the checks

Python 3 is the only requirement:

```bash
python3 -m unittest discover -s tests -v
python3 tools/verify_ledger.py examples/sample-ledger.jsonl
```

## Licence

By contributing you agree that your contribution is licensed under the [MIT License](./LICENSE).
