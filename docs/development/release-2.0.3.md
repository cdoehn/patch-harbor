# PatchHarbor 2.0.3

This version introduces the shared CLI help presentation. Publication requires
the [complete release gates](release-runtime.md) on the exact release commit.

## Changes

- Main commands and subcommands use an alphabetic register with a readable tree,
  descriptions, examples and next steps derived from the actual CLI grammar.
- Semantic terminal colors distinguish headings, commands, options and values.
  Plain output, redirected streams, narrow terminals, limited encodings,
  `--no-color`, `NO_COLOR` and `TERM=dumb` retain readable output.
- Core and the standalone watcher share the same help parser and renderer.
  Help and errors respect their selected output streams. Showing help never
  starts the watcher or performs repository operations.
- Required arguments, choices, repeatable options, mutually exclusive groups,
  aliases and hidden commands are represented consistently across public routes.
- The presentation dependency boundary is explicit and checked transitively.
  Engineering guidance is recorded in [help presentation](help-presentation.md).
- The GitHub README installation guidance is retained, including shared pipx
  paths for older pipx versions and separate watcher startup.

## Updating

Version 2.0.3 accepts only packages produced for 2.0.3. There is no package,
Python API or replay-state migration. Unsupported existing packages are
preserved and rejected. Public CLI aliases and the separate deprecated
ScriptBundle runner remain available.

After installing 2.0.3, create a fresh State Bundle with `patchharbor bundle`.
The installed operator manual is available through `patchharbor --help` and
`patchharbor help`. Updating source does not update an installed watcher or CLI.

## Release files

The official workflow builds and verifies the exact candidate bytes and only
publishes them after the native acceptance gates succeed:

- `patchharbor-2.0.3.pyz`
- `patchharbor-2.0.3-py3-none-any.whl`
- `patchharbor-2.0.3.tar.gz`
- `runtime-manifest.json`
- `SHA256SUMS`

The manifest binds the source commit and runtime identity. Verify the checksums
and an independently trusted PYZ hash before importing the portable runtime.
