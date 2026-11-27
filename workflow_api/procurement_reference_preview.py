"""Unwired offline procurement reference preview (v1 synthetic, v2 snapshot/derived). No persistence, providers or startup.

Callbacks are trusted server dependencies, never request fields. This internal
boundary is not authentication middleware and must not be exposed directly.
Definition evidence describes the pinned mapping; instance scopes remain explicit.
"""
from copy import deepcopy
import json
import re

from .data_relationships import fingerprint
from .google_connections import GoogleConnections
from .service import ApiFailure

VERSION = 'subway.procurement-approval.reference.v1'
SNAPSHOT_VERSION = 'subway.procurement-approval.reference.v2'
MAPPING_SHA256 = 'df730690d46a86f63e7a121d42506791d835b710b458bec4956aa5f7ae131a2f'
ARCHITECTURE_SHA256 = 'e99551bbf593ab2a75259f6a595ae346a74c8b01e3bd63b21e7d8479bb8ce128'
MAX_INPUT_BYTES = 256 * 1024
MAX_OUTPUT_BYTES = 2_000_000
_DEFINITIONS = {
    'REL0064': ('PurchaseOrder', 'ApprovalCycle', 'has_approval_cycle', 'verified_reference', 'E821bc963387d'),
    'REL0066': ('GoodsReceipt', 'PurchaseOrder', 'receives_against', 'verified_reference', 'E6b848c7aa414'),
    'REL0069': ('ApprovalStage', 'ApprovalCycle', 'belongs_to_cycle', 'verified_reference', 'Ef9d83a46940f'),
    'REL0149': ('ApprovalCycle', 'ApprovalStage', 'references', 'verified_reference', 'Ee8e315a8f6a7'),
    'REL0157': ('PurchaseOrder', 'POLine', 'contains_occurrence', 'supported_derivation', 'E2e1946d8a3c1'),
    'REL0160': ('GoodsReceipt', 'ReceiptLine', 'contains_occurrence', 'supported_derivation', 'Ebdf562fb3602'),
    'REL0164': ('ReceiptLine', 'POLine', 'references_parent_scoped_occurrence', 'verified_reference', 'E3cadddc20e83'),
}
_DEFINITION_HASHES = {
    'REL0064': 'bda88fbf95250b9c65c3c8281d6288b343b4b5ec08ed97c96d3eae98504c5887',
    'REL0066': '6c7396c9944141ce4607aa4d7546589be8519fe53818f21e184eff3f1dc6b0c1',
    'REL0069': 'e4384578e6abe39e3e827934f9e241d40efa9fc916ac0f129587c7f93177de7d',
    'REL0149': '1e2613337b32a4847c0d24222fe316810110ef834d7bb51fe5b25191b4312031',
    'REL0157': '4b6c6c801f82432315f4bcba2803bd2a6cc4cdc016985d4795ba23b1437583b3',
    'REL0160': 'd5009f73dd69ceae5662e2115fe48330dff1cc89e1df7990d3a68d0a40e3b1be',
    'REL0164': 'c8eb9da836a0f051e258e2f438ac5d9ab794a1d29bc4ea7556ee011325aac225',
}
_BINDINGS = {
    'PurchaseOrder': ('finance_v2.purchaseorders', None, None),
    'POLine': ('nested:finance_v2.purchaseorders.items[]', 'PurchaseOrder', 'items[]'),
    'GoodsReceipt': ('finance_v2.grns', None, None),
    'ReceiptLine': ('nested:finance_v2.grns.receivedItems[]', 'GoodsReceipt', 'receivedItems[]'),
    'ApprovalCycle': ('finance_v2.approvals', None, None),
    'ApprovalStage': ('finance_v2.stages', None, None),
}


def _fail(code='REFERENCE_PREVIEW_INVALID', status=422):
    raise ApiFailure(code, 'The offline reference preview could not be validated.', status)


def _exact(value, required, optional=()):
    if type(value) is not dict or not set(required) <= value.keys() or set(value) - set(required) - set(optional):
        _fail()


