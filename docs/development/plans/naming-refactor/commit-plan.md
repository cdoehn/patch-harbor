# Naming refactor — Bundle 125

Explicit user scope: rename the 98 reviewed definitions and all executable references,
including tests. Pure structural cleanup on dev; product version remains 2.0.1.
CLI commands, serialized keys, format markers, package versions, failure reasons,
safety policies and behavior remain unchanged. No compatibility aliases are introduced.

The machine-readable [rename map](rename-map.json) lists 19 classes and 79 functions
or methods. It is an inventory of this migration, not a runtime compatibility table.

## Six real cleanup states

Each OFF-PLAN cleanup commit includes its callers, imports and affected tests.
These are six C steps, not artificial W/R/C phases for a new feature.

- `NAME-01.C`: refactor: name shared reference capture and publication explicitly (20 definitions).
- `NAME-02.C`: refactor: distinguish reference resources and bundle publication outcomes (15 definitions).
- `NAME-03.C`: refactor: describe snapshot transformations and validation side effects (15 definitions).
- `NAME-04.C`: refactor: name monitor observation publishers and queries explicitly (7 definitions).
- `NAME-05.C`: refactor: clarify release validation profiling and test evidence names (6 definitions).
- `NAME-06.C`: refactor: align reference test names fixtures and naming documentation (35 definitions).

## Acceptance

- Dev performs syntax, static import/reference and exact-delta checks only.
- Apply installs each state in order, then runs the full parallel suite once with
  `tools/run_tests.py --suite all --workers auto --report PATH` before its commit.
- The bundle imposes no additional worker limit. No serial test gate is added.
- Persisted reports bind the tested source, collection and actual outcomes.
- A failed gate retains successful commits and the uncommitted state, and stops
  before installing the next state. No rollback or automatic retry is performed.
- Acceptance is pending until the actual Apply Result confirms all six commits.
- No push, tag, release, GitHub workflow or deployment is part of this bundle.

## Contracts and documentation

Use the current repository specification and existing behavior tests as the
behavioral contract. This change only aligns Python names with those contracts.
State and Result producers share reference infrastructure; execute-only names stay
execution-specific. Historical plans and acceptance records are not rewritten.

Prepared phase: 6/6. Apply acceptance: pending.
