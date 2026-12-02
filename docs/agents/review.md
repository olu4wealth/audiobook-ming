# Review standards

Judgement calls for the review axis, on top of the repo's tooling (`ruff`, `pytest`) and the glossary.

## Claims match current behaviour

A docstring or comment states what the code does now. It does not record what was verified, what used to be
true, or what the author hopes. A change that makes an existing sentence false makes that sentence part of the
change.

## Cross-file claims count as code

`README`, `docs/hosted.md`, the spec record and the ADR tables are read as truth. A change that touches behaviour
they describe updates them in the same diff, and review checks them the same way. Facts that cannot be verified
offline — Kaggle's title-derived slug, Colab's cross-site iframe — belong in the doc only as the session
observed them.

## Vocabulary

Use `GLOSSARY.md` terms, including its `_Avoid_` lists. A synonym the glossary rejects is a violation, not a
style preference. See `docs/agents/domain.md`.

## What not to report

Anything the tooling already enforces: formatting, imports, lint, tests. Report behaviour and documentation.
