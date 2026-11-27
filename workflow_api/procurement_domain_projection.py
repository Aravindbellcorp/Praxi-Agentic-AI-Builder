"""Private metadata-only Procurement catalog; uses the existing preview resolver.

No stores, framework, I/O, API or registration. Definition evidence remains source
scoped; this catalog is not an executable join grant or business policy approval.
"""
from copy import deepcopy
from . import procurement_reference_preview as h
from .data_relationships import fingerprint
from .ontology_model import validate_record

VERSION = 'subway.procurement-approval.reference.v3'
EXTENSIONS = {'REL0060': ('PurchaseOrder', 'PurchaseRequest', 'originates_from', 'verified_reference', 'Ecc94e65ebc32'), 'REL0061': ('PurchaseRequest', 'PurchaseOrder', 'converted_to', 'verified_reference', 'E115ca55bfc87'), 'REL0065': ('PurchaseRequest', 'ApprovalCycle', 'has_approval_cycle', 'verified_reference', 'E90bd8a3cbf65'), 'REL0070': ('BudgetReservation', 'PurchaseRequest', 'reserves_for', 'verified_reference', 'E1b656ab2f52c'), 'REL0078': ('AllocationMovement', 'PurchaseRequest', 'moves_allocation_for', 'verified_reference', 'E786a9af1c934'), 'REL0151': ('PurchaseRequest', 'ApprovalCycle', 'references', 'verified_reference', 'E9ebb1c5639f5'), 'REL0158': ('PurchaseRequest', 'PRLine', 'contains_occurrence', 'supported_derivation', 'Eb7bda7f790e0'), 'REL0159': ('PRLine', 'StoreAllocation', 'contains_occurrence', 'supported_derivation', 'Eaf6acf0ae0a9'), 'REL0161': ('PurchaseOrder', 'POCharge', 'contains_occurrence', 'supported_derivation', 'Eb5d46c6301ee'), 'REL0162': ('GoodsReceipt', 'ReceivedCharge', 'contains_occurrence', 'supported_derivation', 'Eda4428d3ff23'), 'REL0165': ('ReceivedCharge', 'POCharge', 'references_parent_scoped_occurrence', 'verified_reference', 'Ef0cc32318325'), 'REL0166': ('POLine', 'PRLine', 'references_parent_scoped_occurrence', 'verified_reference', 'E1525be048677')}
EXTENSION_HASHES = {'REL0060': '5bc7f11e8582f5419d7aeb83e4346e5ac1d0ee497c4ec24a13cbccd48510f3b4', 'REL0061': 'a720cafa1de21daaea43ef628cfb9117dda9f779568aae41d018dce59474157b', 'REL0065': '6240238b8c9d7ae9c47fc41a6cf2736d3a5efa989ad45b25cacd842dd60ea430', 'REL0070': '0c413b7d53aba92076e202a63eeb137470267bfba17c23d502898f2c1c56eadc', 'REL0078': 'cf78a8dfc7a34107d0eeb6a60dbe14e0fc722428f226114d9b9f0f75159e39a3', 'REL0151': '9dfe7726ef88bdb20f7faa23223be789b58495be0ad3c5de1e28cc1feac706bd', 'REL0158': 'eb360fe79003668f79349454bd8f1aee13c2b2726a0636d8eadfcf434babd6bc', 'REL0159': 'ebc31cd6c5c0655510d29cfd61b46f50ea07afa7a9f2ea6c677c808a58e84721', 'REL0161': 'c5b37a936e3ca1f5846472740ca3fbd2df1a32618d64cc91eedb93862f0eacbf', 'REL0162': 'ed06b69fe6bcc0291b7eca38d3829a4eae1d7a8bb51f6f2a58f2759979f01786', 'REL0165': 'd304662764a9b3fe0039ce125191060138456f1fe9cec86fb19f880d5635cc18', 'REL0166': '87b2ba584058b3803aff126c2bf81fc27da371e228e3d4c3663704f9bb19316c'}
EXTENSIONS.update({'REL0089': ('ApprovalCycle', 'ApprovalCycle', 'supersedes', 'verified_reference', 'Ee865d1e12a9e'), 'REL0152': ('PurchaseOrder', 'ApprovalCycle', 'references', 'verified_reference', 'E015218c2dc5a')})
EXTENSION_HASHES.update({'REL0089': '8c39d348480adea1c3f4ca2b39d6257c496375d17f354760e066362a005dd914', 'REL0152': '9fa26488a815ef4de87a3a83ccd4e7b26ef8dfffc669d28705bf4fba41301532'})
DEFINITIONS = {**h._DEFINITIONS, **EXTENSIONS}
DEFINITION_HASHES = {**h._DEFINITION_HASHES, **EXTENSION_HASHES}
BINDINGS = {**h._BINDINGS,
 'PurchaseRequest': ('finance_v2.purchaserequests', None, None),
 'PRLine': ('nested:finance_v2.purchaserequests.items[]', 'PurchaseRequest', 'items[]'),
 'StoreAllocation': ('nested:finance_v2.purchaserequests.items[].allocations[]', 'PRLine', 'allocations[]'),
 'BudgetReservation': ('finance_v2.budgetreservations', None, None),
 'AllocationMovement': ('finance_v2.allocationmovements', None, None),
 'POCharge': ('nested:finance_v2.purchaseorders.extraCharges[]', 'PurchaseOrder', 'extraCharges[]'),
 'ReceivedCharge': ('nested:finance_v2.grns.receivedExtraCharges[]', 'GoodsReceipt', 'receivedExtraCharges[]')}
