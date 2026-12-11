# Debian and APT release engineering

User-facing installation and update instructions live in
`patchharbor help installation`; manpages and completion are generated from the
installed wheel's parsers and help topics. No separate CLI manual is maintained.

## Build and installed acceptance

`scripts/debian_package.py` maps only the audited full wheel into system
`dist-packages` and shared data, supplies two isolated system-Python launchers,
and generates Bash/man assets without executing a product command. The package
has no maintainer scripts, service activation, triggers or writable user state.
It depends on Ubuntu's Python >=3.10 and Git; installation does not invoke pip.
The original wheel, canonical PYZ and Debian inventory are cross-checked before
the six-file release manifest and SHA256SUMS can be written.

The manual prepare workflow builds once and attests that DEB with
`actions/attest`. Three separate blocking jobs install exactly that package into
fresh Ubuntu 22.04, 24.04 and 26.04 AMD64 containers, using each image's system
Python (3.10, 3.12, 3.14). Image dependency setup may use the network; all package
installation and consumer proofs run with Docker networking disabled.

Each ordinary-user proof checks both installed commands, the public API origin,
a new repository's State -> harmless bound Task -> manual Execute -> Result,
and a canonical export whose hash equals the released PYZ. Completion includes
nested commands such as `runtime export`; both manpages are installed. No watcher
may be started or enabled. Reinstallation, upgrade when a prior published DEB
exists, and purge must preserve normal-user state, registry, repositories,
Exchanges and application-owned PYZ files. The first DEB release explicitly
records reinstallation, not a fictional older-version upgrade. Every later
packaging revision requires its real preceding published package and verifies
its attestation and downloaded hash before use.

The publisher requires the original three JSON reports, full commit/byte/host
bindings and the repository/workflow/source-bound attestation. The original 13
native/Windows/Docker acceptance lanes remain mandatory. No successful test
receipt from a different SHA, modified input or skipped lane substitutes for it.

## One-time publishing configuration

The preparation bundle does not change remote configuration or create keys.
Before the later authorized publication:

- Configure GitHub Pages with **GitHub Actions** as its source; allow the intended
  publication branch in the `github-pages` environment.
- Supply a dedicated GnuPG signing key as a secret of the `github-pages` environment
  `PATCHHARBOR_APT_SIGNING_KEY` (armored private key), and its passphrase, if any,
  as `PATCHHARBOR_APT_SIGNING_PASSPHRASE`.
- Pin the full uppercase primary fingerprint in the `github-pages` environment variable
  `PATCHHARBOR_APT_SIGNING_FINGERPRINT`. Retain the private key securely outside
  GitHub; never put it in source, artifacts or the public site.
- Use current hosted runner tooling with `gh attestation verify` support. The
  workflow requests narrowly scoped attestation, contents and Pages permissions.

The preflight fails before release publication if Pages/key configuration is
missing or the key identity differs. GnuPG uses a fresh private keyring, imports
only that dedicated key, and removes the keyring/agent afterward. Its public key
is shipped at `patchharbor.asc`; the release notes repeat its fingerprint.

## Publication, idempotency and recovery

The publisher first verifies every public GitHub release download against the
original prepared files. It then reads the generated `apt-repository` branch,
checks its signatures, signed inventory and immutable pool hashes, adds the new
DEB, and signs Release, InRelease and Release.gpg. No unrecognized previous site
or changed package identity is accepted. An identical retry retains all bytes.

Before deployment, all three LTS profiles install from the signed local APT
source using Signed-By with networking disabled. Package pin/hold and purge are
included. Only after these proofs match does the publisher atomically advance
the metadata branch with a normal non-force ref update, deploy Pages, and compare
every public site download with the approved inventory. The release-wide
concurrency group prevents overlapping publishers. Conflicting branch writers
must refresh their inputs; no forced update is permitted.

The site contains public packages, signed indices, public key and a small index
page only. Report artifacts remain separate. Retain `published.json`,
`debian-verification.json`, all Ubuntu proofs and `apt-published.json` durably.
If deployment or verification fails after the GitHub release was published,
that is partial completion. Retry the explicit publisher with the same prepared
Run-ID and bytes, resolving the reported failure; never rebuild/replace assets.

## Packaging revisions

`debian_revision=1` produces `patchharbor_VERSION-1_amd64.deb` under `vVERSION`.
Revision 2 uses `patchharbor_VERSION-2_amd64.deb` and `vVERSION-deb.2`, and so on.
Both prepare and publish receive the same explicit revision. A packaging-only
change keeps the product version and canonical Core-PYZ hash unchanged. The
preceding revision must be published, remain available and pass a real upgrade
proof. Product changes use a new product version and require fresh State Bundles.
A new revision never moves an old tag or overwrites an old asset.

References: [Debian archive format](https://manpages.debian.org/trixie/dpkg-dev/deb.5.en.html),
[GitHub artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations),
[Pages deployment](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).
