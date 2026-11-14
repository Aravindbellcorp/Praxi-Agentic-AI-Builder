"""Conservative exact grouped counts and one reviewed metadata scope; no source reads."""
from copy import deepcopy
import re
import hashlib,json

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()

GUIDANCE = (
    'Preserve the ORIGINAL analytical clauses, including count, all, grouping fields, population scope and exclusions; '
    'never paraphrase a requested count by status into status context or a detail sample. '
    'Counts grouped by a recorded field require engine COUNT(*) and group_by that field, not row counting or COUNT(field) which drops nulls. '
    'Keep source-wide context separate from symptom-specific evidence. '
    'Internal query exclusions of public research/delivery apply only to those internal queries, not to separate workflow search and protected-action steps. '
    'A public search returns links/snippets unless actual document text is retrieved; absent bulletins/manual text must be disclosed, never invented.'
)


def _name(value):
    return re.sub(r'[^a-z0-9]','',str(value).lower())


def grouped_counts(objective,catalog):
    """Recognize explicit source-wide COUNT ALL ... BY ... with exact catalog names.

    Ambiguous sources/fields, negations, narrower predicates, multiple grouping
    fields and other language remain with the existing planner and readiness.
    """
    result=[]
    clauses=re.split(r'[.!?;\n]+',objective)
    for clause in clauses:
        match=re.search(r'(?:^|\band\s+|\bseparately[, ]+)\s*count\s+all\s+(.+?)\s+by\s+(.+?)(?=\s+as\s+|,|$)',clause,re.I)
        if not match:continue
        prefix=clause[:match.start()]
        if re.search(r'\b(?:not|no|never|avoid|without|if|unless|when|optional)\b',prefix,re.I):continue
        source,group=match.groups()
        tail=clause[match.end():]
        if re.search(r'\b(?:where|with|from|between|since|during|excluding|only|except|for)\b',source+' '+group+' '+tail,re.I):continue
        if tail.strip() and not re.match(r'^\s*(?:as\s+(?:general|source[- ]wide)\s+context|,?\s*including\s+missing\s+statuses\s+separately)\s*$',tail,re.I):continue
        if re.search(r'\b(?:yesterday|today|last|previous|since|between|during)\b',objective,re.I):continue
        source_name=_name(source);group_name=_name(re.sub(r'^recorded\s+','',group,flags=re.I))
        candidates=[]
        for dataset in catalog.get('datasets',catalog.get('sources',[])):
            name=_name(dataset.get('name') or dataset.get('label',''))
            aliases={name,_name(dataset.get('label',''))}
            for mapping in catalog.get('confirmed_business_mappings',[]):
                if mapping.get('node_id')==dataset.get('dataset_id'):
                    entity=_name(mapping.get('entity_name',''));aliases.update((entity,entity+name))
            if source_name in aliases and source_name:candidates.append(dataset)
        if len(candidates)!=1:continue
        dataset=candidates[0]
        fields=[f for f in dataset.get('fields',[]) if _name(f.get('name','').split('.')[-1])==group_name]
        if len(fields)!=1:continue
        requirement=dict(dataset_id=dataset['dataset_id'],field_id=fields[0]['field_id'])
        if requirement not in result:result.append(requirement)
    return result


def count_query(requirement,*,native=False):
    query=dict(base_dataset_id=requirement['dataset_id'],joins=[],fields=[],filters=[],
        group_by=[requirement['field_id']],metrics=[dict(label='record_count',op='count',**({'field_id':''} if native else {'expression':''}))],
        order_by=[],limit=500)
    if native:query['offset']=0
    else:query.update(clarification='',explanation='Count every record in this source by its recorded grouping field, including null/missing groups. Source-wide context, not a symptom-specific population. Aggregate values cover the source; returned group coverage must be disclosed.')
    return query


def covers(query,requirement):
    return (query.get('base_dataset_id')==requirement['dataset_id'] and not query.get('filters') and not query.get('joins')
        and not query.get('fields') and query.get('group_by')==[requirement['field_id']]
        and any(m.get('op')=='count' and m.get('expression',m.get('field_id'))=='' for m in query.get('metrics',[])))


def bind_catalog(queries,auth,reviewed):
    """Recheck the exact authorized snapshot, never retrieve a differently ranked subset."""
    from .data_relationships import fingerprint
    from .service import ApiFailure
    current=queries.context(auth)
    if reviewed.get('context_hash')!=fingerprint(current[0]):
        raise ApiFailure('DATA_QUERY_STALE','Reviewed query metadata changed. Prepare again.',409)
    ids={d['dataset_id'] for d in reviewed['datasets']}
    actual,_=queries._catalogue(auth,current,dataset_ids=ids)
    if any(reviewed.get(k)!=actual.get(k) for k in ('datasets','relationships','confirmed_business_mappings')):
        raise ApiFailure('DATA_QUERY_STALE','Reviewed query source definitions no longer match current authority.',409)
    return deepcopy(reviewed)