MEMBER_OF = {k: v[0].removeprefix('nested:').split('.')[1] for k,v in BINDINGS.items()}
MEMBERS = frozenset(MEMBER_OF.values())
PATHS = {'REL0064':'approvalId','REL0066':'purchaseOrderId','REL0069':'approvalId',
 'REL0149':'stages[]','REL0157':'items[]','REL0160':'receivedItems[]','REL0164':'poItemId',
 'REL0060':'purchaseRequestId','REL0061':'purchaseOrderIds[]','REL0065':'approvalId',
 'REL0070':'prId','REL0078':'prId','REL0151':'previousApprovalIds[]','REL0158':'items[]',
 'REL0159':'allocations[]','REL0161':'extraCharges[]','REL0162':'receivedExtraCharges[]',
 'REL0165':'poExtraChargeId','REL0166':'prItemId','REL0089':'previousApprovalId','REL0152':'previousApprovalIds[]'}
SCALAR = {'REL0089','REL0060','REL0065','REL0070','REL0078','REL0165','REL0166'}
CONTAINMENT = {'REL0158','REL0159','REL0161','REL0162'}
PARENT_RULES = {'REL0165':'REL0066','REL0166':'REL0060'}
SELECTION_RULE_VERSIONS = frozenset({'complete_local_pr_v1', 'complete_remaining_paths_v1'})
MANIFEST_VERSIONS = (('selection_rule_version','complete_local_pr_v1'),
 ('extractor_version','finance_v2_domain_v1'),('oracle_version','independent_domain_v1'))


def definition_records(metadata):
    """Existing ontology shape for Procurement concepts; no store instantiation.

    Approvals and exact mapping tiers remain in the sidecar because existing
    ontology_model cannot represent them. No accepted/approved status is invented.
    """
    if set(metadata)!=set(DEFINITIONS) or any(fingerprint(metadata[k])!=DEFINITION_HASHES[k] for k in metadata):
        h._fail('REFERENCE_EVIDENCE_INVALID')
    result=[]
    for concept in sorted(set(BINDINGS)-{'ApprovalCycle','ApprovalStage'}):
        record={'id':concept,'kind':'concept','layer':'domain','domain':'Procurement',
          'label':concept,'definition':'Source-qualified technical record; business policy unresolved.',
          'dependencies':[],'source_refs':[BINDINGS[concept][0]], 'evidence_class':'observed_fact','properties':{}}
        validate_record(record);result.append(record)
    return {'version':VERSION,'revision':fingerprint(result), 'records':result,
            'mapping_sha256':h.MAPPING_SHA256,'evidence_extents':deepcopy(metadata),
            'representation_limit':'Approvals and exact tiers retained in private sidecar only'}


def seal(sidecar):
    for key,source in sidecar['sources'].items():
        refs={h.record_identity(source,r) for r in sidecar['records'] if r['source']==key}
        content={'records':[r for r in sidecar['records'] if r['source']==key],
                 'relationships':[r for r in sidecar['relationships'] if r['subject_ref'] in refs]}
        source['projection_sha256']=fingerprint({k:sorted(v,key=fingerprint) for k,v in content.items()})
    sidecar['integrity_sha256']=fingerprint({k:v for k,v in sidecar.items() if k!='integrity_sha256'})
    return sidecar


def preview(auth, resolve_current, authorize_source, sidecar, request):
    if sidecar.get('version') != VERSION:
        h._fail('SOURCE_VERSION_STALE',409)
    return h.preview(auth,resolve_current,authorize_source,sidecar,request)


def _typed(value):
    if type(value) is int:return {'type':'integer','value':str(value)}
    if type(value) is str:return {'type':'string','value':value}
    h._fail('DOMAIN_SCHEMA_INCOMPATIBLE')


