# CLI, scan cache and development cleanup — Bundle 126

Explicit user request, 4 December 2026. Development after 2.0.1; no release,
push, tag, CI or profiling measurements. Full English installed CLI help is
canonical. SHA-256 remains mandatory. SQLite classification reuse must not
replace current bytes, native execution validation, replay, recovery or locks.

## Sequential deliverables

1. CLI-01.W — Complete installed English command and topic help.
2. CLI-02.R — Outcome-driven, non-executing next-step guidance.
3. CLI-03.C — Shared colorful human presentation and help rendering.
4. CACHE-01.W — Persist exact-content classification in local SQLite; reuse SHA-256.
5. CACHE-02.R — Cache failure/isolation/invalidation and replacement regression cases.
6. CACHE-03.C — Consolidate cache codecs and observation reuse boundaries.
7. EVIDENCE-01.W — Require current test/build evidence, removing historical readers.
8. EVIDENCE-02.R — Current proof fixtures and malformed/downgrade coverage.
9. EVIDENCE-03.C — Remove frozen legacy proof names and consolidate evidence helpers.
10. DOCS-01.C — Relocate development material, remove duplicate CLI/obsolete docs.

Each entry is a real sequential state. Full parallel suite before every commit
in Apply, auto workers without an additional cap. No tests in Development;
static syntax, imports, links, binding and native package validation only.
Earlier successful commits remain on failure. No redundant final test run.
No performance improvement is claimed until later representative measurements.

## Acceptance

All public command/subcommand options, defaults, examples, limits, effects and
next steps are available without external documentation. Human decoration never
contaminates JSON or changes semantic outcomes. Next steps do not execute work,
claim future commits or invite unsafe retries.

Cache misses, corruption, contention, unavailable SQLite and new tool/policy
identities fall back to native classification. Content changes are detected even
when size/mtime are restored. Final Execute/archival/recovery checks remain fresh.
The cache is disposable; replay evidence is not. Current producer/consumer tests
remain; old-package rejection tests and supported Windows/Python adapters remain.

## Deferred measurements

Measure fixture preparation separately from product operations. Compare repeated
local and CIFS scenarios, idle/busy watcher, monitor refresh, bundle/pack/validate
and Execute with a controlled entrypoint. Record commit/runtime identity, input
hash, filesystem, wall/CPU time, RSS, bytes and subprocess counts locally.
Use separate cProfile, tracemalloc and strace diagnostic passes; confirm changes
with uninstrumented baselines. Reuse local profiling storage components, not pytest
phase attribution. No benchmark or new profiling runner is executed by this bundle.

## Correction bundle 127 — CLI-01.W continuation

Bundle 126 stopped at the first full Apply gate: 4,030 passed, one failed,
16 skipped. No commit was created. The installed watcher help had lost its
explicit Exchange configuration command and Termux/Android guidance when it
started using the common manual. Restore both practical operator instructions
in that common source, including every subsequent prepared state. Existing
installation and release gates remain intact; no success is claimed for a skip.

The correction is bound to failure Result 15c4efe4-98d6-412a-95e4-8fce6c197d85
(SHA-256 da8aac0f0320cb026653ec905e58caf9ccd64fe9c4ec14567ff2c1df2fb6206e).
Preserve the returned working state and all ten remaining phase IDs. Complete
CLI-01.W with the repair and its full Apply gate, then continue the nine remaining
states in order. No tests in Dev, profiling, push, tag, release or CI dispatch.

## Correction bundle 128 — CACHE-01.W continuation

Bundle 127 passed and committed CLI-01.W, CLI-02.R and CLI-03.C, ending at
ac977ca743012db1fe747d10234fe5545e7c3da2. Their reports and commits are preserved.
CACHE-01.W then failed: 4,039 passed, 18 failed, 16 skipped. All failures enter
Path.as_uri on CPython 3.14, which lazily imports urllib.request and SSL under
the installed-runtime tests' network-denial guard. No network request was made.

Encode the SQLite filename URI directly from filesystem bytes without importing
network modules. Preserve mode=rw, exact filenames (including URI metacharacters),
private storage and cache fallback. Add a fresh-process regression that denies
network-module imports and uses real SQLite with special native filenames.
Propagate the repair through every remaining prepared state.

