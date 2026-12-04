# Development and Apply gates

Develop code and test definitions in the development workspace. Prepare real
sequential states in one repository-bound bundle. Do not execute test bodies,
fixtures or test subprocesses in Dev. Static syntax/import analysis, collection
and native package validation do not constitute behavioral acceptance.

Apply installs one state, runs its complete parallel suite, verifies the report
and source binding, then creates that commit. Only after a successful gate may
the next state be installed. Preserve successful commits and the actual failed
working state. Bind a correction to the resulting evidence; never erase progress.
Use automatic available workers without an additional manual cap. Each real
W/R/C state has its own gate; do not install the final state and manufacture
intermediate commits. No redundant final suite follows the last successful gate.

Commits may be grouped into a larger bundle when they are coherent, complete and
individually reviewable. Follow Work (usable behavior), Right (contract and edge
cases), Clean (structure without new behavior). A delivery starts no CI, push,
tag, release, installer or service replacement unless explicitly authorized.
The current bundle authorizes native Apply execution only.

Product performance measurements are deferred to a separate explicit task.
Record preparation separately from operation time, bind measurements to actual
inputs/builds and use local storage. Do not claim optimization results from
static inspection or instrumentation-free guesses. Test gates remain mandatory;
normal test reports are evidence of tests, not product performance benchmarks.
