"""Transactional local POC revision/idempotency store; no runtime state."""
import json
import sqlite3
import logging
import os
import time
from threading import Lock, Condition, get_ident
from collections import deque
from weakref import WeakValueDictionary
from contextlib import contextmanager
from pathlib import Path


class _WriterGate:
    """FIFO admission for local writers; SQLite still arbitrates other processes.

    Admission never replays a transaction body. Queue time and SQLite acquisition
    share the configured busy timeout, rather than multiplying the wait budget.
    """
    def __init__(self):
        self.condition = Condition()
        self.waiters = deque()
        self.owner = None

    def acquire(self, deadline):
        ticket = object()
        with self.condition:
            if self.owner == get_ident():
                raise sqlite3.OperationalError('cannot start a transaction within a transaction')
            self.waiters.append(ticket)
            try:
                while self.owner is not None or self.waiters[0] is not ticket:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        error = sqlite3.OperationalError('database is locked')
                        error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                        raise error
                    self.condition.wait(remaining)
                self.waiters.popleft()
                self.owner = get_ident()
            except BaseException:
                self.waiters.remove(ticket)
                self.condition.notify_all()
                raise

    def release(self):
        with self.condition:
            self.owner = None
            self.condition.notify_all()


_writer_gates = WeakValueDictionary()
_writer_gates_lock = Lock()


def _writer_gate(path):
    key = (os.getpid(), str(Path(path).resolve()))
    with _writer_gates_lock:
        gate = _writer_gates.get(key)
        if gate is None:
            gate = _WriterGate()
            _writer_gates[key] = gate
        return gate


def sqlite_category(exc):
    code=getattr(exc,'sqlite_errorcode',0)&255
    if code in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):return 'contention'
    if code==sqlite3.SQLITE_MISUSE or str(exc).lower() in {
            'cannot start a transaction within a transaction','cannot commit - no transaction is active',
            'cannot rollback - no transaction is active'}:return 'transaction_state'
    return 'database_failure'


