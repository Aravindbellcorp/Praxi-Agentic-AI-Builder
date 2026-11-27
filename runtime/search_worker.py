"""Disposable public search. Only bounded results and sanitized timing leave this worker."""
import contextlib
import json
import sys
import time


def rss_search(request):
    """Fixed public HTTPS RSS endpoint, bounded independently of HTML/SDK parsers."""
    import httpx
    import xml.etree.ElementTree as ET
    from html import unescape
    import re
    timeout=max(.1,min(15,request['timeout']))
    with httpx.Client(timeout=timeout,follow_redirects=False) as client:
        with client.stream('GET','https://www.bing.com/search',
                params={'q':request['query'],'format':'rss'},
                headers={'User-Agent':'MESH-Public-Research/1.0','Accept':'application/rss+xml, application/xml'}) as response:
            if response.status_code==429:return dict(outcome='rate_limited')
            if response.status_code in (401,403):return dict(outcome='blocked')
            if response.status_code!=200:return dict(outcome='backend_error')
            chunks=[];size=0
            for chunk in response.iter_bytes():
                size+=len(chunk)
                if size>1048576:return dict(outcome='backend_error')
                chunks.append(chunk)
    content=b''.join(chunks)
    if b'<!DOCTYPE' in content.upper() or b'<!ENTITY' in content.upper():return dict(outcome='backend_error')
    root=ET.fromstring(content)
    rows=[]
    for item in root.findall('./channel/item'):
        title=item.findtext('title') or '';url=item.findtext('link') or ''
        snippet=unescape(re.sub('<[^>]*>',' ',item.findtext('description') or ''))
        if not url:continue
        rows.append(dict(title=title[:500],href=url[:2000],body=' '.join(snippet.split())[:3000]))
        if len(rows)>=request['max_results']:break
    return dict(rows=rows) if rows else dict(outcome='no_results')


def search_request(request):
    started=time.monotonic();provider_started=started
    try:
        with contextlib.redirect_stdout(sys.stderr):
            if request['backend']=='bing_rss':
                provider_started=time.monotonic();result=rss_search(request)
            else:
                from ddgs import DDGS
                from ddgs.engines import ENGINES
                backend=request['backend']
                if backend not in ENGINES['text']:return dict(outcome='backend_unavailable')
                with DDGS(timeout=request['timeout']) as search:
                    provider_started=time.monotonic()
                    rows=list(search.text(request['query'],region=request['region'],max_results=request['max_results'],backend=backend))
                result=dict(rows=rows) if rows else dict(outcome='no_results')
    except ModuleNotFoundError:
        result=dict(outcome='dependency_unavailable')
    except Exception as error:
        name=type(error).__name__.lower()
        # Inspect only known markers; never return exception text, URLs or bodies.
        message=str(error).lower()
        result=dict(outcome='rate_limited' if 'ratelimit' in name or '429' in message else
            'timeout' if 'timeout' in name else 'blocked' if any(s in message for s in ('403','captcha','challenge')) else
            'no_results' if 'no results found' in message else 'backend_error')
    result['worker']=dict(startup_seconds=round(max(0,provider_started-started),3),provider_seconds=round(max(0,time.monotonic()-provider_started),3))
    return result


if __name__=='__main__':
    sys.stdout.write(json.dumps(search_request(json.loads(sys.stdin.read()))))
