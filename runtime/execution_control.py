"""Durable execution fencing around synchronous provider adapters.

Python cannot kill an arbitrary in-flight SDK call safely. The caller returns on
stop/deadline, late results are discarded, and subsequent dispatch is fenced.
External submissions interrupted after dispatch require provider reconciliation.
"""
from contextvars import ContextVar, copy_context
from queue import Queue, Empty
from threading import Thread, Lock, BoundedSemaphore
import logging
import os
import time

from .service import RuntimeFailure

_execution_check = ContextVar('runtime_execution_check', default=None)
model_limits_required = ContextVar('runtime_model_limits_required', default=False)
invocation_deadline = ContextVar('runtime_invocation_deadline', default=None)


class InvocationCapacity:
    """No waiting queue: unfinished calls retain a slot even after caller timeout.

    This is a per-process bound on synchronous adapter threads, not a promise that
    Python can terminate an uncooperative SDK or undo a remote submission.
    """
    def __init__(self, limit):
        if type(limit) is not int or not 1 <= limit <= 256:
            raise ValueError('Invocation concurrency must be between 1 and 256.')
        self.limit = limit
        self.slots = BoundedSemaphore(limit)
        self.lock = Lock()
        self.active = set()
        self.abandoned = set()
        self.rejected = 0
        self.closed = False
        self.completed_calls = 0
        self.failed_calls = 0
        self.call_seconds = 0.0

    def acquire(self):
        with self.lock:
            if self.closed or not self.slots.acquire(blocking=False):
                self.rejected += 1
                raise RuntimeFailure('PROVIDER_CAPACITY_EXHAUSTED', 'Provider execution capacity is occupied; retry only under the runtime policy.', 503)
            identity = object()
            self.active.add(identity)
            return identity

    def abandon(self, identity):
        with self.lock:
            if identity in self.active:self.abandoned.add(identity)

    def settle(self, identity, *, duration=0, failed=False):
        with self.lock:
            self.completed_calls += 1
            self.failed_calls += int(failed)
            self.call_seconds += max(0, duration)
            self.active.discard(identity)
            self.abandoned.discard(identity)
            self.slots.release()

    def diagnostics(self):
        with self.lock:
            return dict(limit=self.limit, in_flight=len(self.active), outstanding_after_caller_exit=len(self.abandoned),
                        capacity_exhaustions=self.rejected, queued=0, accepting=not self.closed,
                        scope='process', remote_termination_supported=False,
                        settled_calls=self.completed_calls, failed_calls=self.failed_calls,
                        error_rate=self.failed_calls/self.completed_calls if self.completed_calls else 0,
                        total_call_seconds=self.call_seconds,
                        mean_call_seconds=self.call_seconds/self.completed_calls if self.completed_calls else 0)

    def close(self):
        with self.lock:self.closed = True


_capacity = None
_capacity_lock = Lock()


def invocation_capacity():
    global _capacity
    with _capacity_lock:
        if _capacity is None:
            _capacity = InvocationCapacity(int(os.getenv('BUILDER_INVOCATION_CONCURRENCY', '32')))
        return _capacity


def check_execution():
    check = _execution_check.get()
    if check is not None:
        check()


def guarded_call(check, invoke, *, timeout, timeout_code, cancel=None, capacity=None):
    check()
    if timeout <= 0:
        raise RuntimeFailure(timeout_code, 'The invocation deadline is exhausted.')
    from shared.operational_logging import log_event
    log = logging.getLogger(__name__)
    deadline=time.monotonic()+timeout
    enclosing=invocation_deadline.get()
    if enclosing is not None:deadline=min(deadline,enclosing)
    if deadline<=time.monotonic():raise RuntimeFailure(timeout_code, 'The invocation deadline is exhausted.')
    capacity = capacity or invocation_capacity()
    try:
        identity = capacity.acquire()
    except RuntimeFailure:
        log_event(log, 'execution.capacity.exhausted', level=logging.WARNING, status='deferred', error_code='PROVIDER_CAPACITY_EXHAUSTED')
        raise
    result = Queue(maxsize=1)
    token = _execution_check.set(check)
    deadline_token=invocation_deadline.set(deadline)
    context = copy_context()
    invocation_deadline.reset(deadline_token)
    _execution_check.reset(token)

    def execute():
        failed = False
        try:
            check_execution()
            if time.monotonic() >= deadline:
                raise RuntimeFailure(timeout_code, 'The invocation deadline is exhausted.')
            value = invoke()
            result.put((True, value))
        except BaseException as error:
            failed = True
            result.put((False, error))
        finally:
            capacity.settle(identity, duration=time.monotonic()-started, failed=failed)
            log_event(log, 'execution.provider.settled', status='settled', duration_ms=round((time.monotonic()-started)*1000,3))

    thread = Thread(target=lambda: context.run(execute), name='runtime-bounded-invocation', daemon=True)
    started = time.monotonic()
    try:
        thread.start()
    except BaseException:
        capacity.settle(identity)
        raise
    try:
        while True:
            check()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeFailure(timeout_code, 'The invocation deadline is exhausted.')
            try:
                success, value = result.get(timeout=min(.1, remaining))
            except Empty:
                continue
            check()
            if time.monotonic() >= deadline:
                raise RuntimeFailure(timeout_code, 'The invocation deadline is exhausted.')
            if success:
                return value
            raise value
    except BaseException as error:
        capacity.abandon(identity)
        log_event(log, 'execution.caller.stopped', status='stopped', error_code=getattr(error,'code','INVOCATION_FAILED'),
                  duration_ms=round((time.monotonic()-started)*1000,3))
        if cancel is not None:
            try:
                cancel()
            except Exception:
                pass  # A cancellation request never proves a provider rollback.
        raise

_provider_request = ContextVar('runtime_provider_request', default=None)


def controlled_response(client, **arguments):
    """Apply an enclosing operation's durable accounting at a provider boundary."""
    check_execution()
    hook = _provider_request.get()
    from shared.operational_logging import operation
    with operation(logging.getLogger(__name__),'model.request'):
        if hook is not None:
            return hook(lambda options: client.responses.create(**options), arguments)
        result = client.responses.create(**arguments)
        check_execution()
        return result

from shared.execution_context import policy_resolver


def resource_allowed(identifier, kind):
    resolve = policy_resolver.get()
    return resolve is None or identifier not in resolve().get('restricted_' + kind, [])


def check_source(identifier):
    if not resource_allowed(identifier, 'sources'):
        raise RuntimeFailure('SOURCE_RESTRICTED', 'This source is restricted by effective workspace policy.', 403)

request_method = ContextVar('runtime_request_method', default=None)

retry_reserver = ContextVar('runtime_retry_reserver', default=None)

def reserve_retry():
    reserve = retry_reserver.get()
    if reserve is not None:
        reserve()