def value(doc,key,kind,optional=False):
    if optional and key not in doc:return ('missing',None)
    if optional and doc[key] is None:return ('null',None)
    if key not in doc or type(doc[key]) is not kind:h._fail('DOMAIN_SCHEMA_INCOMPATIBLE')
    result=doc[key]
    if kind in (int,str):h._native(_typed(result))
    return ('observed',result) if optional else result


def project_reference_records(member,doc,ordinal):
    """Whitelist only identities and supported selectors; no payload or actors.

    Node=(concept,native,parent-node,path,index,document ordinal). Observation=
    (REL,subject,target concept,key,parent selector node,state,original index).
    Parent pointers refer to the original physical occurrence, never an array key.
    """
    kinds={'purchaseorders':'PurchaseOrder','purchaserequests':'PurchaseRequest',
           'budgetreservations':'BudgetReservation','allocationmovements':'AllocationMovement',
           'grns':'GoodsReceipt','approvals':'ApprovalCycle','stages':'ApprovalStage'}
    if member not in kinds:h._fail('DOMAIN_SCHEMA_INCOMPATIBLE')
    top=(kinds[member],value(doc,'_id',int),None,None,None,ordinal)
    nodes=[top];observations=[]
    def ref(rel,subject,state_key,parent=None,index=None):
        state,key=state_key
        observations.append((rel,subject,DEFINITIONS[rel][1],key,parent,state,index))
    def child(kind,row,parent,path,index,rel):
        native_field='allocationId' if kind=='StoreAllocation' else '_id'
        node=(kind,value(row,native_field,str),parent,path,index,ordinal)
        nodes.append(node);ref(rel,parent,('observed',node[1]),parent,index)
        return node
    if member=='purchaseorders':
        if 'previousApprovalIds' not in doc or doc['previousApprovalIds'] is None:
            ref('REL0152',top,('missing' if 'previousApprovalIds' not in doc else 'null',None))
        else:
            for i,key in enumerate(value(doc,'previousApprovalIds',list)):
                if type(key) is not int:h._fail('DOMAIN_SCHEMA_INCOMPATIBLE')
                ref('REL0152',top,('observed',key),index=i)
        ref('REL0064',top,value(doc,'approvalId',int,True))
        pr=value(doc,'purchaseRequestId',int,True)
        ref('REL0060',top,pr)
        # Parent selector is a typed native PR claim, not an inferred master.
        for i,row in enumerate(value(doc,'items',list)):
            node=child('POLine',row,top,'items[]',i,'REL0157')
            ref('REL0166',node,value(row,'prItemId',str,True),pr,i)
        for i,row in enumerate(value(doc,'extraCharges',list)):
            child('POCharge',row,top,'extraCharges[]',i,'REL0161')
    elif member=='purchaserequests':
        ref('REL0065',top,value(doc,'approvalId',int,True))
        if 'previousApprovalIds' not in doc or doc['previousApprovalIds'] is None:
            ref('REL0151',top,('missing' if 'previousApprovalIds' not in doc else 'null',None))
        else:
            for i,key in enumerate(value(doc,'previousApprovalIds',list)):
                if type(key) is not int:h._fail('DOMAIN_SCHEMA_INCOMPATIBLE')
                ref('REL0151',top,('observed',key),index=i)
        for i,key in enumerate(value(doc,'purchaseOrderIds',list)):
            if type(key) is not int:h._fail('DOMAIN_SCHEMA_INCOMPATIBLE')
            ref('REL0061',top,('observed',key),index=i)
        for i,row in enumerate(value(doc,'items',list)):
            node=child('PRLine',row,top,'items[]',i,'REL0158')
            for j,allocation in enumerate(value(row,'allocations',list)):
                child('StoreAllocation',allocation,node,'allocations[]',j,'REL0159')
    elif member=='grns':
        po=value(doc,'purchaseOrderId',int,True);ref('REL0066',top,po)
        for i,row in enumerate(value(doc,'receivedItems',list)):
            node=child('ReceiptLine',row,top,'receivedItems[]',i,'REL0160')
            ref('REL0164',node,value(row,'poItemId',str,True),po,i)
        for i,row in enumerate(value(doc,'receivedExtraCharges',list)):
            node=child('ReceivedCharge',row,top,'receivedExtraCharges[]',i,'REL0162')
            ref('REL0165',node,value(row,'poExtraChargeId',str,True),po,i)
    elif member=='approvals':
        ref('REL0089',top,value(doc,'previousApprovalId',int,True))
        for i,key in enumerate(value(doc,'stages',list)):
            if type(key) is not int:h._fail('DOMAIN_SCHEMA_INCOMPATIBLE')
            ref('REL0149',top,('observed',key),index=i)
    elif member=='stages':ref('REL0069',top,value(doc,'approvalId',int,True))
    else:ref('REL0070' if member=='budgetreservations' else 'REL0078',top,value(doc,'prId',int,True))
    return nodes,observations

