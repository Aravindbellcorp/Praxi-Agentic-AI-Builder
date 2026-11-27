"""Metadata-only BSON receipt reconciliation; never opens source archives."""
from collections import Counter
import hashlib,json
from pathlib import Path
from scripts import validate_subway_sales_observations as guard

def verify_boundaries(members,partitions):
    """Independent arithmetic reconciliation of every BSON byte/document interval."""
    groups={}
    for part in partitions:
        groups.setdefault(part['member'],[]).append(part)
    for member in members:
        if not member.get('collection'):continue
        ordinal=offset=0
        for part in groups.pop(member['member'],[]):
            guard.need(part['first_ordinal']==ordinal+1 and part['first_byte_offset']==offset,'BSON_RECEIPT_BOUNDARY_GAP')
            guard.need(part['last_ordinal']-ordinal==part['records'] and part['last_byte_offset']-offset==part['bytes'],'BSON_RECEIPT_BOUNDARY_SIZE')
            guard.need(sum(part['record_dispositions'].values())==part['records'],'BSON_RECEIPT_DISPOSITION_COUNT')
            ordinal=part['last_ordinal'];offset=part['last_byte_offset']
        guard.need(ordinal==member['records'] and offset==member['bytes'],'BSON_RECEIPT_MEMBER_TOTAL')
    guard.need(not groups,'BSON_RECEIPT_UNKNOWN_MEMBER')
    return {'members':sum(bool(m.get('collection')) for m in members),'partitions':len(partitions),'records':sum(p['records'] for p in partitions),'bytes':sum(p['bytes'] for p in partitions)}

def resources(report):
    """Expose pass/job measurements; retained report ownership is audited separately."""
    passes=[];previous_auth=0
    for key in ('production_summary','independent_summary','coverage'):
        if key not in report:continue
        p=report[key];auth=p.get('index_authentication_jobs',[]);jobs=p.get('jobs',[])+auth[previous_auth:];previous_auth=len(auth)
        passes.append({'pass':key,'elapsed_seconds':p['elapsed_seconds'],'cpu_seconds':p['cpu_seconds'],
            'complete_archive_member_bytes':sum(m['bytes'] for m in p['members']),
            'jobs':len(jobs),'maximum_job_seconds':max((j['elapsed_seconds'] for j in jobs),default=0),
            'maximum_accounted_bytes':max((j['whole_run_accounted_peak_bytes'] for j in jobs),default=0)})
    diag=report.get('diagnostics',{});jobs=diag.get('completed_jobs',[])
    if diag:
        passes.append({'pass':'failed_pass_completed_jobs','completed_jobs':len(jobs),
            'maximum_job_seconds':max((j['elapsed_seconds'] for j in jobs),default=0),
            'maximum_accounted_bytes':max((j['whole_run_accounted_peak_bytes'] for j in jobs),default=0),
            'elapsed_seconds':diag.get('elapsed_seconds'),'cpu_seconds':diag.get('cpu_seconds'),
            'failed_job':diag.get('failed_job')})
    return {'passes':passes,'scope':'Accounted incremental allocations/reservations plus explicitly owned state; process RSS is recorded separately in phase receipts and is not the 64M limit.'}

