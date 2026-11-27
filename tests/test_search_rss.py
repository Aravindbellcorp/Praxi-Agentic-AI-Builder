import json
from types import SimpleNamespace
import pytest
import httpx
from runtime.search_worker import rss_search
from runtime.search_diagnostics import safe_attempts


class Response:
 def __init__(self,content,status=200):self.content,self.status_code=content,status
 def __enter__(self):return self
 def __exit__(self,*a):pass
 def iter_bytes(self):yield self.content


def run(monkeypatch,content,status=200):
 class Client:
  def __init__(self,**kw):assert kw['follow_redirects'] is False
  def __enter__(self):return self
  def __exit__(self,*a):pass
  def stream(self,method,url,**kw):
   assert method=='GET' and url=='https://www.bing.com/search'
   return Response(content,status)
 monkeypatch.setattr(httpx,'Client',Client)
 return rss_search(dict(query='public guidance',timeout=3,max_results=1))


def test_rss_returns_only_actual_bounded_items(monkeypatch):
 data=b'<rss><channel><item><title>Public guide</title><link>https://example.org/guide</link><description>Real &amp; cited</description></item><item><link>https://example.org/other</link></item></channel></rss>'
 result=run(monkeypatch,data)
 assert result['rows']==[{'title':'Public guide','href':'https://example.org/guide','body':'Real & cited'}]


@pytest.mark.parametrize('status,outcome',[(429,'rate_limited'),(403,'blocked'),(302,'backend_error'),(500,'backend_error')])
def test_rejections_are_not_empty_success(monkeypatch,status,outcome):
 assert run(monkeypatch,b'private response body',status)=={'outcome':outcome}


@pytest.mark.parametrize('content',[b'x'*1048577,b'<!DOCTYPE rss><rss/>',b'<!ENTITY x "bad"><rss/>'])
def test_oversized_or_entity_content_is_rejected(monkeypatch,content):
 assert run(monkeypatch,content)=={'outcome':'backend_error'}


def test_empty_feed_is_explicit(monkeypatch):
 assert run(monkeypatch,b'<rss><channel/></rss>')=={'outcome':'no_results'}


def test_sanitized_history_preserves_current_backends_without_payloads():
 values=[dict(backend=b,round=1,outcome='timeout',elapsed_seconds=1,provider_seconds=.2,query='PRIVATE',body='PRIVATE') for b in ['bing_rss','yahoo','brave']]
 result=safe_attempts(values)
 assert [i['backend'] for i in result]==['bing_rss','yahoo','brave']
 assert 'PRIVATE' not in json.dumps(result)
 values[0]['elapsed_seconds']=float('nan');assert len(safe_attempts(values))==2
