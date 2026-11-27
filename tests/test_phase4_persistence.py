"""Cross-process contention and restored backups on disposable SQLite databases."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from workflow_api.storage import WorkflowStore


def test_separate_process_writer_wait_is_bounded_and_never_replayed(tmp_path):
    path = tmp_path / 'state.sqlite3'; WorkflowStore(path)
    program = '''
import json,sys,time
from workflow_api.storage import WorkflowStore,sqlite_category
s=WorkflowStore(sys.argv[1],busy_timeout_ms=40)
print('ready',flush=True)
sys.stdin.readline()
started=time.monotonic();entered=[]
try:
 with s.transaction():entered.append(True)
except Exception as e:
 print(json.dumps(dict(category=sqlite_category(e),entered=entered,seconds=time.monotonic()-started)),flush=True)
'''
    child = subprocess.Popen([sys.executable, '-u', '-c', program, str(path)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == 'ready'
        with sqlite3.connect(path) as db:
            db.execute('BEGIN IMMEDIATE')
            child.stdin.write('go\n'); child.stdin.flush()
            result = json.loads(child.stdout.readline())
        child.wait(timeout=5)
        assert child.returncode == 0
        assert result['category'] == 'contention' and result['entered'] == []
        assert .02 <= result['seconds'] < 2
    finally:
        if child.poll() is None:
            child.kill(); child.wait()


def test_consistent_backup_restores_state_and_events_atomically(tmp_path):
    source = tmp_path/'source.sqlite3'; backup = tmp_path/'backup.sqlite3'; restored=tmp_path/'restored.sqlite3'
    with sqlite3.connect(source) as db:
        db.execute('CREATE TABLE state (id TEXT PRIMARY KEY, version INTEGER)')
        db.execute('CREATE TABLE events (id TEXT, version INTEGER)')
        db.execute("INSERT INTO state VALUES ('run',2)")
        db.execute("INSERT INTO events VALUES ('run',2)")
        db.commit()
        with sqlite3.connect(backup) as target: db.backup(target)
    with sqlite3.connect(backup) as db, sqlite3.connect(restored) as target:
        db.backup(target)
    with sqlite3.connect(restored) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('SELECT * FROM state').fetchall()==[('run',2)]
        assert db.execute('SELECT * FROM events').fetchall()==[('run',2)]
