# PatchHarbor development

Operator instructions live in the installed English CLI: `patchharbor --help`,
`patchharbor help` and command/subcommand `--help`. This directory contains
engineering contracts and records, not another operator CLI reference.

## Current contracts

- [Current package/version contract](specification/CURRENT_PACKAGE_CONTRACT.md)
- [Protocol and reference format](protocol-2.md)
- [Python API and integration examples](python-api.md)
- [Standalone handoff resources](chat-handoff.md)
- [CLI help presentation boundary](help-presentation.md)
- [Core-PYZ artifact](runtime-artifact.md) and [bootstrap boundary](runtime-bootstrap.md)
- [Bundle resource boundaries](bundle-size-limits.md)
- [SQLite scan classification cache](scan-cache.md)

## Working on PatchHarbor

- [Development and Apply workflow](workflow.md)
- [Current CLI/cache/cleanup commit plan](cli-cache-cleanup/commit-plan.md)
- [Test parallelism](test-parallelism.md), [timing](test-timing.md) and [diagnostics](test-diagnostics.md)
- [Release procedure](release-runtime.md) and [2.0.5 release preparation](release-2.0.5.md) and [DEB/APT release procedure](debian-release.md)
- [Specification history](specification/SPECIFICATION.md) and [plan history](plans/2.0.0/commit-plan.md)

Historical plans and specification changelogs describe their recorded builds.
They do not reactivate old formats, compatibility promises, test execution in Dev,
automatic CI or release tasks. The current package contract and current explicit
user instruction take precedence. Historical evidence is not rewritten as a new
successful run. Removed duplicate/operator/legacy documents remain in Git history.

The source template is [templates/CHAT_INSTRUCTIONS.md](templates/CHAT_INSTRUCTIONS.md).
Its installed and generated resource name remains `CHAT_INSTRUCTIONS.md`.
The source API document is packaged as `python-api.md`; changing the source
location does not change those artifact contracts. Executable integration
examples live in `examples/` and are tested through their actual consumers.


The [outcome and data-contract refactoring plan](plans/right-contracts/commit-plan.md)
covers the next development bundle and its independent full-suite Apply gates.
