# Parallel test evidence

Current development policy is [workflow.md](workflow.md): tests execute only in
Apply, using the full parallel suite before every commit. Dev prepares source,
tests and static checks. No extra worker cap, serial gate or final duplicate run.
Past Pixel/CI-only exceptions remain in Git history, not in this active policy.

## Runner and isolation

`tools/run_tests.py` delegates scheduling to pytest-xdist. The Apply gate uses
`--suite all --workers auto --report PATH`; auto follows available xdist workers.
Reports belong outside tested source inputs, with a unique output path per run.
Only the controller writes each report atomically. Worker restarts are disabled;
worker termination, failed collection or incomplete evidence fails the gate.
The launcher does not add a test/suite timeout. Supported lower-level mode
options are implementation tools, not permission to change the current gate.

Fixtures isolate repositories, HOME/XDG directories, temporary paths, registry,
locks and source copies. Process-state guards check CWD, environment, sys.path,
random state and signal handlers, restoring leaked state after reporting failure.
Intentional dynamic imports are cleaned up explicitly; ordinary lazy imports are
not universally unloaded. Stateful caches need explicit isolation. Packaging
uses private source copies. Tests never install/start a real systemd service.

## Current controller contract

`tools/test_evidence.py` transports pytest/xdist events; `tools/test_results.py`
validates evidence; `tools/result_io.py` stores it. The current report format is
2. Historical format 1 is rejected; it is not upgraded using frozen test names.
Acceptance proofs use explicit stable proof IDs and variants from the current
catalogue, independently of function names or parameter display labels.

Each expected worker must finish, including workers without allocated tests.
Worker receipts bind run ID, source/environment, collection, proof assignments,
report count and the order-independent report hash. The controller checks every
collected test's setup/call/teardown, failures, duplicate or missing phases,
subtests and worker consistency. A pytest success code alone is insufficient.
Skips stay visible and are not represented as passed tests. Collection-only
reports never prove test execution. Test order, timing and worker assignment are
not acceptance identities; source bytes and environment are.

The binding includes source bytes, Python, platform, pytest, xdist and selected
Windows engine. A source change invalidates prior evidence for the next gate.
Reports from a previous build remain historical evidence. Failed or incomplete
runs are preserved and cannot be relabeled successful. Test timing keeps setup,
call and teardown separate; see [test-timing.md](test-timing.md).

## Manual CI and release evidence

The existing workflow uses manual workflow_dispatch only. It retains all native
Linux, Windows, PowerShell and Docker gates and their complete blocking test
coverage. Codex does not dispatch CI as a side effect of a development bundle.
Only explicit authorization starts publication or release work. Linux results
do not replace native Windows or CIFS evidence.

Current build reports use format 2, test_report_format 2 and explicit artifact
roles. The read-only handoff CI reviewer requires exact commit, platform/Python,
job and artifact bindings, complete report sets, current proof variants and
actual completion. It does not dispatch, poll, silently retry or infer success
from a green status without artifacts. GitHub summaries remain diagnostic and
do not weaken any release validator or gate.

`tools/verify_test_modes.py` is an explicit separate diagnostic comparison tool.
It is not a normal Dev/Apply gate and must not run without an appropriate request.
Its serial/parallel fixtures do not authorize a serial project suite. Product
profiling and resource measurements are deferred as specified in the active plan.
