"""Subway-only SQLite read projection. Never supplies execution or approval authority."""
import json
from .service import TRANSITIONS

WORKSPACE = 'client-subway'
OUTCOME_FIELDS = ('execution_status', 'achieved_outcome', 'evidence_validity', 'business_rule_validity', 'business_outcome')


def _document(prefix):
    value = prefix + '.document'
    extract = lambda field: f"json_extract({value}, '$.{field}')"
    fields = {
        'run_id': prefix + '.run_id', 'workflow_id': prefix + '.workflow_id',
        'workflow_version': prefix + '.version', 'status': extract('status'),
        'created_at': extract('created_at'), 'finished_at': extract('finished_at'),
        'correlation_id': extract('correlation_id'), 'trace_reference': extract('trace_reference'),
        'error_code': extract('error_code'),
        'outcome_evaluation': "json(COALESCE(" + extract('outcome_evaluation') + ", '{}'))",
    }
    return 'json_object(' + ','.join("'" + key + "'," + expression for key, expression in fields.items()) + ')'


def install(store, batch_size=5):
    """Explicit bounded migration; normal execution code is unchanged."""
    if getattr(store, 'database', None) is not None:
        raise ValueError('Subway run summaries require the existing SQLite store.')
    batch_size = max(1, min(int(batch_size), 20))
    with store.transaction() as db:
        db.execute('CREATE TABLE IF NOT EXISTS runtime_run_summaries (workspace TEXT NOT NULL, run_id TEXT PRIMARY KEY, position INTEGER NOT NULL, workflow_id TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL, document TEXT NOT NULL)')
        db.execute('CREATE INDEX IF NOT EXISTS run_summaries_chronological ON runtime_run_summaries(workspace, created_at, position)')
        db.execute('CREATE INDEX IF NOT EXISTS run_summaries_workflow ON runtime_run_summaries(workspace, workflow_id, created_at, position)')
        db.execute('CREATE INDEX IF NOT EXISTS run_summaries_status ON runtime_run_summaries(workspace, status, created_at, position)')
        db.execute('CREATE TABLE IF NOT EXISTS runtime_run_summary_metadata (workspace TEXT PRIMARY KEY, ready INTEGER NOT NULL)')
        db.execute('INSERT OR IGNORE INTO runtime_run_summary_metadata VALUES (?,0)', (WORKSPACE,))
        # Triggers update only display metadata in the same existing transaction.
        # They neither change the run document nor introduce a second writer.
        insert = "INSERT OR REPLACE INTO runtime_run_summaries VALUES (NEW.workspace,NEW.run_id,NEW.rowid,NEW.workflow_id,NEW.version,json_extract(NEW.document,'$.status'),COALESCE(json_extract(NEW.document,'$.created_at'),0)," + _document('NEW') + ');'
        for operation in ('INSERT', 'UPDATE'):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS subway_run_summary_{operation.lower()} AFTER {operation} ON runtime_runs WHEN NEW.workspace='{WORKSPACE}' BEGIN {insert} END")
        db.execute(f"CREATE TRIGGER IF NOT EXISTS subway_run_summary_delete AFTER DELETE ON runtime_runs WHEN OLD.workspace='{WORKSPACE}' BEGIN DELETE FROM runtime_run_summaries WHERE workspace=OLD.workspace AND run_id=OLD.run_id; END")
    position = 0
    count = 0
    from .recovery import evaluate_run
    while True:
        with store.transaction(write=False) as db:
            rows = db.execute('SELECT rowid,document FROM runtime_runs WHERE workspace=? AND rowid>? ORDER BY rowid LIMIT ?', (WORKSPACE, position, batch_size)).fetchall()
            prepared = []
            for offset, encoded in rows:
                run = json.loads(encoded)
                workflow = store.get(db, WORKSPACE, run['workflow_id'], run['workflow_version'])
                evaluation = run.get('outcome_evaluation') or {}
                if run['status'] in {'completed','failed','blocked','cancelled','rejected'} and workflow and run.get('task_checkpoints'):
                    # Freshly decoded read copy: preserve the original historical
                    # document, while retaining the existing evaluator's notes.
                    evaluation = evaluate_run(run, workflow, run.get('finished_at') or run['created_at'] + evaluation.get('duration_seconds', 0))
                summary = {k: run.get(k) for k in ('run_id','workflow_id','workflow_version','status','created_at','finished_at','correlation_id','trace_reference','error_code')}
                summary['outcome_evaluation'] = evaluation
                prepared.append((WORKSPACE,run['run_id'],offset,run['workflow_id'],run['workflow_version'],run['status'],run.get('created_at',0),json.dumps(summary)))
        if not rows: break
        with store.transaction() as db:
            for record in prepared:
                # A concurrent real update wins through its trigger. Backfill
                # never overwrites that newer authoritative state.
                db.execute('INSERT OR IGNORE INTO runtime_run_summaries VALUES (?,?,?,?,?,?,?,?)', record)
        count += len(rows)
        position = rows[-1][0]
    with store.transaction() as db:
        missing = db.execute('SELECT 1 FROM runtime_runs r LEFT JOIN runtime_run_summaries s ON s.workspace=r.workspace AND s.run_id=r.run_id WHERE r.workspace=? AND s.run_id IS NULL LIMIT 1', (WORKSPACE,)).fetchone()
        if missing: raise ValueError('Run summary backfill is incomplete.')
        db.execute('UPDATE runtime_run_summary_metadata SET ready=1 WHERE workspace=?', (WORKSPACE,))
    return count


