"""Bounded operational metadata; durable database events remain authoritative."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import threading
import time

_context = ContextVar('builder_log_context', default={})
_lock = threading.Lock()
_FIELDS = frozenset('event status component request_id correlation_id workspace_id run_id step_id invocation_id parent_invocation_id attempt operation_id duration_ms error_code exception_type input_ref output_ref record_count payload_digest source_file source_line function_name state_version http_status method database_category database_code transaction_write database_identity require_existing job_id investigation_id retryable failure_timestamp'.split())
_NAMESPACES = ('runtime', 'workflow_api', 'planner', 'registry', 'connector_extension', 'shared')


def _safe(value):
    from registry.safety import reject_secrets
    if not isinstance(value, (str, int, float, bool)) and value is not None:
        return '[omitted]'
    if isinstance(value, str):
        try:
            reject_secrets(value)
        except Exception:
            return '[REDACTED]'
        value = re.sub(r'[\r\n\t\x00-\x1f]', ' ', value)[:512]
    return value


class OperationalFormatter(logging.Formatter):
    def format(self, record):
        values = {'component': record.name.split('.')[0], **getattr(record, 'builder_context', {}),
                  **{key: getattr(record, key) for key in _FIELDS if hasattr(record, key)}}
        if hasattr(record, 'transaction_seconds'):
            values.setdefault('duration_ms', round(record.transaction_seconds * 1000, 3))
        stamp = datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
        fields = ' | '.join(f'{key}={json.dumps(_safe(value), ensure_ascii=True)}'
                            for key, value in sorted(values.items()) if key in _FIELDS and value is not None)
        # Structured operations have a fixed event name; arbitrary provider messages
        # and exception text/locals are deliberately excluded from the file sink.
        message = _safe(record.getMessage()) if not values.get('event') else None
        filename = values.get('source_file', record.filename)
        lineno = values.get('source_line', record.lineno)
        function = values.get('function_name', record.funcName)
        return f'{stamp} | {record.levelname} | {record.name} | {filename}:{lineno} | {function} | {fields}' + (f' | message={json.dumps(message)}' if message else '')


class ApplicationFilter(logging.Filter):
    def filter(self, record):
        if record.name != 'root' and not record.name.startswith(_NAMESPACES):
            return False
        record.builder_context = {k: v for k, v in _context.get().items()
                                  if k not in {'source_file', 'source_line', 'function_name'}}
        return True



class ProcessRotatingFileHandler(RotatingFileHandler):
    def __init__(self, path, **options):
        self.owner_pid = os.getpid()
        super().__init__(path, **options)

    def _open(self):
        fd = os.open(self.baseFilename, os.O_CREAT | os.O_APPEND | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            os.fchmod(fd, 0o600)
            return os.fdopen(fd, self.mode, encoding=self.encoding, errors=self.errors)
        except BaseException:
            os.close(fd)
            raise

    def emit(self, record):
        if self.owner_pid != os.getpid():
            if self.stream is not None:
                self.stream.close()
                self.stream = None
            self.owner_pid = os.getpid()
            self.baseFilename = str(Path(self.baseFilename).with_name(f'builder-{self.owner_pid}.txt'))
        super().emit(record)


def configure_logging(env=None):
    """One private rotating file per process; never share rotation across workers."""
    env = os.environ if env is None else env
    directory = Path(env.get('BUILDER_LOG_DIR', str(Path(__file__).resolve().parents[1] / '.local/logs')))
    level = str(env.get('BUILDER_LOG_LEVEL', 'INFO')).upper()
    if level not in {'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'}:
        raise ValueError('BUILDER_LOG_LEVEL must be a standard logging level.')
    max_bytes = int(env.get('BUILDER_LOG_MAX_BYTES', 10 * 1024 * 1024))
    backups = int(env.get('BUILDER_LOG_BACKUPS', 5))
    if not 1024 <= max_bytes <= 1024 * 1024 * 1024 or not 1 <= backups <= 100:
        raise ValueError('Log rotation requires bounded positive size and retention.')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / f'builder-{os.getpid()}.txt'
    with _lock:
        root = logging.getLogger()
        for handler in list(root.handlers):
            if getattr(handler, '_builder_operational', False):
                root.removeHandler(handler)
                handler.close()
        # O_NOFOLLOW prevents an existing symlink from redirecting diagnostics.
        fd = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        os.fchmod(fd, 0o600)
        os.close(fd)
        handler = ProcessRotatingFileHandler(path, maxBytes=max_bytes, backupCount=backups, encoding='utf-8', delay=True)
        handler._builder_operational = True
        handler.setLevel(level)
        handler.addFilter(ApplicationFilter())
        handler.setFormatter(OperationalFormatter())
        root.addHandler(handler)
        for namespace in _NAMESPACES:
            logging.getLogger(namespace).setLevel(level)
    return path


@contextmanager
def log_context(**fields):
    token = _context.set({**_context.get(), **{k: v for k, v in fields.items() if k in _FIELDS}})
    try:
        yield
    finally:
        _context.reset(token)


def log_event(logger, event, *, level=logging.INFO, **fields):
    logger.log(level, event, extra={**{k: v for k, v in fields.items() if k in _FIELDS}, 'event': event}, stacklevel=2)


@contextmanager
def operation(logger, event, **fields):
    from inspect import currentframe
    frame = currentframe().f_back.f_back  # contextlib.__enter__ -> executing boundary
    fields.setdefault('source_file', Path(frame.f_code.co_filename).name)
    fields.setdefault('source_line', frame.f_lineno)
    fields.setdefault('function_name', frame.f_code.co_name)
    del frame
    with log_context(**fields):
        start = time.monotonic()
        source = {key: fields[key] for key in ('source_file', 'source_line', 'function_name')}
        log_event(logger, event + '.started', status='running', **source)
        completion = {}
        try:
            yield completion
        except BaseException as error:
            code = getattr(error, 'code', 'OPERATION_FAILED')
            log_event(logger, event + '.failed', level=logging.ERROR, status='failed',
                      error_code=code, exception_type=type(error).__name__, duration_ms=round((time.monotonic()-start)*1000, 3), **source)
            raise
        else:
            fields = dict(status='completed', duration_ms=round((time.monotonic()-start)*1000, 3), **source)
            fields.update(completion)
            failed = fields.get('status') == 'failed'
            log_event(logger, event + ('.failed' if failed else '.completed'), level=logging.ERROR if failed else logging.INFO, **fields)


def logged_operation(event):
    """Instrument coarse service boundaries, extracting identifiers only."""
    from functools import wraps
    from inspect import signature
    def decorate(function):
        parameters = signature(function)
        logger = logging.getLogger(function.__module__)
        @wraps(function)
        def wrapped(*args, **kwargs):
            bound = parameters.bind(*args, **kwargs).arguments
            auth = bound.get('auth')
            fields = dict(source_file=Path(function.__code__.co_filename).name,
                          source_line=function.__code__.co_firstlineno, function_name=function.__name__)
            request = bound.get('request')
            if isinstance(request, dict):
                fields['request_id'] = request.get('request_id')
            if isinstance(auth, dict):
                fields['workspace_id'] = auth.get('subject', {}).get('workspace_id')
            run = bound.get('run')
            if isinstance(run, dict):
                fields.update({k: run[k] for k in ('run_id', 'request_id', 'correlation_id', 'workspace_id') if k in run})
            with operation(logger, event, **fields) as completion:
                result = function(*args, **kwargs)
                if isinstance(result, dict):
                    code = result.get('status')
                    if type(code) is int and code >= 400:
                        data = result.get('data')
                        error = data.get('error') if isinstance(data, dict) else None
                        completion.update(status='failed', http_status=code, error_code=error.get('error_code') if isinstance(error, dict) else None)
                    reference = next((result[k] for k in ('query_id', 'result_id', 'artifact_id') if isinstance(result.get(k), str)), None)
                    if reference:completion['output_ref'] = reference
                    coverage = result.get('coverage')
                    count = coverage.get('returned_rows') if isinstance(coverage, dict) else result.get('record_count')
                    if type(count) is int:completion['record_count'] = count
                return result
        return wrapped
    return decorate


def current_log_context():
    return dict(_context.get())
