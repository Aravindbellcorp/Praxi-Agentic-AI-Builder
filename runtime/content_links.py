"""Exact source-link rendering for unapproved generated narrative only."""
from copy import deepcopy
import html
import re

TOKEN=re.compile(r'\{\{PRAXI_SOURCE_URL_([0-9]{3})\}\}')
URL=re.compile(r'https?://[^\s<>"\']+')

def urls(value, field=None):
    if isinstance(value,str):
        # Native URL fields preserve punctuation and query strings exactly.
        if field in {'url','href','artifact_url'} and re.fullmatch(URL,value):return {value}
        result=set()
        for found in URL.findall(html.unescape(value)):
            while True:
                previous=found
                found=found.rstrip('.,;:!')
                for close,opening in ((')', '('),(']', '[')):
                    while found.endswith(close) and found.count(close)>found.count(opening):found=found[:-1]
                if found==previous:break
            result.add(found)
        return result
    if isinstance(value,dict):return set().union(*(urls(v,k) for k,v in value.items())) if value else set()
    if isinstance(value,list):return set().union(*(urls(v,field) for v in value)) if value else set()
    return set()

def supply(inputs):
    # Existing resolved data and artifact bindings are the authority. Never
    # collect URLs from generated output or expand this list during correction.
    known=urls(inputs.get('data',{}))
    if inputs.get('artifact_url'):known |= urls({'artifact_url':inputs['artifact_url']})
    known=sorted(known)
    if not known:return
    refs=[dict(token='{{PRAXI_SOURCE_URL_%03d}}'%(i+1),url=url) for i,url in enumerate(known[:64])]
    data=inputs.get('data')
    inputs['data']={**data,'source_link_references':refs} if isinstance(data,dict) else dict(primary=data,source_link_references=refs)
    inputs['instructions']+=' Source links: use the exact token from data.source_link_references in narrative text wherever its URL is needed. The server replaces tokens with the exact supplied URL before validation and approval. Do not invent, shorten or retype links. Keep requested public links in the review description; distinguish search snippets from retrieved page text.'

def render(output, inputs):
    data=inputs.get('data',{})
    refs=data.get('source_link_references',[]) if isinstance(data,dict) else []
    # The list must agree with URLs independently present in the original data;
    # its own URL values cannot authorize a new link.
    original=deepcopy(data)
    if isinstance(original,dict):original.pop('source_link_references',None)
    allowed=urls(original) | (urls({'artifact_url':inputs['artifact_url']}) if inputs.get('artifact_url') else set())
    mapping={r['token']:r['url'] for r in refs if isinstance(r,dict) and r.get('url') in allowed and isinstance(r.get('token'),str)}
    def walk(value):
        if isinstance(value,str):return TOKEN.sub(lambda m:mapping.get(m.group(),m.group()),value)
        if isinstance(value,list):return [walk(v) for v in value]
        if isinstance(value,dict):return {k:walk(v) for k,v in value.items()}
        return value
    for key in ('summary','body','description','subject','title','findings','tabs','assumptions'):
        if key in output:output[key]=walk(output[key])
    return not TOKEN.search(str(output))
