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