Bind this continuation to failure Result d4a26c85-460b-47a5-9848-bc927d472429,
SHA-256 fab5d7fa5f009b21c4c73318d68b482a3cbad8a973f34e9ef2e3d4b93f899c6d.
Continue the seven remaining phase IDs, starting with CACHE-01.W. Each keeps its
complete parallel Apply gate. Do not repeat the successful CLI prefix, reset
Git, run Dev tests, profile, push, tag, release or dispatch CI.

## Correction bundle 129 — EVIDENCE-01.W continuation

Bundle 128 passed and committed all three CACHE phases, ending at
777a093c2f372d11c71f4d29580b27d6be1bca7c. Together with the three accepted CLI
commits, six of the original ten deliverables are complete and preserved.
EVIDENCE-01.W then stopped with 4,072 passed, one failed and 16 skipped tests.
Its synthetic parallel report fixture omitted the now-required per-worker proof
mapping. The current report validator correctly rejected this incomplete fixture.

Complete the fixture for both busy and idle workers, independently copy proof
maps, and exercise both empty and populated assignments. Check that the intact
fixture is accepted before corrupting it, and reject missing or divergent proofs
from either worker. Keep the product validator and full Apply gates unchanged.
Propagate this correction through all four remaining prepared states.

This continuation is bound to failure Result 62b1051f-e5a4-4298-afbe-5165014d3194,
SHA-256 7d906adcfc636d9114f8d3659841ca617ae54dd0c8ec235f4dd7ea1282e2550a.
Continue EVIDENCE-01.W, EVIDENCE-02.R, EVIDENCE-03.C and DOCS-01.C in that order,
each with its own complete parallel Apply gate and real commit. No successful
prefix is repeated; no Git reset, Dev tests, measurements, push, tag, release or CI.

## Correction bundle 130 — EVIDENCE-03.C continuation

Bundle 129 passed and committed EVIDENCE-01.W and EVIDENCE-02.R, ending at
22828a794cda1854739071bd0fe92222b916c0d2. The worker fixture correction passed;
the last completed full gate reported 4,097 passed and 16 skipped tests.
Eight of the ten deliverables are committed. Their existing evidence remains.

EVIDENCE-03.C stopped before its test gate: deleting the legacy helper left
an extra blank line at the end of tools/acceptance_catalog.py. The regular
git diff --check gate rejected that whitespace. Remove exactly that terminal
blank line in both remaining states, retaining all prior work and gate checks.
Also inspect each entire pending commit diff statically, including the already
retained changes, so whitespace exposed only after a deletion is checked.

Bind this continuation to failure Result 5b3c1d69-4ca2-4f95-9163-b2f7cbb4424e,
SHA-256 20bac950a6d20f83ca834c3742daefa7ddb9019a2d595e1e2a802fe1efb336c1.
Continue EVIDENCE-03.C then DOCS-01.C with their complete parallel Apply gates.
Do not repeat the eight successful commits. No Dev tests, measurements, Git
reset, push, tag, release or CI dispatch. EVIDENCE-03.C has no test result yet.

## Correction bundle 131 — DOCS-01.C continuation

Bundle 130 passed and committed EVIDENCE-03.C, ending at
3968329d70004a9a76b3c7cd543fa2e70e2ec0a4. Nine deliverables are complete.
DOCS-01.C then failed with 4,012 passed, 82 failed, 16 skipped tests and one
collection error. Pack's source-only template lookup and two test oracles still
used the removed root template path; a test also imported the moved examples
from their old Python namespace. The pack lookup failure caused downstream
publication, failure-category, CLI and workflow checks to fail before their
intended operation. The accepted prefix and retained documentation moves remain.

Share the source-template path between the bundle and pack readers; use the
existing bounded directory resource reader for every nested parent and preserve
force-size policy and producer identity. Update only the obsolete test paths
and example import. Add coverage for own-source selection, a missing canonical
template, hostile CWD/root lookalikes and links in each relocated parent.
The installed/PYZ resource names, error contracts and security gates stay intact.

Bind the final continuation to Result 3c9b4019-af76-4998-8b06-0917ec7095aa,
SHA-256 594802673ee972f1807fa3ac43d07dd32b1ecbea544655384d1fb9f50ec1a382.
Complete DOCS-01.C with its full parallel Apply gate before its real commit.
No prior commit is repeated; no Dev tests, profiling, push, tag, release or CI.
