# Complete runtime releases

The existing `acceptance-tests.yml` workflow has three explicit
`workflow_dispatch` actions: `prepare`, `none` (acceptance) and `publish`.
There are no push, tag, scheduled or automatic retry triggers. Every official
build and every release from 1.8.0 onward requires its own Core-PYZ as well as
wheel and built sdist. From 2.0.5 the complete release also includes the full DEB package. A source archive supplied by GitHub does not replace them.
The workflow is generic: filenames derive from the requested actual version.

The release operator records the complete confirmed Execute commit and verifies
that it was normally pushed to `dev`. Development records the permitted static or runtime checks separately.
Execute must complete its full parallel suite before each
actual commit. The Execute entrypoint never tags, runs CI or publishes a release.
Historical releases are not rebuilt or relabeled.

Preserve the repository's LF attributes for canonical Core sources, packaged
API documentation and license. Native Windows checkouts must produce the same
PYZ bytes as Linux. The distribution probe captures its own host metadata before
installing the export audit hook; the public export remains guarded against
network and subprocess operations on every platform.

1. Dispatch `prepare` on `dev` with `release_version`, `expected_commit` (full
   40-character SHA) and a unique `handoff_id`. The job refuses a different or
   dirty checkout or an existing conflicting tag. It builds once, installs
   wheel and sdist freshly, exports through API/CLI/PYZ without Git or network,
   and runs the clean/dirty public consumer proof. Preparation needs no tag or
   previous CI. The `patchharbor-prepared-release` artifact holds the exact
   candidate assets and evidence for 14 days. Record its Run-ID and download it.
2. Check the candidate manifest and full hashes, and record whether the release
   tag already exists. A separately authorized new tag is created only
   after the complete acceptance run succeeds. Never move an existing tag or
   overwrite its assets.
3. Dispatch `none` with the same full `expected_commit` and another unique
   `handoff_id`. This runs the existing 13 native Python/Linux/Windows/shell and
   Docker lanes. Wait for the complete run and retain its Run-ID. On failure,
   correct the proved failure through Execute before trying a new candidate.
   Never treat a green run at another HEAD as release approval. Branch
   integration and tag creation follow the current explicit release order.
   Keep the tag on the exact accepted commit. Existing tags are never moved.
4. Dispatch `publish` on the same commit with `release_version`,
   `expected_commit`, `acceptance_run_id` and `prepared_run_id`. It verifies the
   successful exact-commit preparation run, downloads its original files,
   validates all acceptance artifacts and compares every lane's canonical PYZ
   hash with the candidate. No candidate rebuild occurs. An existing exact tag
   is mandatory before writing a release. Write permission exists only here.
5. The publisher creates a marked draft or resumes only its own matching draft,
   uploads the exact six files without clobber, downloads all draft assets and
   compares them with the originals, then publishes. It downloads the published
   assets again and saves `published.json`. An already identical published
   release is verified and recorded without rewriting it. Conflicts stop the
   operation. GitHub has no atomic multi-asset publication transaction.
6. Verify the explicitly requested branch integration, tag and downloaded
   artifacts. Prefer a normal fast-forward when applicable; verify both heads
   immediately before an authorized update. Never force a branch or tag.

The [2.0.5 release notes](release-2.0.5.md) describe the current source and
package-version transition. The earlier `patchharbor help installation`
records its historical preparation; local candidates never replace GitHub
gates. Each publication or installation requires its own authorization.

Example preparation and acceptance dispatches (set the actual full values):

```bash
gh workflow run acceptance-tests.yml --repo cdoehn/patchharbor --ref dev -f release_action=prepare -f release_version="$VERSION" -f expected_commit="$COMMIT" -f handoff_id="$PREPARE_ID"
gh workflow run acceptance-tests.yml --repo cdoehn/patchharbor --ref dev -f release_action=none -f expected_commit="$COMMIT" -f handoff_id="$CI_ID"
gh workflow run acceptance-tests.yml --repo cdoehn/patchharbor --ref dev -f release_action=publish -f release_version="$VERSION" -f expected_commit="$COMMIT" -f acceptance_run_id="$CI_RUN" -f prepared_run_id="$PREPARE_RUN" -f handoff_id="$PUBLISH_ID"
```

The required download files for a version `X.Y.Z` are:

- `patchharbor-X.Y.Z.pyz`
- `patchharbor-X.Y.Z-py3-none-any.whl`
- `patchharbor-X.Y.Z.tar.gz`
- `patchharbor_X.Y.Z-1_amd64.deb` (revision 1 by default)
- `runtime-manifest.json`
- `SHA256SUMS`

`runtime-manifest.json` is UTF-8 JSON with `marker:
"patchharbor-runtime-release"`, integer `format_version: 2`, `version`, full
`source_commit`, `tag`, `runtime`, `debian`, `integration_capabilities` and
`capability_host`. `runtime` contains `filename`, integer `size`, full `sha256`,
`profile`, `requires_python` and `content_id`. Capabilities are queried from the
actual PYZ and bound to the observed OS, machine, Python and implementation.
They do not imply the same host capabilities on another platform. A prepared
manifest's `tag` names the intended release; it does not assert that a tag exists.
Release provenance is external metadata and does not alter canonical PYZ bytes.

`SHA256SUMS` has five LF-terminated lines, sorted by filename, each containing
the full lowercase SHA-256, two spaces and the basename. It includes the
manifest and four built files, and excludes itself. The manifest contains
neither its own hash nor a checksum-file hash. Assets contain no local absolute
paths, private logs, secrets or work directories.

Copy final download evidence and the machine-readable downstream handoff to
the project's durable Exchange reports area. Include Bundle/Result identity,
full commit, release/download URLs, actual PYZ bytes/hash, native CI links,
capabilities and consumer proofs. Expiring Actions storage or a draft alone
does not complete publication. An administrator's ability to bypass this
workflow is not a product guarantee. [Consumer instructions](runtime-export.md)
explain independent hash trust and the direct import path.

## Required DEB and APT gates

See [the DEB/APT procedure](debian-release.md). Preparation additionally builds
one Debian package from the checked wheel and attests its exact bytes. Three
required installed-package jobs use Ubuntu 22.04/3.10, 24.04/3.12 and 26.04/3.14
AMD64. Their immutable reports accompany the original preparation artifact.
The ordinary 13 acceptance lanes remain required and unchanged.

Publication verifies these reports and the repository/workflow/commit-bound
GitHub attestation before any release write. It preflights the configured Pages
site and dedicated signing key. After public release download verification,
it stages and signs the APT source, proves Signed-By installation on all three
LTS profiles, commits the immutable pool to `apt-repository`, deploys Pages and
compares every public download with the accepted site. Preserve
`debian-verification.json` and `apt-published.json` with `published.json`.
A completed GitHub release with a failed Pages deployment is partial completion:
repeat the explicit publication against identical assets; never rebuild them.

Packaging-only revisions use `debian_revision=2` (or later) and a distinct tag
`vX.Y.Z-deb.2`. They must preserve the product version and canonical PYZ hash,
prove an upgrade from the preceding revision and retain all previously released
files. Neither the old product tag nor old DEB bytes may be replaced.