def page(runtime, auth, limit, status=None, cursor=None, workflow_id=None, from_date=None, to_date=None, pending_only=False, search=None, sort='newest'):
    from .history import date_value, integer
    with runtime.store.transaction(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='runtime_run_summary_metadata'").fetchone(): return None
        if not db.execute('SELECT 1 FROM runtime_run_summary_metadata WHERE workspace=? AND ready=1', (WORKSPACE,)).fetchone(): return None
        # Global cards share this read snapshot, regardless of page or filters.
        counts = dict.fromkeys(TRANSITIONS, 0)
        counts.update(db.execute('SELECT status,COUNT(*) FROM runtime_run_summaries WHERE workspace=? GROUP BY status', (auth['subject']['workspace_id'],)).fetchall())
        clauses, values = ['s.workspace=?'], [auth['subject']['workspace_id']]
        if status:
            statuses = {'active':['queued','running','paused_for_approval'], 'needs_attention':['failed','blocked','rejected']}.get(status,[status])
            clauses.append('s.status IN (' + ','.join('?' for _ in statuses) + ')'); values.extend(statuses)
        if workflow_id: clauses.append('s.workflow_id=?'); values.append(workflow_id)
        for value, operator in ((from_date,'>='),(to_date,'<=')):
            if value: clauses.append('s.created_at' + operator + '?'); values.append(date_value(value))
        if pending_only: clauses.append("s.status='paused_for_approval'")
        join = ' LEFT JOIN revisions v ON v.workspace=s.workspace AND v.workflow_id=s.workflow_id AND v.version=s.version'
        if search:
            clauses.append("(instr(lower(s.workflow_id),lower(?))>0 OR instr(lower(json_extract(v.document,'$.name')),lower(?))>0)"); values.extend([search,search])
        total = db.execute('SELECT COUNT(*) FROM runtime_run_summaries s' + (join if search else '') + ' WHERE ' + ' AND '.join(clauses), values).fetchone()[0]
        if cursor is not None:
            boundary = db.execute('SELECT created_at FROM runtime_run_summaries WHERE workspace=? AND position=?', (auth['subject']['workspace_id'],integer(cursor))).fetchone()
            if boundary is None: return dict(items=[],total=total,has_more=False,next_cursor=None,status_breakdown=counts)
            operator = '<' if sort == 'newest' else '>'
            clauses.append(f'(s.created_at,s.position){operator}(?,?)'); values.extend([boundary[0],integer(cursor)])
        order = 'DESC' if sort == 'newest' else 'ASC'
        rows = db.execute('SELECT s.position,s.document,json_extract(v.document,\'$.name\') FROM runtime_run_summaries s' + join + ' WHERE ' + ' AND '.join(clauses) + f' ORDER BY s.created_at {order},s.position {order} LIMIT ?', (*values,limit+1)).fetchall()
    items = []
    for position, encoded, name in rows[:limit]:
        item = json.loads(encoded)
        outcome = item.pop('outcome_evaluation', None) or {}
        item['workflow_name'] = name or item['workflow_id']
        item['composition_id'] = 'composition_' + item['workflow_id'][3:] if item['workflow_id'].startswith('cw_') else None
        item['result_summary'] = outcome.get('achieved_outcome') or item.pop('error_code', None) or ('Awaiting approval' if item['status']=='paused_for_approval' else None)
        item['outcome_evaluation'] = {k:outcome[k] for k in OUTCOME_FIELDS if k in outcome}
        item['approvals'] = []  # Exact approval payloads stay on the detail endpoint.
        if isinstance(item.get('finished_at'),(int,float)) and isinstance(item.get('created_at'),(int,float)):
            item['duration_seconds'] = max(0,item['finished_at']-item['created_at'])
        else: item.pop('finished_at',None)
        items.append(item)
    more = len(rows)>limit
    return dict(items=items,total=total,has_more=more,next_cursor=str(rows[limit-1][0]) if more else None,status_breakdown=counts)