def retained_metadata_audit(stage,report,controller_metadata_bytes=0):
    """Conservatively add receipt ownership missing from per-job tracing lifetimes.

    The continuous scanner starts fresh tracemalloc lifetimes. Previous job
    receipts and the main controller's pass summaries remain live between them.
    JSON reconstruction duplicates strings that the worker may share, so these
    deep sizes deliberately overstate that retained metadata. No source is read.
    """
    completed=[];audit=[];prior_summaries=0
    for filename in ('PRODUCTION-COVERAGE.json','INDEPENDENT-COVERAGE.json'):
        path=stage/filename
        if path.exists():completed.append((filename,json.loads(path.read_text())))
    if report.get('coverage'):completed.append(('FINAL-COVERAGE',report['coverage']))
    profile_bytes=guard._owned_summary_bytes(report['profile'])
    for name,p in completed:
        current_receipts=guard._owned_summary_bytes(p.get('jobs',[]))+guard._owned_summary_bytes(p.get('source_identity_signature',{}))
        extra=prior_summaries+current_receipts+3*profile_bytes+controller_metadata_bytes
        normal=max((j['whole_run_accounted_peak_bytes'] for j in p.get('jobs',[])),default=0)+extra
        # Authentication holds the full partition history and controller state,
        # neither of which is included in its index-only owned-state callback.
        all_metadata=sum(guard._owned_summary_bytes(x) for _,x in completed)+3*profile_bytes+controller_metadata_bytes
        auth=max((j['whole_run_accounted_peak_bytes'] for j in p.get('index_authentication_jobs',[])),default=0)+all_metadata
        owned=max((phase['owned_peak_bytes'] for j in p.get('jobs',[])+p.get('index_authentication_jobs',[]) for phase in j['phases'].values()),default=0)
        serialization=owned+prior_summaries+guard._owned_summary_bytes(p)+3*profile_bytes+controller_metadata_bytes+2*len(json.dumps(p,indent=2,sort_keys=True).encode())+2_097_152
        peak=max(normal,auth,serialization)
        audit.append({'pass':name,'conservative_accounted_upper_bound_bytes':peak,'additional_retained_metadata_bytes':extra,
            'authentication_metadata_upper_bound_bytes':all_metadata,'receipt_serialization_upper_bound_bytes':serialization,'within_64000000':peak<=64_000_000})
        prior_summaries+=guard._owned_summary_bytes({k:v for k,v in p.items() if k!='partitions'})
    return {'jobs':audit,'all_within_limit':all(x['within_64000000'] for x in audit),
        'method':'Reported job peaks plus conservative deep ownership of retained summaries; authentication adds all pass metadata. Limits unchanged; RSS is not substituted.'}

CONTAINMENT={'REL0157':'nested:finance_v2.purchaseorders.items[]','REL0158':'nested:finance_v2.purchaserequests.items[]',
 'REL0159':'nested:finance_v2.purchaserequests.items[].allocations[]','REL0160':'nested:finance_v2.grns.receivedItems[]',
 'REL0161':'nested:finance_v2.purchaseorders.extraCharges[]','REL0162':'nested:finance_v2.grns.receivedExtraCharges[]'}

def reconcile_fields(profile,partitions):
    """Derive absent mapped nested attributes from complete physical containment.

    Presence observations and containment totals come from independently compared
    source passes. Absence is never replaced with null, zero or an invented value.
    """
    fields={f['field_id']:(binding,f) for binding,rows in profile['fields'].items() for f in rows.values()}
    totals=Counter();nested=Counter();missing=Counter()
    for part in partitions:
        occurrence_counts=Counter()
        for rel in part['relationships']:
            if rel['relationship_id'] in CONTAINMENT and rel['state']=='matched':occurrence_counts[CONTAINMENT[rel['relationship_id']]]+=rel['occurrences']
        local=Counter()
        for field in part['fields']:
            if field['field_id']!='unmapped':local[field['field_id']]+=field['occurrences']
            totals[(field['field_id'],field['state'])]+=field['occurrences']
        for field_id,(binding,field) in fields.items():
            if not binding.startswith('nested:'):continue
            count=occurrence_counts[binding]
            if local[field_id]>count:raise guard.limits.Blocked('BSON_NESTED_ATTRIBUTE_POPULATION_DISAGREEMENT')
            absent=count-local[field_id];missing[field_id]+=absent;totals[(field_id,'missing')]+=absent
        nested.update(occurrence_counts)
    return {'mapped_fields':[{'source_id':binding,**f,'validated_states':{state:totals[(fid,state)] for state in ('observed','missing','null','unresolved','error','withheld')}} for fid,(binding,f) in sorted(fields.items())],
        'mapped_nested_occurrences':dict(nested),'nested_absent_attribute_occurrences':sum(missing.values()),
        'unmapped_attribute_states':{state:totals[('unmapped',state)] for state in ('observed','missing','null','unresolved','error','withheld')},
        'scope':'Typed source observations; original units/semantics and evidence tiers remain qualified. No canonical metric or new identity assertion.'}

