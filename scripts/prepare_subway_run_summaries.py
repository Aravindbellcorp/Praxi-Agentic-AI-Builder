"""Bounded, explicit Subway-only Runs read-projection migration."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from runtime.run_summaries import install
from workflow_api.storage import WorkflowStore

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True)
    args=parser.parse_args();path=args.database.resolve(strict=True)
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        assert db.execute("SELECT 1 FROM client_isolation WHERE client_id='subway' AND workspace='client-subway'").fetchone(), 'Use only the existing Subway store.'
    store=WorkflowStore(str(path),require_existing=True,expected_path=str(path))
    print(json.dumps(dict(backfilled=install(store),database=str(path),workspace='client-subway')))