def _text(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_:./\[\]-]{1,160}', value):
        _fail()
    return value


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
        _fail()
    return value


def _native(value, depth=0):
    _exact(value, ('type', 'value'))
    kind, raw = value['type'], value['value']
    if kind == 'composite':
        if depth >= 2 or type(raw) is not list or not 1 <= len(raw) <= 8:
            _fail()
        for part in raw:
            _native(part, depth + 1)
    elif kind == 'integer':
        if not isinstance(raw, str) or len(raw) > 160 or not re.fullmatch(r'0|-?[1-9][0-9]*', raw):
            _fail()
    elif kind == 'string':
        if not isinstance(raw, str) or not raw or len(raw.encode()) > 16000:
            _fail()
    elif kind == 'uuid':
        if not isinstance(raw, str) or not re.fullmatch(r'[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}', raw):
            _fail()
    elif kind == 'objectid':
        if not isinstance(raw, str) or not re.fullmatch('[a-f0-9]{24}', raw):
            _fail()
    else:
        _fail()


def _identity_binding(concept):
    if concept in _BINDINGS:
        return _BINDINGS[concept][0]
    from .procurement_domain_projection import BINDINGS
    if concept not in BINDINGS:
        _fail()
    return BINDINGS[concept][0]


def record_identity(source, record):
    """Typed, parent-qualified physical identity; not an authority decision."""
    return fingerprint({
        'identity_version': VERSION,
        'scope': {k: source[k] for k in ('customer_id', 'workspace_id', 'owner_id',
                  'source_instance_id', 'snapshot_id', 'schema_version', 'transform_version', 'identity_version')},
        'binding': _identity_binding(record['concept_id']),
        'native_key': record['native_key'], 'parent': record['parent'],
        'path': record['path'], 'index': record['index'],
    })


def _authority(auth, resolver):
    if not callable(resolver):
        _fail('OPERATION_NOT_AUTHORIZED', 403)
    try:
        scope = GoogleConnections.identity(auth)
        if 'workspace:read' not in auth.get('scopes', []):
            _fail('OPERATION_NOT_AUTHORIZED', 403)
        current = resolver(*scope)
        if GoogleConnections.identity(current) != scope or current['subject'] != auth['subject'] or 'workspace:read' not in current.get('scopes', []):
            _fail('OPERATION_NOT_AUTHORIZED', 403)
        return deepcopy(current)
    except Exception:
        _fail('OPERATION_NOT_AUTHORIZED', 403)


def _source_access(auth, callback, source):
    # Callback returns the current server-owned manifest (the test double of the
    # existing owned-source boundary), not a truthy permission or caller's IDs.
    try:
        bound = callback(auth, source['connection_id'])
    except Exception:
        _fail('DATA_SOURCE_NOT_FOUND', 404)
    if type(bound) is not dict:
        _fail('DATA_SOURCE_NOT_FOUND', 404)
    if bound != source:
        _fail('SOURCE_VERSION_STALE', 409)


def _json_size(value):
    try:
        return len(json.dumps(value, allow_nan=False, ensure_ascii=True).encode())
    except (TypeError, ValueError, RecursionError, UnicodeError):
        _fail()