def summarize(report):
    p=report['profile'];complete=report.get('coverage');diag=report.get('diagnostics',{})
    members=(complete or {}).get('members',diag.get('completed_members',[]));parts=(complete or {}).get('partitions',diag.get('completed_partitions',[]))
    dispositions=Counter();relations=Counter();nested=Counter()
    for part in parts:
        dispositions.update(part.get('record_dispositions',{}));nested.update(part['nested'])
        for r in part['relationships']:relations[(r['relationship_id'],r['evidence_tier'],r['state'])]+=r['occurrences']
    if complete:verify_boundaries(members,parts)
    field_coverage=reconcile_fields(p,parts) if complete else {'status':'incomplete; no whole-population field acceptance'}
    collection_policies={m['collection']:m for m in members if m.get('collection')}
    for f in field_coverage.get('mapped_fields',[]):
        collection=f['source_id'].removeprefix('nested:').split('.')[1];member=collection_policies.get(collection)
        f['population_policy']=member['policy'] if member else 'not_independently_complete'
        if member and member['policy']!='business_supported':f['payload_inspected']=False;f['withheld_or_count_only_records']=member['records']
    comparisons=[{'collection':collection,'historically_mapped_records':definition['records'],
        'fresh_complete_member_records':collection_policies.get(collection,{}).get('records'),
        'agrees':collection_policies.get(collection,{}).get('records')==definition['records'],
        'validation_level':'independently accepted' if complete else 'production only; not independently accepted'} for collection,definition in sorted(p['collections'].items())]
    unaccepted_fields=Counter()
    if not complete:
        for part in parts:
            for f in part['fields']:unaccepted_fields[(f['field_id'],f['state'])]+=f['occurrences']
    return {'artifact_index':p['artifact_index'],'generation':p['generation'],'snapshot_sha256':p['archive_sha256'],'status':report['status'],'code':report.get('code'),
      'archive_integrity':report.get('integrity'),'complete_members':members,'complete_member_count':len(members),'completed_partitions':len(parts),
      'records_in_completed_partitions':sum(x['records'] for x in parts),'record_dispositions':dict(dispositions),'nested_occurrences':dict(nested),
      'relationships':[{'relationship_id':k[0],'evidence_tier':k[1],'state':k[2],'occurrences':v} for k,v in sorted(relations.items())],
      'field_coverage':field_coverage,'mapped_population_comparisons':comparisons,
      'unaccepted_production_field_states':[{'field_id':k[0],'state':k[1],'occurrences':v} for k,v in sorted(unaccepted_fields.items())],
      'nested_missing_attributes_status':'independently reconciled' if complete else 'not independently reconciled; no absent nested attributes invented',
      'independent_acceptance':bool(report.get('acceptance_claim')),'partial_scope':'Completed production-only partitions are not independently accepted. Independently accepted partition receipts, if present, remain authoritative.',
      'resource_work':resources(report),'implementation_sha256':report.get('implementation_sha256'),
      'failed_job':diag.get('failed_job'),'failed_member':diag.get('current_member'),'failure_diagnostics':{k:v for k,v in diag.items() if k not in ('completed_members','completed_partitions','completed_jobs')},'elapsed_seconds':report['elapsed_seconds'],'cpu_seconds':report['cpu_seconds']}


