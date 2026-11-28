"""Read-only local operator diagnostics; never executes or reconciles actions."""
import argparse
import json
from pathlib import Path
import sqlite3
import time

ROOT=Path(__file__).resolve().parents[1]


def inspect(database):
    database=Path(database).resolve()
    with sqlite3.connect(database.as_uri()+'?mode=ro',uri=True) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        counts={t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in
                ('revisions','runtime_runs','business_investigation_jobs','lifecycle_jobs','runtime_action_effects') if t in tables}
        workers=db.execute('SELECT worker_id,role,state,heartbeat FROM builder_worker_health ORDER BY heartbeat DESC LIMIT 5').fetchall() if 'builder_worker_health' in tables else []
        components=[dict(worker_id=w,name=n,health=json.loads(raw)) for w,n,raw in db.execute('SELECT worker_id,name,document FROM builder_worker_component_health') if json.loads(raw).get('heartbeat',0)>time.time()-60] if 'builder_worker_component_health' in tables else []
        effects=[]
        if 'runtime_action_effects' in tables:
            for w,r,a,state,ref,raw in db.execute("SELECT * FROM runtime_action_effects WHERE state!='completed'"):
                doc=json.loads(raw)
                effects.append(dict(workspace_id=w,run_id=r,operation_id=a,state=state,reference=ref,
                                    payload_digest=doc.get('payload_digest'),provider_receipt_present=bool(doc.get('output')),
                                    action='Inspect original run and authoritative provider evidence; do not replay.'))
        schedules=db.execute('SELECT kind,state,count(*) FROM automation_records GROUP BY kind,state').fetchall() if 'automation_records' in tables else []
        return dict(database=str(database),journal_mode=db.execute('PRAGMA journal_mode').fetchone()[0],counts=counts,
                    workers=workers,components=components,unresolved_effects=effects,automation_counts=schedules)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(inspect(args.database),indent=2))


if __name__=='__main__':main()
