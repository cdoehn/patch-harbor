# Standalone bootstrap contract

The current State/Result handoff contains the passive chat instructions,
`environment.json` and a separate `tools/pyz_bootstrap.py`. Environment version 3
binds the helper path, size and complete SHA-256. The helper is an executable
resource requiring explicit caller trust; it is never imported as document data.
There is no embedded Markdown program, wheel fallback or old-package migration.

The caller pins the original reference SHA-256 independently, validates all
mandatory current package data and prepares one private runtime. The helper
checks outer structure, descriptor/version relationships, bytes and finite PYZ
profile before preparing the canonical runtime. Its preliminary assessment does
not replace full native reference validation. Semantic rejection never permits
fallback around invalid paths, corrupt mandatory data or a binding mismatch.
A reference may report an unavailable runtime; obtain a matching trusted Core
without changing the original reference or claiming native validation succeeded.

Size override is explicit per call. It does not relax hashes, paths, format,
version or repository binding. API details are in [python-api.md](python-api.md),
resource layout in [chat-handoff.md](chat-handoff.md), and operator instructions
in `patchharbor help packages` and the delivered helper's `--help`.

The source template lives at `docs/development/templates/CHAT_INSTRUCTIONS.md`.
The build verifies its separate helper reference and capability/version literals
without executing helper code. Prepared wheels and PYZs carry their exact own
resources. CWD, target repository documents and another installation are never
resource fallbacks. Package resource paths stay unchanged by source relocation.

Zero-commit diagnosis and multi-commit Tasks are both supported. Each actual
project state must pass its own agreed gate before its commit. Result evidence
records real outcomes, including partial progress after failure. The project
chooses its testing and publication policy; see [workflow.md](workflow.md) for
PatchHarbor development. No commit count implies a push or release permission.

Offline bootstrap, current version rejection, resource provenance, source
relocation and sequential Execute behavior retain their real Apply test gates.
Linux results are not represented as native Windows or CIFS acceptance.