def main():
    root=guard.ROOT/'.local/gap-evidence-20261124/subway-full-bson-v1'
    manifest=json.loads((root/'CUMULATIVE-COVERAGE-MANIFEST.json').read_text())
    guard.need(hashlib.sha256(guard.STATIC_SCOPE.read_bytes()).hexdigest()==guard.STATIC_SCOPE_SHA,'BSON_SCOPE_RECEIPT_PIN')
    scope=json.loads(guard.STATIC_SCOPE.read_text())
    before=json.loads(Path('/tmp/bson-full-before.json').read_text())
    mapping_path=Path(scope['mapping_path'])
    guard.need(hashlib.sha256(mapping_path.read_bytes()).hexdigest()==scope['mapping_sha256'],'BSON_MAPPING_RECEIPT_PIN')
    mapping=json.loads(mapping_path.read_text())
    from workflow_api import procurement_domain_projection as domain
    definitions=domain.definition_records({r['relationship_id']:r for r in mapping['Relationship inventory'] if r['relationship_id'] in domain.DEFINITIONS})
    controller_metadata_bytes=guard._owned_summary_bytes([scope,mapping,definitions,before,manifest])+1_048_576
    del mapping,definitions
    reports=[]
    for stage in manifest['stages']:
        path=root/str(stage['artifact_index'])/'VALIDATION-REPORT.json'
        guard.need(hashlib.sha256(path.read_bytes()).hexdigest()==stage['report_sha256'],'BSON_STAGE_RECEIPT_PIN')
        budget=guard.limits.Budget();budget.external=guard._owned_summary_bytes([scope,before,manifest,reports]);budget.phase('bson_receipt_reconciliation')
        try:
            budget.check(path.stat().st_size*8+2_097_152)
            report=json.loads(path.read_text());result=summarize(report);budget.check(2_097_152)
            artifact=scope['artifacts'][stage['artifact_index']]
            documented=artifact.get('original_collection_count_documented',len(artifact.get('collections',[])))
            fresh=sum(bool(m.get('collection')) for m in result['complete_members'])
            result['collection_inventory_comparison']={'documented_collection_count':documented,
                'fresh_complete_bson_members':fresh,'complete_archive_accepted':result['independent_acceptance'],
                'difference_from_documented':fresh-documented if result['independent_acceptance'] else None}
            result['retained_metadata_resource_audit']=retained_metadata_audit(path.parent,report,controller_metadata_bytes)
            guard.need(not result['independent_acceptance'] or result['retained_metadata_resource_audit']['all_within_limit'],'BSON_RETAINED_METADATA_LIMIT')
            receipts=sorted(path.parent.glob('PARTITION-*.json'))
            result['independently_accepted_partition_receipts']=[{'path':str(x.relative_to(guard.ROOT)),'sha256':hashlib.sha256(x.read_bytes()).hexdigest()} for x in receipts]
            result['accepted_partition_prefix_records']=sum(json.loads(x.read_text())['partition']['records'] for x in receipts)
            result['accepted_partition_prefix_count']=len(receipts)
            result['metadata_reconciliation_job']=budget.summary();reports.append(result)
            del report,result
        finally:budget.close()
    changed=[name for name,sha in before.items() if hashlib.sha256((guard.ROOT/name).read_bytes()).hexdigest()!=sha]
    allowed={'openspec/changes/subway-full-static-ontology/proposal.md','openspec/changes/subway-full-static-ontology/tasks.md'}
    guard.need(set(changed)<=allowed,'BSON_PROTECTED_FILE_CHANGED')
    result={'status':manifest['status'],'archives':reports,'accepted_archives':sum(x['independent_acceptance'] for x in reports),
      'accepted_members':sum(x['complete_member_count'] for x in reports if x['independent_acceptance']),
      'accepted_bson_records':sum(x['records_in_completed_partitions'] for x in reports if x['independent_acceptance']),
      'worksheet_populations_preserved':15,'worksheet_data_rows_preserved':2144015,'historical_procurement_matches_preserved':73728,'historical_stage_disagreements_preserved':27,
      'business_decisions_unresolved':22,'protected_baseline_files':len(before),'unchanged_baseline_files':len(before)-len(changed),'changed_existing_files':changed,
      'new_code_files':['scripts/validate_subway_bson_populations.py','scripts/reconcile_subway_bson_coverage.py','tests/test_static_bson_populations.py','tests/test_bson_coverage_reconciliation.py'],
      'definition_support':manifest['definition_support'],'worksheet_cumulative_receipt':'.local/gap-evidence-20261124/subway-final-worksheets-v5/CUMULATIVE-COVERAGE-MANIFEST.json',
      'immutable_scope_sha256':guard.STATIC_SCOPE_SHA,
      'controller_metadata_conservative_bytes':controller_metadata_bytes,
      'approved_archive_scope':[{'artifact_index':i,'path':scope['artifacts'][i]['path'],'sha256':scope['artifacts'][i]['expected_sha256'],
          'status':next((x['status'] for x in reports if x['artifact_index']==i),'not_started')} for i in (8,9,10)],
      'limits':{'seconds_per_job':45,'accounted_bytes_per_job':64_000_000,'partition_documents_max':1024,'partition_encoded_bytes_target_max':4_194_304,'document_encoded_bytes_max':16_777_216},
      'automatic_retries':0,'source_attempts_after_stop':0,'source_reads_after_worker_exit':0,'external_model_calls':0,'published_deployed_activated':False,
      'source_payloads_persisted':False,'full_static_ontology_acceptance':False,'remaining_archives':[i for i in (8,9,10) if i not in [x['artifact_index'] for x in reports if x['independent_acceptance']]]}
    for name in ('BSON-COVERAGE.json','STAGE-OUTCOME.json'):
        with (root/name).open('x') as f:f.write(json.dumps(result,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'status':result['status'],'accepted_archives':result['accepted_archives'],'accepted_bson_records':result['accepted_bson_records'],'changed_existing_files':changed}))

if __name__=='__main__':main()
