# PatchHarbor 2.0.4

This release packages the repository rename corrections after 2.0.3.
Publication requires the [complete release gates](release-runtime.md) on the
exact release commit.

## Changes

- The canonical GitHub repository is now
  [cdoehn/patchharbor](https://github.com/cdoehn/patchharbor).
- README badges, release and installation links, development documentation,
  and existing evidence links use the canonical repository name.
- The CI handoff verifier reads and validates workflows and artifacts from
  the renamed repository. The native acceptance lanes and release gates are
  unchanged.
- Distribution metadata, the standalone bootstrap, package examples and
  current-version checks consistently identify version 2.0.4.

- Cache and profiling test fixtures explicitly close their SQLite connections
  after committing or rolling back. Delayed resource warnings no longer leak
  into unrelated CLI warning checks.

## Updating

Version 2.0.4 accepts only packages produced for 2.0.4. There is no package,
Python API or replay-state migration. Unsupported existing packages are
preserved and rejected. Public CLI aliases and the separate deprecated
ScriptBundle runner remain available.

After installing 2.0.4, create a fresh State Bundle with `patchharbor bundle`.
The installed operator manual is available through `patchharbor --help` and
`patchharbor help`. Updating source does not update an installed watcher or CLI.

## Release files

The official workflow builds and verifies the exact candidate bytes and only
publishes them after the native acceptance gates succeed:

- `patchharbor-2.0.4.pyz`
- `patchharbor-2.0.4-py3-none-any.whl`
- `patchharbor-2.0.4.tar.gz`
- `runtime-manifest.json`
- `SHA256SUMS`

The manifest binds the source commit and runtime identity. Verify the checksums
and an independently trusted PYZ hash before importing the portable runtime.