def _snapshot_manifest(sidecar, catalog=None):
    manifest = sidecar['snapshot_manifest']
    derived = sidecar['origin'] == 'derived_negative_case'
    _exact(manifest, ('archive_sha256', 'members', 'selection_rule_version', 'selection_digest',
                      'extractor_version', 'oracle_version', 'relation_counts'),
           ('base_slice_digest', 'mutation_id') if derived else ())
    for key in ('archive_sha256', 'selection_digest'):
        _hash(manifest[key])
    versions = catalog.MANIFEST_VERSIONS if catalog else (('selection_rule_version', 'minimal_complete_po_v1'),
                          ('extractor_version', 'finance_v2_projection_v1'),
                          ('oracle_version', 'independent_reference_v1'))
    for key, expected in versions:
        if key == 'selection_rule_version' and catalog:
            if type(manifest[key]) is not str or manifest[key] not in catalog.SELECTION_RULE_VERSIONS:
                _fail('REFERENCE_EVIDENCE_INVALID')
        elif manifest[key] != expected:
            _fail('REFERENCE_EVIDENCE_INVALID')
    if derived:
        _hash(manifest.get('base_slice_digest'))
        _text(manifest.get('mutation_id'))
    if catalog:
        if not manifest['members'] or set(manifest['members']) - set(catalog.MEMBERS):
            _fail('REFERENCE_EVIDENCE_INVALID')
    else:
        _exact(manifest['members'], ('purchaseorders', 'grns', 'approvals', 'stages'))
    for member in manifest['members'].values():
        _exact(member, ('sha256', 'bytes', 'documents'))
        _hash(member['sha256'])
        for key in ('bytes', 'documents'):
            if type(member[key]) is not int or member[key] < 0:
                _fail()
    _exact(manifest['relation_counts'], catalog.DEFINITIONS if catalog else _DEFINITIONS)
    for rel, count in manifest['relation_counts'].items():
        if type(count) is not int or count != sum(r.get('REL_id') == rel for r in sidecar['relationships']):
            _fail('REFERENCE_EVIDENCE_INVALID')
    return manifest


def _snapshot_provenance(value, manifest, relationship=False, catalog=None):
    _exact(value, ('artifact_sha256', 'member', 'member_sha256', 'document_ordinal'),
           ('selector_path', 'occurrence_index', 'selector_state') if relationship else ())
    if value['artifact_sha256'] != manifest['archive_sha256'] or value['member'] not in manifest['members']:
        _fail('REFERENCE_EVIDENCE_INVALID')
    member = manifest['members'][value['member']]
    if value['member_sha256'] != member['sha256'] or type(value['document_ordinal']) is not int or not 1 <= value['document_ordinal'] <= member['documents']:
        _fail('REFERENCE_EVIDENCE_INVALID')
    if relationship:
        if value.get('selector_path') not in (set(catalog.PATHS.values()) if catalog else {'approvalId', 'purchaseOrderId', 'items[]', 'receivedItems[]', 'stages[]', 'poItemId'}):
            _fail()
        index = value.get('occurrence_index')
        if index is not None and (type(index) is not int or not 0 <= index < 50):
            _fail('DATA_QUERY_LIMIT')
        if value.get('selector_state') not in ({'observed', 'missing', 'null', 'unsupported'} if catalog else {'observed', 'missing', 'null'}):
            _fail()


