# Disposable classification cache

The installed operator interface is `patchharbor help cache`.

SQLite is optional standard-library infrastructure. One private local directory
under RegistrationUserPaths.state_directory/scan-cache contains a bounded facts
cache; it never shares a database or lifecycle with exchange/state.json.
Every scan captures full current bytes and their SHA-256 before lookup. Facts
contain only kind and closed, parsed binding fields. They never contain a
ValidatedTaskBundle, payloads, authorization or completion receipts.

Namespace: cache schema, loaded canonical producer identity, exact product
version, Python major/minor, all resource policy values and request-local force.
Unprepared source processes use an ephemeral namespace because they cannot claim
an immutable loaded producer across restarts. Installed wheel/PYZ builds reuse
facts across requests and restarts, including same-version distinct builds.

SQLite rows are bounded and checksummed; schema, typed binding, private directory,
regular-file/hardlink/sidecar checks precede use. Unsupported schemas are not
migrated. Busy, missing, corrupt or unavailable SQLite falls back to native
classification without resetting replay. Optional failures disable further
SQLite work for that scan. Eviction removes cache rows only. Interruptions remain
interruptions. Monitor observation does not populate this cache.

A hit is a classification of a fresh content identity, not proof of execution.
The selected package is reopened, fully classified and matched again. Repository
binding, final identity, replay and lock gates retain their independent checks.
Recovery and archival continue reading their own complete native evidence.
Fresh file hashing is deliberately retained on CIFS. No metadata-only skip,
partial-file checksum, alternate digest, faster-Python claim or measurement is
introduced. Future optimizations require representative local product measurements.
