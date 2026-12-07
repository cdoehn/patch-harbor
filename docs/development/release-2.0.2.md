# PatchHarbor 2.0.2

This version packages the development since 2.0.1. Publication requires the
[complete release gates](release-runtime.md) on the exact release commit.

## Changes

- `patchharbor bundle` creates a State Bundle containing the current repository
  state. Execute creates a Result Bundle documenting an actual execution. Both
  can be used as references for the next Task Bundle.
- An explicit per-command `--force` option can override bundle size and count
  limits. Integrity checks, repository bindings and safe-path checks remain
  mandatory.
- Installed CLI help contains the complete English command and workflow
  instructions, including next steps. Terminal output uses consistent colors
  and supports plain output; development documentation lives under
  `docs/development`.
- A disposable local SQLite cache reuses SHA-256-bound artifact classifications.
  Cache corruption, contention or unsafe cache paths cannot authorize a task;
  the final repository and execution checks remain fresh.
- Execution outcome, Result publication and attempt persistence are separate
  facts. A late persistence failure preserves the original execution evidence.
  The watcher validates complete worker responses and schedules from immutable
  completion facts.
- Shared JSON decoding rejects duplicate keys, non-finite numbers and invalid
  version types. Malformed local state produces explicit domain errors without
  rewriting it. Internal helpers, naming and test evidence contracts are
  consolidated.

## Updating

Version 2.0.2 accepts only packages produced for 2.0.2. There is no package,
Python API or replay-state migration. Existing unsupported files are preserved
and rejected rather than silently converted. Public CLI aliases and the
separate deprecated ScriptBundle runner remain available.

After installing 2.0.2, create a fresh State Bundle from the actual repository
with `patchharbor bundle`. Use `patchharbor help installation` and
`patchharbor help packages` for the installed operational instructions.
Updating repository source alone does not update an installed watcher or CLI.

## Release files

The official workflow builds and verifies the exact candidate bytes, then
publishes these files after native acceptance succeeds:

- `patchharbor-2.0.2.pyz`
- `patchharbor-2.0.2-py3-none-any.whl`
- `patchharbor-2.0.2.tar.gz`
- `runtime-manifest.json`
- `SHA256SUMS`

The manifest binds the source commit and runtime identity. Verify the checksums
and an independently trusted PYZ hash before importing the portable runtime.
