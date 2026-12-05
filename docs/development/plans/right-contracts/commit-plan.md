# Correct outcomes and strict boundaries

The current development version supports only its current contracts, without
package migration. This bundle makes invalid states and ambiguous inputs fail
explicitly while retaining repository locks, byte verification and replay rules.

Each state is installed and fully tested in Apply before its commit is created.
Dev performs static analysis only. Apply uses automatic workers without a cap.
No push, CI dispatch, version change, release or product profiling is included.

| State | Scope | Acceptance |
| --- | --- | --- |
| OUTCOME-01.W | Derive primary outcome flags from validated variants | Contradictory constructor/wire facts rejected |
| OUTCOME-02.R | Keep attempt persistence separate from execution and publication | Late ledger errors preserve the observed child result |
| OUTCOME-03.C | Share outcome decoding and publication invariants | Readers and monitor use the same domain contract |
| WORKER-01.W | Validate complete worker response into typed completion | Schema and actual process completion must agree |
| WORKER-02.R | Reject malformed protocol and contradictory scheduling status | Error, idle and consumed task remain distinct |
| WORKER-03.C | Derive scheduler presentation from validated completion | One interpretation for native events and polling |
| DATA-01.W | Strict current JSON schemas and input failure boundaries | Invalid versions/nesting produce domain errors |
| DATA-02.R | Exercise file and API rejection paths | Invalid bytes never rewrite configuration or replay state |
| DATA-03.C | Remove permissive parser paths and document contracts | One strict decoder; standalone recipe helpers remain independent |

Entrypoint outcome, Result publication and subsequent attempt persistence are
independent observations. A published Result is immutable evidence from before
final ledger bookkeeping; completion may report a later persistence failure.
No new automatic retries, rollback, weakened admission or old-schema migration
are introduced. Process cancellation and genuine programming errors retain their
own handling; a broad catch-all is not an input validation strategy.


Outcome decisions: primary success/timeout/interruption and bundle-attempted flags
are derived from validated variants. Reader and monitor share the primary decoder.
Execute JSON version 3 additionally exposes final attempt persistence; published
Result run evidence retains its publication-time status. No legacy decoder or
migration is introduced. Later ledger failures never replace original child facts.
