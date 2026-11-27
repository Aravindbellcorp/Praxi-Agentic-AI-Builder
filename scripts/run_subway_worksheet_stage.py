"""Explicit operator invocation of approved sequential static worksheet jobs.

No auto retry, ingestion, registration or customer activation. Run synthetic gates
before invoking main. All source-valued state remains in the existing scanner.
"""
import hashlib
import importlib.util
import json
import os
import sys
import time
import zipfile
from copy import deepcopy
from pathlib import Path


def main(*,diagnostic_only=False,final_two=False):
    from scripts import validate_subway_sales_observations as d
    spec=importlib.util.spec_from_file_location('worksheet_oracle',d.ROOT/'tests/test_sales_observation_projection.py')
    oracle=importlib.util.module_from_spec(spec);spec.loader.exec_module(oracle)
    out=d.ROOT/('.local/gap-evidence-20261124/subway-final-worksheets-v5' if final_two else '.local/gap-evidence-20261124/subway-worksheet-diagnosis-v4' if diagnostic_only else '.local/gap-evidence-20261124/subway-worksheet-continuation-v4')
    # An existing attempt directory is never resumed/retried by this command.
    out.mkdir(exist_ok=False)
    auth={'subject':{'workspace_id':'client-subway','subject_id':'subway-client'},'scopes':['workspace:read'],
          'roles':['viewer'],'permissions':['tools.read'],'decision':'allow'}
    def resolve(workspace,owner):
        if (workspace,owner)!=('client-subway','subway-client') or not d.STATIC_APPROVAL.is_file():return {'decision':'deny'}
        return deepcopy(auth)
    scope=d.static_scope(auth,resolve)
    prior=d.ROOT/('.local/gap-evidence-20261124/subway-worksheet-continuation-v4/CUMULATIVE-COVERAGE-MANIFEST.json' if final_two else '.local/gap-evidence-20261124/subway-all-worksheets-v3/CUMULATIVE-COVERAGE-MANIFEST.json')
    cumulative=json.loads(prior.read_text())
    for key in ('newly_verified','work_accounting','remaining','failed_stage'):
        if key in cumulative:cumulative[('prior_v4_' if final_two else 'prior_v3_')+key]=cumulative.pop(key)
    if final_two:
        d.need(cumulative['full_mapped_worksheets_accepted']==13,'FINAL_TWO_PRIOR_COVERAGE')
        cumulative['prior_v4_stages']=cumulative.pop('stages')
        cumulative['prior_v4_coverage']=cumulative.pop('current_increment_coverage',{})
    cumulative.pop('acceptance_claim',None)
    cumulative.update(version=d.PROFILE_VERSION,previous_manifest_sha256=hashlib.sha256(prior.read_bytes()).hexdigest(),
                      stages=[],full_static_ontology_acceptance=False,
                      distinction='Physical/consumed-field coverage, source-local semantic observations and independently checked calculation states are separate. No builder integration accepted.')
    cumulative['calculation_policy']='Version-pinned source arithmetic checks only; unapproved formula policy remains unapproved. No canonical KPI approval, sign normalization or cross-source equivalence.'
    cumulative['sales_actual_additional_29_columns']=[f for f in d.worksheet_source_profile(scope,5,'Actual')['fields'] if f['field'] not in d.WORKSHEET_FIELDS]
    current={'path':None,'members':[],'opened':[]};original_open=zipfile.ZipFile.open
    def bounded_member(self,name,*args,**kwargs):
        member=name.filename if hasattr(name,'filename') else str(name)
        if Path(self.filename).resolve()!=current['path'] or member not in current['members']:
            raise d.limits.Blocked('WORKSHEET_MEMBER_SCOPE_DENIED')
        current['opened'].append(member)
        return original_open(self,name,*args,**kwargs)
    zipfile.ZipFile.open=bounded_member
    def audit(event,args):
        if event in ('socket.connect','socket.connect_ex','subprocess.Popen','os.system','sqlite3.connect'):
            raise d.limits.Blocked('WORKSHEET_EXTERNAL_IO_DENIED')
        if event=='open' and isinstance(args[0],(str,bytes)):
            path=Path(os.fsdecode(args[0])).resolve()
            if path.suffix.lower() in ('.xlsx','.zip','.bson','.gz') and path!=current['path']:
                raise d.limits.Blocked('WORKSHEET_OTHER_ARTIFACT_DENIED')
    sys.addaudithook(audit)
    boundary=d.worksheet_job_boundary;last_update=time.monotonic()
    def progress(budget,name):
        nonlocal last_update
        result=boundary(budget,name)
        if time.monotonic()-last_update>=20:
            print(json.dumps({'event':'bounded_job_completed','next_phase':name,
                  'elapsed_seconds':result['elapsed_seconds'],
                  'accounted_peak_bytes':result['whole_run_accounted_peak_bytes']}),flush=True)
            last_update=time.monotonic()
        return result
    d.worksheet_job_boundary=progress
    def save(path,value):
        with path.open('x') as stream:stream.write(json.dumps(value,indent=2,sort_keys=True)+'\n')
    def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
    # Definition classification is metadata, never counted as population acceptance.
    save(out/'SALES-ACTUAL-ADDITIONAL-FIELD-CLASSIFICATION.json',{
        'snapshot_sha256':scope['artifacts'][5]['expected_sha256'],'scope_sha256':d.STATIC_SCOPE_SHA,
        'fields':cumulative['sales_actual_additional_29_columns'],'population_validation':'pending v3 attempt',
        'policy':'source-local declarations; private/unresolved fields retain dispositions, no canonical metric or crosswalk'})
    order=[(5,'Actual')]
    if final_two:order=[(4,'NPS'),(4,'igcc')]
    elif not diagnostic_only:
        order += [(5,'UEM'),(0,'Sheet1'),(1,'Sheet1'),(2,'Sheet1'),(3,'Sheet1')]
        order += [(4,x['worksheet']) for x in scope['artifacts'][4]['worksheets']]
    for number,(index,sheet) in enumerate(order,1):
        artifact=scope['artifacts'][index];current['path']=Path(artifact['path']).resolve();current['opened']=[]
        member_index=next(i+1 for i,s in enumerate(artifact['worksheets']) if s['worksheet']==sheet)
        current['members']=['xl/workbook.xml','xl/_rels/workbook.xml.rels','xl/sharedStrings.xml',f'xl/worksheets/sheet{member_index}.xml']
        stage=out/f'{number:02d}-{index}-{sheet}';stage.mkdir(exist_ok=False)
        print(json.dumps({'event':'attempt_started','stage':number,'artifact_index':index,'worksheet':sheet}),flush=True)
        report=d.mapped_worksheet_attempt(auth,resolve,index,sheet,oracle.independent_worksheet_stream,oracle.independent_profile_metrics,diagnostic_only=diagnostic_only)
        report.update(attempt_count=1,opened_zip_members=current['opened'],runner_sha256=digest(Path(__file__)),
                      execution_context='isolated operator-owned offline validation; no source registration or runtime grant')
        save(stage/'VALIDATION-REPORT.json',report)
        accepted=report['status']=='COMPLETE_MAPPED_WORKSHEET_INDEPENDENTLY_VERIFIED'
        summary={k:report[k] for k in ('status','artifact_index','worksheet','elapsed_seconds','cpu_seconds')}
        summary.update(report_path=str((stage/'VALIDATION-REPORT.json').relative_to(d.ROOT)),report_sha256=digest(stage/'VALIDATION-REPORT.json'))
        if accepted:
            coverage=report['coverage'];profile=report['profile']
            dispositions={key:sum(g['dispositions'][key] for g in coverage['groups'].values()) for key in ('represented','derived','unresolved','structural','error','withheld')}
            summary.update(physical_data_rows=coverage['physical_data_rows'],partitions=len(coverage['partitions']),
                           metric_comparisons=coverage['metric_comparisons'],dispositions=dispositions)
            summary['calculated_value_comparisons']=sum(c['state']=='calculated' for group in list(coverage['groups'].values())+coverage['partitions'] for c in group['calculations'])
            ledger=cumulative['cumulative_artifact_coverage'][index]
            entry=next(x for x in ledger['worksheets'] if x['worksheet']==sheet)
            if sheet=='Actual' and index==5:
                entry['prior_six_field_profile']={key:entry.pop(key) for key in ('validated_fields','observation_slots_independently_verified') if key in entry}
            entry.update(schema_acceptance='v3_full_mapped_profile_independently_verified',validated_data_rows=coverage['physical_data_rows'],
                         header_rows=1,physical_cells=coverage['physical_cells'],dispositions=dispositions,
                         numeric_observation_slots=coverage['numeric_observation_slots'],projected_numeric_observed_cells=coverage['projected_numeric_observed_cells'],
                         metric_comparisons=coverage['metric_comparisons'],fields=coverage['fields'],
                         unsupported_formulas=profile['unsupported_formulas'],stage_report_sha256=summary['report_sha256'])
            entry.pop('unprojected_other_header_columns',None)
            ledger['business_records_independently_verified']=sum(x.get('validated_data_rows',0) for x in ledger['worksheets'])
            ledger['population_acceptance']='see worksheet-specific coverage; no monolithic ontology acceptance'
        else:summary['code']=report.get('code');cumulative['failed_stage']=summary
        cumulative['stages'].append(summary)
        cumulative['status']='INCOMPLETE_STOPPED_AT_FIRST_FAILURE' if not accepted else 'WORKSHEET_STAGE_ACCEPTED_REMAINING_PENDING'
        cumulative['full_mapped_worksheets_accepted']=sum(x.get('schema_acceptance')=='v3_full_mapped_profile_independently_verified' for a in cumulative['cumulative_artifact_coverage'] for x in a.get('worksheets',[]))
        cumulative['remaining_worksheets']=15-cumulative['full_mapped_worksheets_accepted']
        cumulative['newly_verified']=[stage for stage in cumulative['stages'] if stage['status']=='COMPLETE_MAPPED_WORKSHEET_INDEPENDENTLY_VERIFIED']
        cumulative['remaining']={'v3_semantic_profiles_pending':cumulative['remaining_worksheets'],
                                 'business_decisions_unresolved':22,'builder_consumption':'pending','bson_population_jobs':0}
        cumulative['stop']={'automatic_retries':0,'published_or_deployed':False,'bson_population_jobs':0,'remaining_business_decisions':22}
        save(stage/'CUMULATIVE-COVERAGE-MANIFEST.json',cumulative)
        print(json.dumps({'event':'attempt_sealed',**summary}),flush=True)
        if not accepted:break
    else:cumulative['status']='ALL_15_MAPPED_WORKSHEET_POPULATIONS_VERIFIED_BUILDER_AND_BSON_PENDING'
    save(out/'CUMULATIVE-COVERAGE-MANIFEST.json',cumulative)
    return 0 if 'failed_stage' not in cumulative else 1


if __name__=='__main__':
    if sys.argv[1:] not in ([],['--diagnostic-only'],['--final-two']):raise SystemExit('Only --diagnostic-only or --final-two is supported')
    raise SystemExit(main(diagnostic_only=sys.argv[1:]==['--diagnostic-only'],final_two=sys.argv[1:]==['--final-two']))
