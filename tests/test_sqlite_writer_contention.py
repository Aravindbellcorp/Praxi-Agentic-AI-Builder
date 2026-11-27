"""Real isolated SQLite locks; no workflow execution or external providers."""
from contextlib import contextmanager
from threading import Event, Thread
import sqlite3
import time

import pytest
from workflow_api.storage import WorkflowStore, _writer_gate, sqlite_category
from tests.test_execution_controls import context


def test_local_writers_share_fifo_admission_across_store_instances(tmp_path):
    path=tmp_path/'state.sqlite3'
    stores=[WorkflowStore(path,busy_timeout_ms=2000) for _ in range(3)]
    order=[];errors=[];gate=_writer_gate(path)
    def write(index):
        try:
            with stores[index].transaction() as db:
                db.execute('INSERT INTO workspace_settings VALUES (?,?,?,?)',('workspace',str(index),'{}','now'))
                order.append(index)
        except Exception as error:errors.append(error)
    with stores[0].transaction():
        threads=[]
        for index in (1,2):
            thread=Thread(target=write,args=(index,));thread.start();threads.append(thread)
            deadline=time.monotonic()+1
            while True:
                with gate.condition:
                    if len(gate.waiters)==index:break
                assert time.monotonic()<deadline
                Event().wait(.001)
        # WAL readers are never queued behind the local writer gate.
        with stores[1].transaction(write=False) as db:
            assert db.execute('SELECT COUNT(*) FROM workspace_settings').fetchone()[0]==0
    for thread in threads:thread.join(3);assert not thread.is_alive()
    assert not errors and order==[1,2]


def test_lock_timeout_never_enters_or_replays_transaction_body(tmp_path):
    path=tmp_path/'state.sqlite3';store=WorkflowStore(path,busy_timeout_ms=30)
    with sqlite3.connect(path) as external:
        external.execute('BEGIN IMMEDIATE')
        entered=[]
        with pytest.raises(sqlite3.OperationalError) as failure:
            with store.transaction():entered.append(True)
        assert sqlite_category(failure.value)=='contention'
        assert failure.value.code=='DATABASE_BUSY'
        assert entered==[]
    with store.transaction() as db:assert db.execute('SELECT 1').fetchone()[0]==1


def test_gate_wait_timeout_does_not_poison_subsequent_writers(tmp_path):
    path=tmp_path/'state.sqlite3';store=WorkflowStore(path,busy_timeout_ms=30);errors=[]
    def write():
        try:
            with store.transaction():pytest.fail('A waiting writer must not enter before admission')
        except sqlite3.OperationalError as error:errors.append(error)
    with store.transaction():
        thread=Thread(target=write);thread.start();thread.join(1)
        assert not thread.is_alive()
    assert len(errors)==1 and sqlite_category(errors[0])=='contention'
    with store.transaction() as db:assert db.execute('SELECT 1').fetchone()[0]==1


def test_idle_expiry_poll_never_acquires_a_writer(context):
    c=context;c.runtime.create_run(c.request(),c.auth)
    original=c.store.transaction;writes=[]
    @contextmanager
    def transaction(*,write=True):
        if write:writes.append(True)
        with original(write=write) as db:yield db
    c.store.transaction=transaction
    c.runtime.expire_runs()
    assert writes==[]


def test_expiry_rechecks_cancellation_before_committing(context):
    c=context;rid=c.runtime.create_run(c.request(),c.auth)['run_id']
    with c.store.transaction() as db:
        run=c.runtime.load(db,rid,c.auth)
        run['created_at']-=c.workflow['execution_policy']['limits']['timeout_seconds']+1
        c.runtime.save(db,run)
    original=c.store.transaction;cancelled=[]
    @contextmanager
    def transaction(*,write=True):
        if write and not cancelled:
            cancelled.append(True)
            c.store.transaction=original
            try:c.runtime.cancel_run(rid,c.auth)
            finally:c.store.transaction=transaction
        with original(write=write) as db:yield db
    c.store.transaction=transaction
    c.runtime.expire_runs()
    assert c.runtime.get_run(rid,c.auth)['status']=='cancelled'