class WorkflowStore:
    def __init__(self, path, *, busy_timeout_ms=None, require_existing=False, expected_path=None):
        self.busy_timeout_ms = int(os.getenv('BUILDER_DATABASE_BUSY_TIMEOUT_MS', '3000')) if busy_timeout_ms is None else busy_timeout_ms
        if type(self.busy_timeout_ms) is not int or not 0 <= self.busy_timeout_ms <= 30000:
            raise ValueError('Database busy timeout must be between 0 and 30000 milliseconds.')
        self.metrics = {'reads': 0, 'writes': 0, 'contention': 0, 'failures': 0, 'slow_transactions': 0,
                        'lock_wait_seconds':0.0,'transaction_seconds':0.0}
        self.metrics_lock = Lock()
        self.path = str(path)
        self.require_existing = require_existing
        if not self.path.startswith(('postgresql://', 'postgres://')):
            candidate = Path(path)
            if require_existing or expected_path is not None:
                if not candidate.is_absolute() or expected_path is None or candidate.resolve() != Path(expected_path).resolve():
                    raise ValueError('Explicit absolute database path must match the approved persistence path.')
                if not candidate.is_file():
                    raise ValueError('Approved persistence database is missing; refusing initialization.')
                with sqlite3.connect(candidate.resolve().as_uri() + '?mode=ro', uri=True) as validation:
                    tables = {r[0] for r in validation.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if not {'builder_schema_migrations', 'revisions', 'runtime_runs'} <= tables:
                        raise ValueError('Approved persistence schema is missing; refusing initialization.')
            self.path = str(candidate.resolve())
        self.database = None
        if self.path.startswith(('postgresql://','postgres://')):
            from .postgres import PostgresDatabase
            self.database = PostgresDatabase(self.path,self.busy_timeout_ms)
        else:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as db:
                db.execute('PRAGMA journal_mode=WAL')
        from shared.operational_logging import log_event
        log_event(logging.getLogger(__name__), 'database.configuration.validated', status='ready',
                  component='postgresql' if self.database else 'sqlite',
                  database_identity=self.path if self.database is None else 'configured-postgresql',
                  require_existing=require_existing)
        with self.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS builder_schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
            version=db.execute('SELECT COALESCE(MAX(version),0) FROM builder_schema_migrations').fetchone()[0]
            if version>1:raise ValueError('The database schema is newer than this application.')
            db.execute('INSERT INTO builder_schema_migrations(version) VALUES (1) ON CONFLICT DO NOTHING')
            db.execute('CREATE TABLE IF NOT EXISTS revisions (workspace TEXT, workflow_id TEXT, version INTEGER, document TEXT NOT NULL, PRIMARY KEY(workspace, workflow_id, version))')
            db.execute('CREATE TABLE IF NOT EXISTS mutations (workspace TEXT, subject TEXT, key TEXT, fingerprint TEXT NOT NULL, response TEXT NOT NULL, PRIMARY KEY(workspace, subject, key))')
            db.execute('CREATE TABLE IF NOT EXISTS workspace_settings (workspace TEXT, key TEXT, value TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(workspace, key))')
            db.execute('CREATE TABLE IF NOT EXISTS knowledge_sources (workspace TEXT, source_id TEXT PRIMARY KEY, document TEXT NOT NULL, updated_at TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS governance_policies (workspace TEXT, policy_id TEXT PRIMARY KEY, document TEXT NOT NULL, updated_at TEXT NOT NULL)')

    def _connect(self):
        target = Path(self.path).as_uri() + '?mode=rw' if self.require_existing else self.path
        return sqlite3.connect(target, uri=self.require_existing, timeout=self.busy_timeout_ms / 1000)

    @contextmanager
    def transaction(self, *, write=True):
        if self.database is not None:
            started=time.monotonic()
            try:
                with self.database.transaction(write=write) as connection:
                    with self.metrics_lock:self.metrics['lock_wait_seconds']+=getattr(connection,'lock_wait_seconds',0)
                    yield connection
            except Exception as exc:
                from .postgres import DatabaseFailure
                if isinstance(exc,DatabaseFailure):
                    with self.metrics_lock:self.metrics['contention' if exc.category=='contention' else 'failures']+=1
                raise
            finally:
                with self.metrics_lock:
                    self.metrics['writes' if write else 'reads']+=1
                    self.metrics['transaction_seconds']+=time.monotonic()-started
                    if time.monotonic()-started>=1:self.metrics['slow_transactions']+=1
            return
        db = self._connect()
        started = time.monotonic()
        category = None
        lock_wait=0
        gate = _writer_gate(self.path) if write else None
        admitted = False
        try:
            if not write:
                db.execute('PRAGMA query_only=ON')
            waiting=time.monotonic()
            if gate is not None:
                gate.acquire(waiting + self.busy_timeout_ms / 1000)
                admitted = True
            remaining_ms = max(0, int(self.busy_timeout_ms - (time.monotonic()-waiting)*1000)) if write else self.busy_timeout_ms
            db.execute(f'PRAGMA busy_timeout={remaining_ms}')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            lock_wait=time.monotonic()-waiting
            yield db
            db.commit()
        except Exception as exc:
            db.rollback()
            code = getattr(exc, 'sqlite_errorcode', 0) & 255
            category = sqlite_category(exc) if isinstance(exc,sqlite3.DatabaseError) else None
            if category == 'contention':
                # Keep infrastructure failures typed across worker/model wrappers.
                # Do not attach SQL, database paths or provider/source values.
                exc.code = 'DATABASE_BUSY'
                exc.retryable = True
            logging.getLogger(__name__).warning('Database transaction failed (category=%s, code=%s, write=%s)', category, code, write, extra={
                'database_category': category, 'database_code': code, 'transaction_write': write,
                'transaction_seconds': round(time.monotonic() - started, 4)})
            raise
        finally:
            elapsed = time.monotonic() - started
            with self.metrics_lock:
                self.metrics['writes' if write else 'reads'] += 1
                self.metrics['lock_wait_seconds']+=lock_wait
                self.metrics['transaction_seconds']+=elapsed
                if category:
                    self.metrics['contention' if category == 'contention' else 'failures'] += 1
                if elapsed >= 1:
                    self.metrics['slow_transactions'] += 1
            if elapsed >= 1:
                logging.getLogger(__name__).info('Slow database transaction', extra={
                    'transaction_write': write, 'transaction_seconds': round(elapsed, 4)})
            db.close()
            if admitted:
                gate.release()

    @staticmethod
    def get(db, workspace, workflow_id, version=None):
        query = 'SELECT document FROM revisions WHERE workspace=? AND workflow_id=?'
        args = [workspace, workflow_id]
        if version is not None:
            query += ' AND version=?'
            args.append(version)
        row = db.execute(query + ' ORDER BY version DESC LIMIT 1' + (' FOR UPDATE' if getattr(db,'write',False) else ''), args).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def put(db, workspace, workflow):
        db.execute('INSERT OR REPLACE INTO revisions VALUES (?, ?, ?, ?)',
                   (workspace, workflow['workflow_id'], workflow['version'], json.dumps(workflow)))

    @staticmethod
    def list(db, workspace):
        rows = db.execute('SELECT r.document FROM revisions r WHERE r.workspace=? AND r.version=(SELECT MAX(s.version) FROM revisions s WHERE s.workspace=r.workspace AND s.workflow_id=r.workflow_id) ORDER BY r.workflow_id', (workspace,)).fetchall()
        return [json.loads(row[0]) for row in rows]


def configured_store(database, env, default, *, factory=WorkflowStore):
    """Live releases pin persistence explicitly; ordinary disposable stores remain supported."""
    from shared.operational_logging import log_event
    try:
        if env.get('BUILDER_DATABASE_REQUIRE_EXISTING', '0') not in {'0', '1'}:
            raise ValueError('BUILDER_DATABASE_REQUIRE_EXISTING must be 0 or 1.')
        strict = env.get('BUILDER_DATABASE_REQUIRE_EXISTING') == '1' or env.get('BUILDER_ENVIRONMENT') == 'production'
        selected = database or env.get('BUILDER_DATABASE_URL')
        if strict and not selected:
            raise ValueError('Live persistence requires explicit BUILDER_DATABASE_URL.')
        return factory(selected or default, require_existing=strict,
                       expected_path=env.get('BUILDER_DATABASE_EXPECTED_PATH') if strict else None)
    except (ValueError, sqlite3.DatabaseError):
        log_event(logging.getLogger(__name__), 'database.configuration.rejected', level=logging.ERROR,
                  status='rejected', error_code='DATABASE_CONFIGURATION_INVALID')
        raise
