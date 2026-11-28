"""Runs-only projection regressions using isolated SQLite and offline fixtures."""
from copy import deepcopy
import json
import pytest
from tests.test_phase6_runtime import context, seed
from runtime.run_summaries import install
from runtime.service import RuntimeFailure


@pytest.fixture
def subway(context):
    ids = seed(context)
    old = context.auth['subject']['workspace_id']
    with context.store.transaction() as db:
        db.execute('UPDATE revisions SET workspace=? WHERE workspace=?', ('client-subway',old))
        db.execute("UPDATE runtime_runs SET workspace=?,document=json_set(document,'$.workspace_id',?) WHERE workspace=?", ('client-subway','client-subway',old))
        db.execute('UPDATE runtime_events SET workspace=? WHERE workspace=?', ('client-subway',old))
    context.auth['subject']['workspace_id']='client-subway'
    install(context.store,batch_size=2)
    context.ids=ids
    return context


def test_list_reads_only_small_projection_and_uses_chronological_index(subway,monkeypatch):
    f=subway
    monkeypatch.setattr('runtime.history.public_run',lambda *args:pytest.fail('Full execution document was loaded for the list'))
    result=f.runtime.list_runs(f.auth,limit=2)
    assert len(result['items'])==2 and result['total']==6 and result['has_more']
    assert 'safety' not in result['items'][0] and 'outputs' not in result['items'][0]
    assert len(json.dumps(result))<5000
    with f.store.transaction(write=False) as db:
        plan=db.execute('EXPLAIN QUERY PLAN SELECT position,document FROM runtime_run_summaries WHERE workspace=? ORDER BY created_at DESC,position DESC LIMIT 21',('client-subway',)).fetchall()
    assert any('run_summaries_chronological' in row[-1] for row in plan)
    assert not any('TEMP B-TREE' in row[-1] for row in plan)


def test_pagination_full_history_search_status_dates_and_sort(subway):
    f=subway
    first=f.runtime.list_runs(f.auth,limit=2,sort='oldest')
    assert [r['run_id'] for r in first['items']]==f.ids[:2]
    second=f.runtime.list_runs(f.auth,limit=2,sort='oldest',cursor=first['next_cursor'])
    assert [r['run_id'] for r in second['items']]==f.ids[2:4]
    assert f.runtime.list_runs(f.auth,limit=1,search=first['items'][0]['workflow_name'])['total']==6
    assert f.runtime.list_runs(f.auth,status='failed')['total']==3
    assert f.runtime.list_runs(f.auth,status='active')['total']==3
    assert f.runtime.list_runs(f.auth,workflow_id='absent')['total']==0
    assert f.runtime.list_runs(f.auth,search="%' OR 1=1 --")['total']==0
    page=f.runtime.list_runs(f.auth,from_date='2023-11-14T22:13:23Z',to_date='2023-11-14T22:13:24Z')
    assert {r['run_id'] for r in page['items']}=={f.ids[3],f.ids[4]}
    assert f.runtime.list_runs(f.auth,cursor='0')['items']==[]


@pytest.mark.parametrize('status',['completed','failed','cancelled','rejected','paused_for_approval'])
def test_existing_save_transaction_updates_summary_and_preserves_qualification(subway,status):
    f=subway;rid=f.ids[-1]
    with f.store.transaction() as db:
        run=f.runtime.load(db,rid,f.auth)
        run.update(status=status,finished_at=run['created_at']+3)
        run['outcome_evaluation']=dict(achieved_outcome='partial' if status=='completed' else status,evidence_validity=True,business_outcome='qualified',business_rule_validity='evaluated_with_gaps',execution_status=status)
        run['outputs']={'large_result':'x'*1_000_000}
        f.runtime.save(db,run)
    row=f.runtime.list_runs(f.auth,limit=1)['items'][0]
    assert row['run_id']==rid and row['status']==status and row['duration_seconds']==3
    assert row['result_summary']==('partial' if status=='completed' else status)
    assert row['outcome_evaluation']['business_outcome']=='qualified'
    assert row['outcome_evaluation']['evidence_validity'] is True
    assert 'outputs' not in row and len(json.dumps(row))<2000
    # Existing full-detail endpoint retains its exact payload/policy interface.
    detail=f.runtime.get_run(rid,f.auth)
    assert 'safety' in detail and detail['run_id']==rid


def test_updates_rollback_with_original_transaction_and_new_runs_are_indexed(subway):
    f=subway;rid=f.ids[-1]
    try:
        with f.store.transaction() as db:
            run=f.runtime.load(db,rid,f.auth);run['status']='cancelled';f.runtime.save(db,run)
            raise ValueError('rollback')
    except ValueError:pass
    assert f.runtime.list_runs(f.auth,limit=1)['items'][0]['status']=='failed'
    with f.store.transaction() as db:
        raw=db.execute('SELECT document FROM runtime_runs WHERE run_id=?',(rid,)).fetchone()[0]
        run=json.loads(raw);run['run_id']='new_projection_run';run['created_at']+=50
        db.execute('INSERT INTO runtime_runs VALUES (?,?,?,?,?,?,?,?)',('client-subway',run['run_id'],run['workflow_id'],run['workflow_version'],run['subject_id'],'new_projection_retry','fingerprint',json.dumps(run)))
    assert f.runtime.list_runs(f.auth,limit=1)['items'][0]['run_id']=='new_projection_run'


def test_unauthorized_access_and_other_workspaces_remain_unchanged(subway):
    f=subway;a=deepcopy(f.auth);a['permissions']=[]
    with pytest.raises(RuntimeFailure):f.runtime.list_runs(a)
    a=deepcopy(f.auth);a['subject']['workspace_id']='client-simpsons'
    assert f.runtime.list_runs(a)['items']==[]
    with pytest.raises(RuntimeFailure):f.runtime.get_run(f.ids[0],a)


def test_backfill_is_idempotent_and_preserves_historical_documents(subway):
    f=subway
    with f.store.transaction(write=False) as db:before=db.execute('SELECT document FROM runtime_runs ORDER BY run_id').fetchall()
    install(f.store,batch_size=1)
    with f.store.transaction(write=False) as db:
        assert db.execute('SELECT document FROM runtime_runs ORDER BY run_id').fetchall()==before
        assert db.execute('SELECT count(*) FROM runtime_run_summaries').fetchone()[0]==6


def test_workflow_rename_is_visible_without_rebuilding_runs(subway):
    f=subway
    with f.store.transaction() as db:db.execute("UPDATE revisions SET document=json_set(document,'$.name','Renamed purchasing review') WHERE workspace='client-subway'")
    result=f.runtime.list_runs(f.auth,search='Renamed purchasing review',limit=1)
    assert result['total']==6 and result['items'][0]['workflow_name']=='Renamed purchasing review'


def test_global_counts_share_first_page_and_remain_global_under_filters(subway):
    f=subway
    first=f.runtime.list_runs(f.auth,limit=1)
    counts=first['status_breakdown']
    assert counts['queued']==3 and counts['failed']==3 and sum(counts.values())==6
    filtered=f.runtime.list_runs(f.auth,status='failed',limit=1)
    assert filtered['total']==3 and filtered['status_breakdown']==counts
    assert f.runtime.list_runs(f.auth,cursor='0')['status_breakdown']==counts
    with f.store.transaction() as db:
        run=f.runtime.load(db,f.ids[0],f.auth);run['status']='completed';f.runtime.save(db,run)
    updated=f.runtime.list_runs(f.auth,limit=1)['status_breakdown']
    assert updated['queued']==2 and updated['completed']==1 and sum(updated.values())==6
