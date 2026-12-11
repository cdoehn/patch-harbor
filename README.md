# PatchHarbor

[![Latest GitHub release](https://img.shields.io/github/v/release/cdoehn/patchharbor)](https://github.com/cdoehn/patchharbor/releases/latest)
[![Tests for the displayed Main commit](https://raw.githubusercontent.com/cdoehn/patchharbor/test-status/tests.svg)](https://github.com/cdoehn/patchharbor/actions/workflows/acceptance-tests.yml?query=branch%3Amain)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](#install-and-discover-the-workflow)
[![MIT license](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Platforms: Linux and Windows](https://img.shields.io/badge/platforms-Linux%20%7C%20Windows-lightgrey)](#install-and-discover-the-workflow)

PatchHarbor connects an AI coding assistant with a real Git repository. It captures
an exact **State Bundle**, accepts a reviewed **Task Bundle**, executes that task
locally, and returns a **Result Bundle** containing the actual repository state,
logs and execution outcome. The assistant can then continue from verified evidence.

Tasks are bound to a specific repository, commit and working state. Execute checks
that binding, protects concurrent work with locks and records replay evidence.
It runs trusted scripts with your permissions; it is not a sandbox and does not
promise that a script will test, commit or push anything. A watcher can process
an Exchange directory, and the terminal monitor shows observed activity.

## Install and discover the workflow

Requires CPython **3.10+** and Git for repository operations.

For a **system-wide installation on Linux**, install pipx with your distribution's
package manager, then install the published release wheel directly from GitHub.
The explicit shared paths below also work with older pipx versions that report
`unrecognized arguments: --global`:

```sh
sudo env PIPX_HOME=/opt/pipx \
  PIPX_BIN_DIR=/usr/local/bin \
  PIPX_MAN_DIR=/usr/local/share/man \
  pipx install "https://github.com/cdoehn/patchharbor/releases/download/v2.0.4/patchharbor-2.0.4-py3-none-any.whl"
```

This installs both `patchharbor` and `patchharbor-watcher` for all users.
These settings place the environment under `/opt/pipx` and expose the commands
in `/usr/local/bin`; see [pipx's global installation guide](https://pipx.pypa.io/stable/how-to/configure-paths.html#install-for-all-users).
**Installing the package does not start the watcher or create or enable an
autostart service.** Watcher operation is a separate, explicit step described by
`patchharbor help watcher`. Use the same `PIPX_HOME`, `PIPX_BIN_DIR` and
`PIPX_MAN_DIR` values for later pipx upgrades or uninstallation.

Alternatively, build and install directly from the released Git tag:

```sh
sudo env PIPX_HOME=/opt/pipx \
  PIPX_BIN_DIR=/usr/local/bin \
  PIPX_MAN_DIR=/usr/local/share/man \
  pipx install "git+https://github.com/cdoehn/patchharbor.git@v2.0.4"
```

Replace `@v2.0.4` with `@dev` to install the development branch. The release wheel
is the recommended route for the artifact published and checked by release CI.
The standalone Core-PYZ in [GitHub Releases](https://github.com/cdoehn/patchharbor/releases)
contains Core only; the full package above includes the watcher.

The installed CLI is the complete, English operator manual:

```sh
patchharbor --help
patchharbor help workflow
patchharbor help installation
patchharbor COMMAND --help
```

It includes every command and option, next steps, package preparation, polling,
monitor keys, size overrides, failure recovery and safe updates. Use
`patchharbor help` to start. There is no separate CLI manual to keep in sync.

State, Task and Result packages must match the running PatchHarbor version and
its current formats. Old packages are not migrated. Create a fresh State after
updating the tool. SHA-256 remains the content-integrity algorithm.

## Development and integration

The [development index](docs/development/README.md) contains specifications,
architecture, plans, testing and release procedures. The
[Python API contract](docs/development/python-api.md) describes integrations.
The generated `CHAT_INSTRUCTIONS.md` inside each reference bundle is the handoff
contract for that particular repository state; its source template is maintained
under `docs/development/templates`.

Licensed under the [MIT License](LICENSE).