def preview(auth, resolve_current, authorize_source, sidecar, request):
    """Return bounded reference metadata, or safe ApiFailure; never authenticate raw claims.

    No input object is modified. No raw source value, identifier or arbitrary
    evidence string is returned: opaque hashes resolve into the caller's sidecar.
    Traversal is adjacency in either direction; output predicates retain direction.
    """
    catalog = None
    if type(sidecar) is dict and sidecar.get('version') == 'subway.procurement-approval.reference.v3':
        from . import procurement_domain_projection as catalog
    definitions = catalog.DEFINITIONS if catalog else _DEFINITIONS
    bindings = catalog.BINDINGS if catalog else _BINDINGS
    definition_hashes = catalog.DEFINITION_HASHES if catalog else _DEFINITION_HASHES
    current = _authority(auth, resolve_current)
    if not callable(authorize_source):
        _fail('OPERATION_NOT_AUTHORIZED', 403)
    if _json_size(sidecar) > MAX_INPUT_BYTES or _json_size(request) > MAX_INPUT_BYTES:
        _fail('DATA_QUERY_LIMIT')
    try:
        sidecar, request = deepcopy(sidecar), deepcopy(request)
    except RecursionError:
        _fail()
    initial_hash = fingerprint(sidecar)
    _exact(request, ('root_record_ref', 'selected_REL_ids', 'include_structural', 'max_depth', 'max_records'))
    root = _hash(request['root_record_ref'])
    selected = request['selected_REL_ids']
    if type(selected) is not list or not 1 <= len(selected) <= 7 or any(type(x) is not str or x not in definitions for x in selected) or len(set(selected)) != len(selected):
        _fail()
    if type(request['include_structural']) is not bool:
        _fail()
    if type(request['max_depth']) is not int or not 0 <= request['max_depth'] <= 2 or type(request['max_records']) is not int or not 1 <= request['max_records'] <= 25:
        _fail('DATA_QUERY_LIMIT')
    _exact(sidecar, ('version', 'origin', 'mapping_sha256', 'architecture_sha256', 'sources', 'records', 'relationships', 'integrity_sha256'), ('snapshot_manifest',))
    v2 = sidecar['version'] == SNAPSHOT_VERSION or catalog is not None
    if v2:
        if sidecar['origin'] not in {'offline_snapshot_slice', 'derived_negative_case'} or 'snapshot_manifest' not in sidecar:
            _fail()
    elif sidecar['version'] != VERSION or sidecar['origin'] != 'synthetic_fixture' or 'snapshot_manifest' in sidecar:
        _fail()
    if sidecar['mapping_sha256'] != MAPPING_SHA256 or sidecar['architecture_sha256'] != ARCHITECTURE_SHA256:
        _fail('SOURCE_VERSION_STALE', 409)
    if _hash(sidecar['integrity_sha256']) != fingerprint({k: v for k, v in sidecar.items() if k != 'integrity_sha256'}):
        _fail('SOURCE_VERSION_STALE', 409)
    sources, records, relations = sidecar['sources'], sidecar['records'], sidecar['relationships']
    if type(sources) is not dict or not 1 <= len(sources) <= 4 or type(records) is not list or type(relations) is not list:
        _fail()
    if len(records) > 50 or len(relations) > 50:
        _fail('DATA_QUERY_LIMIT')
    manifest = _snapshot_manifest(sidecar, catalog) if v2 else None
    basis = ('offline_snapshot_reference_check' if sidecar['origin'] == 'offline_snapshot_slice' else 'derived_negative_case') if v2 else 'synthetic_fixture'
    assertion_scope = 'selected_snapshot_slice' if v2 and sidecar['origin'] == 'offline_snapshot_slice' else 'test_only'
    scope = GoogleConnections.identity(current)
    for key, source in sources.items():
        _text(key)
        _exact(source, ('customer_id', 'workspace_id', 'owner_id', 'connection_id', 'source_instance_id', 'snapshot_id', 'schema_version', 'transform_version', 'identity_version', 'snapshot_sha256'), ('projection_sha256',) if v2 else ())
        if v2 and ('projection_sha256' not in source or source['snapshot_sha256'] != manifest['archive_sha256'] or source['snapshot_id'] != 'sha256:' + manifest['archive_sha256']):
            _fail('SOURCE_VERSION_STALE', 409)
        if catalog and source['source_instance_id'] != 'finance_v2':
            _fail('DATA_SOURCE_NOT_FOUND', 404)
        for name, value in source.items():
            (_hash if name in {'snapshot_sha256', 'projection_sha256'} else _text)(value)
        # Customer is derived from the existing dedicated-client workspace, never
        # from a sidecar or new permission store. Both fixture clients are tested.
        if scope != (source['workspace_id'], source['owner_id']) or scope[0] != 'client-' + source['customer_id']:
            _fail('DATA_SOURCE_NOT_FOUND', 404)
        _source_access(current, authorize_source, source)
    indexed, occurrences = {}, set()
    for record in records:
        _exact(record, ('source', 'concept_id', 'native_key', 'parent', 'path', 'index', 'provenance'), ('payload',))
        if type(record['source']) is not str or record['source'] not in sources or type(record['concept_id']) is not str or record['concept_id'] not in bindings:
            _fail()
        _native(record['native_key'])
        _, parent_type, path = bindings[record['concept_id']]
        if parent_type:
            _hash(record['parent'])
            if record['path'] != path or type(record['index']) is not int or not 0 <= record['index'] < 50:
                _fail()
        elif any(record[x] is not None for x in ('parent', 'path', 'index')):
            _fail()
        if v2:
            if 'payload' in record:
                _fail()
            _snapshot_provenance(record['provenance'], manifest, catalog=catalog)
            expected_member = (catalog.MEMBER_OF if catalog else {'PurchaseOrder': 'purchaseorders', 'POLine': 'purchaseorders', 'GoodsReceipt': 'grns', 'ReceiptLine': 'grns', 'ApprovalCycle': 'approvals', 'ApprovalStage': 'stages'})[record['concept_id']]
            if record['provenance']['member'] != expected_member:
                _fail('REFERENCE_EVIDENCE_INVALID')
        else:
            _exact(record['provenance'], ('artifact_sha256', 'locator'))
            _hash(record['provenance']['artifact_sha256'])
            _text(record['provenance']['locator'])
        rid = record_identity(sources[record['source']], record)
        if rid in indexed:
            _fail('REFERENCE_IDENTITY_DUPLICATE')
        if parent_type:
            position = (record['source'], record['parent'], record['path'], record['index'])
            if position in occurrences:
                _fail('REFERENCE_IDENTITY_DUPLICATE')
            occurrences.add(position)
        indexed[rid] = record
    for record in records:
        parent_type = bindings[record['concept_id']][1]
        if parent_type:
            parent = indexed.get(record['parent'])
            if not parent or parent['concept_id'] != parent_type or parent['source'] != record['source']:
                _fail('REFERENCE_PARENT_INVALID')
    if root not in indexed:
        _fail('DATA_SOURCE_NOT_FOUND', 404)
    edges, issues, descriptors, scalar_paths = [], [], set(), set()
    for rel in relations:
        _exact(rel, ('REL_id', 'subject_ref', 'target', 'definition_evidence_tier', 'definition_validation_extent', 'instance_evidence_tier', 'definition_evidence_refs', 'instance_validation_basis', 'assertion_scope', 'provenance'), ('instance_validation_extent',) if v2 else ())
        if type(rel['REL_id']) is not str or rel['REL_id'] not in definitions:
            _fail()
        source_type, target_type, predicate, definition_tier, evidence = definitions[rel['REL_id']]
        subject = indexed.get(_hash(rel['subject_ref']))
        if not subject or subject['concept_id'] != source_type:
            _fail()
        if rel['definition_evidence_tier'] != definition_tier or rel['definition_evidence_refs'] != [evidence]:
            _fail('REFERENCE_EVIDENCE_INVALID')
        if fingerprint(rel['definition_validation_extent']) != definition_hashes[rel['REL_id']]:
            _fail('REFERENCE_EVIDENCE_INVALID')
        tier = rel['instance_evidence_tier']
        if type(tier) is not str or tier not in {definition_tier, 'candidate', 'withheld'} or rel['instance_validation_basis'] != basis or rel['assertion_scope'] != assertion_scope:
            _fail('REFERENCE_EVIDENCE_INVALID')
        if v2:
            _snapshot_provenance(rel['provenance'], manifest, relationship=True, catalog=catalog)
            extent = rel.get('instance_validation_extent')
            _exact(extent, ('archive_sha256', 'selection_digest', 'scope', 'matched_count'))
            if extent['archive_sha256'] != manifest['archive_sha256'] or extent['selection_digest'] != manifest['selection_digest'] or extent['scope'] != assertion_scope or type(extent['matched_count']) is not int or not 0 <= extent['matched_count'] <= 50:
                _fail('REFERENCE_EVIDENCE_INVALID')
            expected_provenance = subject['provenance']
            if any(rel['provenance'][k] != expected_provenance[k] for k in expected_provenance):
                _fail('REFERENCE_EVIDENCE_INVALID')
        else:
            _exact(rel['provenance'], ('fixture_locator',))
            _text(rel['provenance']['fixture_locator'])
        descriptor = fingerprint([rel['REL_id'], rel['subject_ref'], rel['target']] + ([rel['provenance']['occurrence_index']] if catalog else []))
        if descriptor in descriptors:
            _fail('REFERENCE_DESCRIPTOR_DUPLICATE')
        descriptors.add(descriptor)
        if rel['REL_id'] in ({'REL0064', 'REL0066', 'REL0069', 'REL0164'} | (catalog.SCALAR if catalog else set())):
            scalar_path = (rel['REL_id'], rel['subject_ref'])
            if scalar_path in scalar_paths:
                _fail('REFERENCE_DESCRIPTOR_CONFLICT')
            scalar_paths.add(scalar_path)
        target = rel['target']
        if tier == 'withheld' and target is not None:
            _fail('REFERENCE_EVIDENCE_INVALID')
        matches = []
        if target is not None:
            _exact(target, ('source', 'concept_id', 'native_key', 'parent'), ('occurrence_index',) if catalog and rel['REL_id'] in catalog.CONTAINMENT | {'REL0157','REL0160'} else ())
            if 'occurrence_index' in target and (type(target['occurrence_index']) is not int or not 0 <= target['occurrence_index'] < 50):
                _fail('DATA_QUERY_LIMIT')
            if target['source'] != subject['source'] or target['concept_id'] != target_type:
                _fail('DATA_SOURCE_NOT_FOUND', 404)
            _native(target['native_key'])
            if catalog and rel['REL_id'] in catalog.PARENT_RULES and target['parent'] is None:
                _fail('REFERENCE_PARENT_INVALID')
            if target['parent'] is not None:
                _hash(target['parent'])
            matches = [rid for rid, r in indexed.items() if r['source'] == target['source'] and r['concept_id'] == target_type and r['native_key'] == target['native_key'] and (target['parent'] is None or r['parent'] == target['parent']) and ('occurrence_index' not in target or r['index'] == target['occurrence_index'])]
        if v2 and (extent['matched_count'] != len(matches) or (rel['provenance']['selector_state'] in {'missing', 'null', 'unsupported'}) != (target is None and tier != 'withheld')):
            _fail('REFERENCE_EVIDENCE_INVALID')
        reason = ('withheld' if tier == 'withheld' else 'candidate' if tier == 'candidate' else
                  'unsupported' if catalog and rel['provenance']['selector_state'] == 'unsupported' else 'absent' if target is None else 'dangling' if not matches else 'ambiguous' if len(matches) > 1 else None)
        if reason:
            issues.append((rel['subject_ref'], rel['REL_id'], reason))
        else:
            edges.append({'REL_id': rel['REL_id'], 'subject_ref': rel['subject_ref'], 'object_ref': matches[0],
                          'predicate': predicate, 'definition_evidence_tier': definition_tier,
                          'instance_evidence_tier': tier, 'instance_validation_basis': basis,
                          'assertion_scope': assertion_scope, 'definition_evidence_refs': [evidence],
                          'definition_validation_extent_ref': definition_hashes[rel['REL_id']],
                          'provenance_ref': fingerprint(rel['provenance']),
                          **({'instance_validation_extent_ref': fingerprint(extent)} if v2 else {})})
    # Authenticate complete snapshot content, not a self-reported hash. Authority
    # pins come from the required server callback, rechecked again before return.
    for key, source in sources.items():
        content = {'records': [r for r in records if r['source'] == key],
                   'relationships': [r for r in relations if indexed[r['subject_ref']]['source'] == key]}
        if v2:
            content = {k: sorted(v, key=fingerprint) for k, v in content.items()}
        if source['projection_sha256' if v2 else 'snapshot_sha256'] != fingerprint(content):
            _fail('SOURCE_VERSION_STALE', 409)
    valid = []
    for edge in edges:
        a, b = indexed[edge['subject_ref']], indexed[edge['object_ref']]
        wrong_parent = edge['REL_id'] in ({'REL0157', 'REL0160'} | (catalog.CONTAINMENT if catalog else set())) and b['parent'] != edge['subject_ref']
        scoped = {'REL0164': 'REL0066', **(catalog.PARENT_RULES if catalog else {})}
        if edge['REL_id'] in scoped:
            receipt = a['parent']
            orders = {e['object_ref'] for e in edges if e['REL_id'] == scoped[edge['REL_id']] and e['subject_ref'] == receipt}
            wrong_parent = len(orders) != 1 or b['parent'] not in orders
        if wrong_parent:
            issues.append((edge['subject_ref'], edge['REL_id'], 'parent_mismatch'))
        else:
            valid.append(edge)
    # Preserve array membership versus reverse-child observations independently.
    arrays = {(e['subject_ref'], e['object_ref']) for e in valid if e['REL_id'] == 'REL0149'}
    reverse = {(e['object_ref'], e['subject_ref']) for e in valid if e['REL_id'] == 'REL0069'}
    for cycle, stage in arrays ^ reverse:
        issues.append((cycle, 'REL0149', 'array_reverse_disagreement'))
    active = [e for e in valid if e['REL_id'] in selected and
              (request['include_structural'] or e['instance_evidence_tier'] != 'supported_derivation')]
    seen, frontier = {root}, {root}
    for _ in range(request['max_depth']):
        following = set()
        for e in active:
            if e['subject_ref'] in frontier:
                following.add(e['object_ref'])
            if e['object_ref'] in frontier:
                following.add(e['subject_ref'])
        following -= seen
        seen |= following
        if len(seen) > request['max_records']:
            _fail('DATA_QUERY_LIMIT')
        frontier = following
    emitted = sorted([e for e in active if e['subject_ref'] in seen and e['object_ref'] in seen], key=fingerprint)
    if len(emitted) > 50:
        _fail('DATA_QUERY_LIMIT')
    result = {
        'sidecar_version': sidecar['version'], 'origin': sidecar['origin'],
        'mapping_sha256': MAPPING_SHA256, 'architecture_sha256': ARCHITECTURE_SHA256,
        'source_snapshot_pins': sorted(fingerprint(s) for s in sources.values()),
        'record_refs': [{'record_ref': rid, 'concept_id': indexed[rid]['concept_id'],
                         'provenance_ref': fingerprint(indexed[rid]['provenance'])} for rid in sorted(seen)],
        'verified_edges': [e for e in emitted if e['instance_evidence_tier'] == 'verified_reference'],
        'structural_edges': [e for e in emitted if e['instance_evidence_tier'] == 'supported_derivation'],
        'reference_issues': [{'subject_ref': s, 'REL_id': r, 'code': reason} for s, r, reason in sorted(set(issues)) if s in seen and r in selected],
        'traversal_scope': {'root_record_ref': root, 'selected_REL_ids': sorted(selected),
                            'include_structural': request['include_structural'], 'max_depth': request['max_depth']},
        'completeness': 'complete_for_requested_snapshot_slice_traversal_only' if v2 else 'complete_for_requested_fixture_traversal_only',
        **({'archive_sha256': manifest['archive_sha256'], 'instance_manifest_ref': fingerprint(manifest)} if v2 else {}),
    }
    if catalog:
        states = {(r['subject_ref'], r['REL_id']): r['provenance']['selector_state'] for r in relations}
        for issue in result['reference_issues']:
            issue['selector_state'] = states.get((issue['subject_ref'], issue['REL_id']), 'observed')
        result['coverage'] = {'scope': 'provided_projection_only', 'business_payload': 'denied',
                              'excluded_meaning': ['store_identity', 'posting', 'currency', 'amounts', 'authorization_policy']}
    if _json_size(result) > MAX_OUTPUT_BYTES:
        _fail('DATA_QUERY_LIMIT')
    fresh = _authority(auth, resolve_current)
    if fresh != current:
        _fail('OPERATION_NOT_AUTHORIZED', 403)
    for source in sources.values():
        _source_access(fresh, authorize_source, source)
    # Callbacks do not receive the input. Retain an explicit immutability fence.
    if fingerprint(sidecar) != initial_hash:
        _fail('SOURCE_VERSION_STALE', 409)
    return result
