import pytest
from scripts import reconcile_subway_bson_coverage as r

def test_nested_absence_distinct_from_null_and_duplicate_occurrences():
    binding=r.CONTAINMENT['REL0157'];profile={'fields':{binding:{'amount':{'field':'amount','field_id':'F1'}}}}
    parts=[{'relationships':[{'relationship_id':'REL0157','state':'matched','occurrences':3}],
            'fields':[{'field_id':'F1','state':'observed','occurrences':1},{'field_id':'F1','state':'null','occurrences':1}]}]
    x=r.reconcile_fields(profile,parts);assert x['mapped_nested_occurrences'][binding]==3
    assert x['mapped_fields'][0]['validated_states']=={'observed':1,'missing':1,'null':1,'unresolved':0,'error':0,'withheld':0}
    assert x['nested_absent_attribute_occurrences']==1

def test_nested_field_overcount_fails_closed():
    binding=r.CONTAINMENT['REL0157'];profile={'fields':{binding:{'x':{'field':'x','field_id':'F'}}}}
    parts=[{'relationships':[{'relationship_id':'REL0157','state':'matched','occurrences':1}],
            'fields':[{'field_id':'F','state':'observed','occurrences':2}]}]
    with pytest.raises(r.guard.limits.Blocked):r.reconcile_fields(profile,parts)

def test_absent_nested_population_does_not_invent_fields():
    binding=r.CONTAINMENT['REL0159'];profile={'fields':{binding:{'x':{'field':'x','field_id':'F'}}}}
    x=r.reconcile_fields(profile,[{'relationships':[],'fields':[]}]);assert x['nested_absent_attribute_occurrences']==0
    assert not any(x['mapped_fields'][0]['validated_states'].values())

def test_complete_physical_intervals_and_empty_members():
    members=[{'member':'a','collection':'a','records':3,'bytes':30},{'member':'b','collection':'b','records':0,'bytes':0}]
    parts=[{'member':'a','first_ordinal':1,'last_ordinal':2,'records':2,'first_byte_offset':0,'last_byte_offset':20,'bytes':20,'record_dispositions':{'represented':2}},
           {'member':'a','first_ordinal':3,'last_ordinal':3,'records':1,'first_byte_offset':20,'last_byte_offset':30,'bytes':10,'record_dispositions':{'unresolved':1}}]
    assert r.verify_boundaries(members,parts)=={'members':2,'partitions':2,'records':3,'bytes':30}

@pytest.mark.parametrize('field,value',[('first_ordinal',2),('first_byte_offset',1),('last_ordinal',3),('bytes',9)])
def test_physical_receipt_gaps_and_overlaps_fail(field,value):
    members=[{'member':'a','collection':'a','records':1,'bytes':10}]
    part={'member':'a','first_ordinal':1,'last_ordinal':1,'records':1,'first_byte_offset':0,'last_byte_offset':10,'bytes':10,'record_dispositions':{'represented':1}}
    part[field]=value
    with pytest.raises(r.guard.limits.Blocked):r.verify_boundaries(members,[part])

@pytest.mark.parametrize('auth',[False,True])
def test_retained_resource_audit_cannot_accept_a_breached_job(tmp_path,auth):
    p={'jobs':[],'index_authentication_jobs':[],'partitions':[]}
    p['index_authentication_jobs' if auth else 'jobs']=[{'whole_run_accounted_peak_bytes':64_000_001,'phases':{'validation':{'owned_peak_bytes':0}}}]
    report={'profile':{'fields':{}},'coverage':p}
    result=r.retained_metadata_audit(tmp_path,report)
    assert not result['all_within_limit']
    assert result['jobs'][0]['conservative_accounted_upper_bound_bytes']>64_000_000