def ensure_count_actions(actions,contracts,context,objective):
    """Add missing unambiguous read-only counts to a new automatic draft only."""
    from .service import ApiFailure
    from runtime.service import RuntimeFailure
    values=context['validated_context']
    # Simpsons already prepares and validates its complete exact query batch.
    if values.get('reviewed_simpsons_queries') or values.get('subway_date_filters'):return
    native='subway_query_catalog' in values
    catalog=values.get('subway_query_catalog' if native else 'data_query_catalog',{})
    requirements=grouped_counts(objective,catalog)
    cid='tool.subway_query' if native else 'tool.workflow_data_query'
    if not requirements or cid not in contracts:return
    from .action_bindings import binding_value
    known={a['action_id']:a for a in actions}
    def ancestors(action,seen=None):
        seen=set() if seen is None else seen
        for parent in action.get('depends_on',[]):
            if parent in known and parent not in seen:
                seen.add(parent);ancestors(known[parent],seen)
        return seen
    reads={a['action_id'] for a in actions if a.get('capability_id') in {'tool.subway_query','tool.workflow_data_query'}}
    public_producers=set()
    for action in actions:
        if contracts.get(action.get('capability_id'),{}).get('supported_operation')=='research.search' or action.get('capability_id') in {'tool.supplier_web_search','tool.extension_web_search'}:
            public_producers.update(ancestors(action))
    consumers=[a for a in actions if a.get('capability_id') in {'content.prepare','simpsons.assess'} and a['action_id'] not in public_producers and ancestors(a)&reads]
    for requirement in requirements:
        matched=[]
        for action in actions:
            if action.get('capability_id')!=cid or action.get('optional') or action.get('when'):continue
            bindings=[b for b in action.get('bindings',[]) if b.get('target')==['query']]
            if len(bindings)!=1 or bindings[0].get('kind') in {'output','generated','receipt'}:continue
            try:query=binding_value(bindings[0],context,{})
            except (RuntimeFailure,KeyError):continue
            if isinstance(query,dict) and covers(query,requirement):matched.append(action['action_id'])
        if matched:
            # A valid producer must still feed the report, not remain detached.
            aid=matched[0]
        else:
            aid='source_count_'+digest(requirement)[:16]
            if aid in known:raise ApiFailure('ACTION_BINDING_INVALID','Generated count action conflicts with an existing action identity.',422)
            values.setdefault('required_source_counts',{})[aid]=count_query(requirement,native=native)
            action=dict(action_id=aid,capability_id=cid,depends_on=[],bindings=[dict(kind='context',key='required_source_counts',path=[aid],target=['query'])],
                instructions='Execute the exact authorized source-wide grouped COUNT; preserve missing/null groups and report actual aggregate coverage.',
                evidence_references=[],optional=False,when=None,required_approvals=[],
                budget=dict(max_llm_calls=0,max_tool_calls=1,max_retries=0,timeout_seconds=240))
            actions.append(action);known[aid]=action
            values.setdefault('count_query_repairs',[]).append(dict(field='action_plan.actions',applied=True,
                correction='Added a source-wide grouped COUNT for an explicit Count all ... by ... request; source and grouping field resolve unambiguously in the reviewed catalogue.'))
        if not consumers:
            raise ApiFailure('ACTION_BINDING_INVALID','A requested source-wide count needs an internal-evidence report consumer.',422)
        for consumer in consumers:
            if aid not in consumer['depends_on']:consumer['depends_on'].append(aid)
            if aid not in consumer['evidence_references']:consumer['evidence_references'].append(aid)


def require_count_coverage(objective,queries,catalog,*,code='SIMPSONS_QUERY_PLAN_INVALID'):
    """Reject omitted COUNT/GROUP BY, without asserting business population meaning.

    A noun modifier can prevent deterministic query construction, but must not
    turn an explicit count into detail rows. Source authority and predicate
    correctness remain separate checks; this never builds or changes a query.
    """
    from .service import ApiFailure
    for clause in re.split(r'[.!?;\n]+',objective):
        match=re.search(r'\bcount\s+all\s+(.+?)\s+by\s+(.+?)(?=\s+as\s+|,|$)',clause,re.I)
        if not match or re.search(r'\b(?:not|no|never|avoid|without|if|unless|when|optional)\b',clause[:match.start()],re.I):continue
        source,group=match.groups();group=_name(re.sub(r'^recorded\s+','',group,flags=re.I))
        possible=[]
        for dataset in catalog.get('datasets',catalog.get('sources',[])):
            name=_name(dataset.get('name') or dataset.get('label',''))
            if not name or not _name(source).endswith(name):continue
            for field in dataset.get('fields',[]):
                if _name(field.get('name','').split('.')[-1])==group:possible.append((dataset['dataset_id'],field['field_id']))
        if not possible:continue  # Existing semantic checks own unresolved naming.
        found=any(isinstance(q,dict) and (q.get('base_dataset_id'),tuple(q.get('group_by',[]))) in {(did,(fid,)) for did,fid in possible}
                  and not q.get('fields') and any(m.get('op')=='count' and m.get('expression',m.get('field_id'))=='' for m in q.get('metrics',[])) for q in queries)
        if not found:
            raise ApiFailure(code,'An explicit count by a recorded field requires a grouped COUNT(*) query; bounded detail rows cannot fulfil that request.',422,
                details=dict(requirement='grouped_count',candidate_fields=[dict(dataset_id=did,field_id=fid) for did,fid in possible],
                    constraint='Preserve the original population, filters and relationships; these candidates identify structural count coverage only, not authority or a verified semantic mapping.'))
