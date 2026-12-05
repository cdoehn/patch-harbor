# Shared domain operations after 2.0.1

This bundle extracts repeated operations without changing formats, CLI behavior,
locks, admission decisions or SHA-256 checks. These are ten Clean steps on the
already accepted Work/Right behavior. Each step is a real sequential source state
with its own full Apply gate; no empty commits or later state installed early.

| Commit | Scope | Contracts retained |
| --- | --- | --- |
| DUP-01.C | Shared JSON decoding | UTF-8/BOM handling, schema ownership, domain errors and registry field diagnostics |
| DUP-02.C | Registry mapping consistency | Exact ID/path match and every check before/after locking |
| DUP-03.C | CLI argument registration | Options, help, destinations, defaults and aliases |
| DUP-04.C | Private diagnostics writes | Exclusive temporary file, byte content, atomic replace and cleanup |
| DUP-05.C | Emergency report finalization | Original failure and best-effort rescue semantics |
| DUP-06.C | Exchange selected-record lookup | Fresh snapshot inside lock, distinct start/finish/retry rules |
| DUP-07.C | Worktree record capture | Distinct discovery paths, fresh reads and conversion rejection |
| DUP-08.C | Execute CLI footer | Output streams, JSON separation, one notice and original exit code |
| DUP-09.C | Watcher package fixture | Scenario-specific native scripts and independent assertions |
| DUP-10.C | Release run verification | Commit/branch/event/workflow/attempt binding and separate job gates |

Only syntax, imports, exact diffs and native package validation run in Dev.
Apply runs the full suite with automatic workers before each commit. Failed
states and successful preceding commits remain available for correction. No
push, CI dispatch, version change, release or product benchmark is part of this
bundle.

The runtime recipe parser stays self-contained: build-backend profile loading
uses an explicit small module inventory, independently of the installed package.
Canonical recipe serialization and the standalone bootstrap are unchanged.
Repeated identity and filesystem observations at different times remain required;
sharing code must never reuse an old observation in place of a new check.
