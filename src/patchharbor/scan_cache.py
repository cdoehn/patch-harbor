"""Disposable SQLite classifications, separate from authoritative replay state.

Every lookup follows a fresh complete SHA-256 read. No timestamps grant a hit,
and cached data never supplies executable payloads or an execution receipt.
"""
from __future__ import annotations

from dataclasses import asdict
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys

from patchharbor import _pyz_resource_id
from patchharbor import bundle_version
from patchharbor.bundle_limits import bundle_read_limit
from patchharbor.platform.filesystem import path_kind, PathKind
from patchharbor.platform.private_directory import create_private_directory
from patchharbor.temporary_resources import create_private_file

try:
    import sqlite3
except ImportError:
    sqlite3 = None

SCHEMA = 1
MAX_ROWS = 10000  # Eviction only; never limits package admission.
MAX_DOCUMENT_BYTES = 4096


def _loaded_build() -> str:
    if _pyz_resource_id is not None:
        return 'pyz:' + _pyz_resource_id
    # Unprepared editable sources cannot claim a stable producer across processes.
    # Reuse within this loaded source process only; installed canonical builds
    # have a content-bound identity and persist across watcher restarts.
    import secrets
    return 'source-session:' + secrets.token_hex(32)


_BUILD = _loaded_build()


def namespace(policy) -> str:
    document = {'schema': SCHEMA, 'build': _BUILD, 'version': bundle_version.__version__,
                'python': list(sys.version_info[:2]), 'policy': asdict(policy),
                'force': bundle_read_limit(1) is None, 'reader': 'exchange-classification-1'}
    return sha256(json.dumps(document, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _private_entry(path: Path, *, directory=False) -> bool:
    if path_kind(path) is not (PathKind.DIRECTORY if directory else PathKind.REGULAR_FILE):
        return False
    metadata = path.lstat()
    if not directory and metadata.st_nlink != 1:
        return False
    if os.name == 'posix' and (metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) & 0o077):
        return False
    return True


def _readwrite_database_uri(path: Path) -> str:
    """Encode a native absolute SQLite filename without importing network modules.

    SQLite's URI parser needs percent-encoded filesystem bytes and mode=rw.
    Keep the authority empty, including for drive paths and UNC-style paths;
    native VFS support still decides whether that path can be opened.
    """
    if not path.is_absolute():
        raise ValueError('SQLite cache path must be absolute')
    raw = os.fsencode(path.as_posix())
    if not raw.startswith(b'/'):
        raw = b'/' + raw
    safe = b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~/:'
    encoded = ''.join(chr(value) if value in safe else f'%{value:02X}' for value in raw)
    return 'file://' + encoded + '?mode=rw'


class ScanCache:
    """Best-effort local facts; invalid/busy/unavailable caches are misses."""

    def __init__(self, paths, policy):
        self.root = paths.state_directory / 'scan-cache'
        self.path = self.root / 'classifications-v1.sqlite3'
        self.scope = namespace(policy)
        self.available = True

    def _open(self):
        if sqlite3 is None or not self.available:
            return None
        if path_kind(self.root) is PathKind.MISSING:
            try:
                create_private_directory(self.root)
            except FileExistsError:
                pass
        if not _private_entry(self.root, directory=True) or self.root.resolve() != self.root:
            return None
        if path_kind(self.path) is PathKind.MISSING:
            try:
                descriptor = create_private_file(self.path)
            except FileExistsError:
                pass
            else:
                os.close(descriptor)
        if not _private_entry(self.path) or self.path.stat().st_size > 128 * 1024 * 1024:
            return None
        for suffix in ('-journal', '-wal', '-shm'):
            sidecar = self.path.with_name(self.path.name + suffix)
            if path_kind(sidecar) is not PathKind.MISSING and not _private_entry(sidecar):
                return None
        connection = sqlite3.connect(_readwrite_database_uri(self.path), uri=True, timeout=0.02)
        try:
            connection.execute('PRAGMA trusted_schema=OFF')
            connection.execute('PRAGMA temp_store=MEMORY')
            version = connection.execute('PRAGMA user_version').fetchone()[0]
            if version == 0:
                if connection.execute("SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchone():
                    connection.close()
                    return None
                with connection:
                    connection.execute('BEGIN IMMEDIATE')
                    connection.execute('CREATE TABLE facts (scope TEXT NOT NULL, digest TEXT NOT NULL, '
                        'document TEXT NOT NULL, checksum TEXT NOT NULL, PRIMARY KEY(scope,digest))')
                    connection.execute('PRAGMA user_version=1')
            elif version != SCHEMA:
                connection.close()
                return None
            columns = connection.execute('PRAGMA table_info(facts)').fetchall()
            if [r[1] for r in columns] != ['scope', 'digest', 'document', 'checksum']:
                connection.close()
                return None
            return connection
        except BaseException:
            connection.close()
            raise

    @contextmanager
    def _connection(self):
        connection = self._open()
        try:
            yield connection
        finally:
            if connection is not None:
                connection.close()

    def get(self, digest: str):
        if sqlite3 is None or not self.available:
            return None
        try:
            with self._connection() as connection:
                if connection is None:
                    return None
                row = connection.execute(
                    'SELECT document,checksum FROM facts WHERE scope=? AND digest=? '
                    "AND typeof(document)='text' AND typeof(checksum)='text' AND length(checksum)=64 "
                    'AND length(CAST(document AS BLOB)) <= ?',
                    (self.scope, digest, MAX_DOCUMENT_BYTES)).fetchone()
                if row is None:
                    return None
                raw, checksum = row
                if sha256(raw.encode()).hexdigest() != checksum:
                    return None
                return json.loads(raw)
        except (sqlite3.Error, OSError, ValueError, UnicodeError, RecursionError):
            self.available = False
            return None

    def put(self, digest: str, document: dict) -> None:
        if sqlite3 is None or not self.available:
            return
        raw = json.dumps(document, sort_keys=True, separators=(',', ':'), allow_nan=False)
        if len(raw.encode()) > MAX_DOCUMENT_BYTES:
            return
        try:
            with self._connection() as connection:
                if connection is None:
                    return
                with connection:
                    connection.execute('INSERT OR REPLACE INTO facts VALUES (?,?,?,?)',
                        (self.scope, digest, raw, sha256(raw.encode()).hexdigest()))
                    count = connection.execute('SELECT count(*) FROM facts').fetchone()[0]
                    if count > MAX_ROWS:
                        connection.execute('DELETE FROM facts WHERE rowid IN '
                            '(SELECT rowid FROM facts ORDER BY rowid LIMIT ?)', (count - MAX_ROWS,))
        except (sqlite3.Error, OSError, ValueError, UnicodeError, RecursionError):
            self.available = False
            return
