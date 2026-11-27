"""Keyless search and bounded public HTTPS page reading; no business defaults."""
import hashlib
import logging
import http.client
import ipaddress
import re
import socket
import ssl
import time
import threading
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin
from connector_extension.catalog import definition, obj, string
from connector_extension.common import Connector, denied
from runtime.service import RuntimeFailure


def public_url(url):
    try:
        p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443):raise ValueError()
        addresses=socket.getaddrinfo(p.hostname,443,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):raise ValueError()
        return p,addresses[0][4][0]
    except (ValueError,OSError):denied('PUBLIC_PAGE_REQUIRED','Only public HTTPS websites can be inspected.',400)


class Text(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.hidden=0;self.contacts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript'):self.hidden+=1
        if tag=='a':
            href=dict(attrs).get('href','')
            if href.startswith('mailto:'):self.parts.append(href[7:].split('?')[0])
            elif any(word in href.lower() for word in ('contact','enquir','about')):self.contacts.append(href)
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript'):self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)


def fetch_public_page(url,timeout):
    deadline=time.monotonic()+min(timeout,30);current=url
    for hop in range(4):
        remaining=deadline-time.monotonic()
        if remaining<=0:denied('PAGE_TIMEOUT','Public page reading timed out.',504)
        parsed,ip=public_url(current)
        connection=http.client.HTTPSConnection(parsed.hostname,timeout=min(remaining,10),context=ssl.create_default_context())
        # Pin every checked redirect address, preserving hostname certificate checks.
        def connect():
            sock=socket.create_connection((ip,443),timeout=min(remaining,10))
            connection.sock=connection._context.wrap_socket(sock,server_hostname=parsed.hostname)
        connection.connect=connect
        try:
            connection.request('GET',(parsed.path or '/')+('?' + parsed.query if parsed.query else ''),
                               headers={'User-Agent':'MESH-Supplier-Research/1.0','Accept':'text/html,text/plain','Accept-Encoding':'identity'})
            response=connection.getresponse()
            if response.status in (301,302,303,307,308):
                location=response.getheader('Location')
                if not location or hop==3:denied('PAGE_REDIRECT_LIMIT','Website has an invalid or excessive redirect chain.',502)
                current=urljoin(current,location);continue
            if response.status!=200:
                denied('PAGE_HTTP_'+str(response.status),'Website rejected the public page request.',502)
            mime=response.getheader('Content-Type','').lower()
            if not any(v in mime for v in ('text/html','text/plain')):denied('PAGE_TYPE_UNSUPPORTED','Only HTML and plain text pages are supported.',400)
            content=response.read(2097153)
            if len(content)>2097152:denied('PAGE_TOO_LARGE','Website exceeds the two-MiB page bound.',502)
            decoded=content.decode('utf-8',errors='replace');contacts=[]
            if 'text/html' in mime:
                parser=Text();parser.feed(decoded);decoded=' '.join(parser.parts)
                for href in parser.contacts:
                    contact=urljoin(current,href)
                    if urlsplit(contact).scheme=='https' and urlsplit(contact).hostname==urlsplit(current).hostname and contact not in contacts:
                        contacts.append(contact)
            text=re.sub(r'\s+',' ',decoded).strip()
            # Preserve footer contacts when long navigation/product markup precedes them.
            emails=sorted(set(re.findall(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',text)))[:20]
            excerpt=text if len(text)<=24000 else text[:18000]+' [middle omitted] '+text[-5900:]
            return {'url':current,'text':excerpt,'content_sha256':hashlib.sha256(excerpt.encode()).hexdigest(),
                    'emails':emails,'contact_urls':contacts[:2],'truncated':len(text)>24000}
        except RuntimeFailure:
            raise
        except (OSError, http.client.HTTPException):
            denied('PAGE_UNAVAILABLE','The public website could not be reached; other sources can be inspected.',502)
        finally:connection.close()


SEARCH=definition('supplier_web_search','ddgs','web_search','Search public supplier websites without an API key.',
    obj({'query':string(500),'region':string(20),'max_results':{'type':'integer','minimum':1,'maximum':5}},['query','region','max_results']),
    obj({'results':{'type':'array','maxItems':5,'items':obj({'title':string(500),'url':string(2000),
         'snippet':{'type':'string','maxLength':3000}},['title','url','snippet'])}},['results']),[],'data.read')
PAGE=definition('supplier_read_page','ddgs','read_public_page','Read bounded public HTTPS text and published emails.',
    obj({'url':string(2000)},['url']),
    obj({'url':string(2000),'text':{'type':'string','maxLength':24000},'content_sha256':string(64),
         'emails':{'type':'array','maxItems':20,'items':string(254)},
         'contact_urls':{'type':'array','maxItems':2,'items':string(2000)},'truncated':{'type':'boolean'}},['url','text','content_sha256','emails']),[],'data.read')
for tool in (SEARCH,PAGE):tool['authentication']={'mode':'none','credential_reference_required':False,'scopes':[]}


# Explicit engines avoid DDGS auto fanout and disabled aliases falling back to auto.
SEARCH_BACKENDS = ('yahoo', 'brave', 'duckduckgo')


class SupplierSearchConnector(Connector):
    planning_input_defaults = {'region': 'in-en', 'max_results': 5}
    search_lock=threading.Lock()
    next_search=0.0
    def __init__(self,tool):super().__init__(tool,None)
    def execute(self,grant,inputs,effect_id,deadline):
        if self.definition['tool_id']==PAGE['tool_id']:
            return fetch_public_page(inputs['url'],deadline-time.monotonic())
        from ddgs import DDGS
        from ddgs.engines import ENGINES
        from runtime.execution_control import check_execution, guarded_call, reserve_retry
        # The accepted connector/Registry timeout and enclosing run remain bounds.
        # Leave time to persist SEARCH_UNAVAILABLE rather than racing TOOL_TIMEOUT.
        deadline -= 1
        attempts=[]
        logger=logging.getLogger(__name__)
        for round_number in range(2):
            check_execution()
            if deadline-time.monotonic()<2:break
            if round_number:
                reserve_retry()  # Respect explicitly configured retry allowances.
                until=min(deadline-1,time.monotonic()+1)
                while time.monotonic()<until:
                    check_execution();time.sleep(max(0,min(.1,until-time.monotonic())))
            for backend in SEARCH_BACKENDS:
                check_execution()
                remaining=deadline-time.monotonic()
                if remaining<2:break
                started=time.monotonic()
                timeout=min(18,remaining)
                outcome='backend_error'
                try:
                    def attempt(backend=backend,timeout=timeout):
                        if backend not in ENGINES['text']:
                            denied('SEARCH_BACKEND_UNAVAILABLE', 'The explicit search backend is unavailable.', 503)
                        # A timed-out SDK keeps its lock until it really finishes;
                        # never accumulate overlapping requests to a stuck backend.
                        if not self.search_lock.acquire(timeout=max(.01,min(2,deadline-time.monotonic()))):
                            denied('SEARCH_BUSY','A public search is still finishing.',503)
                        try:
                            pause=min(max(0,self.next_search-time.monotonic()),max(0,deadline-time.monotonic()))
                            if pause:time.sleep(pause)
                            remaining=deadline-time.monotonic()
                            if remaining<1:denied('SEARCH_BACKEND_TIMEOUT','Search budget exhausted.',503)
                            type(self).next_search=time.monotonic()+1
                            with DDGS(timeout=max(.1,min(15,timeout-1,remaining))) as search:
                                return list(search.text(inputs['query'],region=inputs['region'],max_results=inputs['max_results'],backend=backend))
                        finally:self.search_lock.release()
                    raw=guarded_call(lambda:None,attempt,timeout=timeout,timeout_code='SEARCH_BACKEND_TIMEOUT')
                    check_execution()
                    results=[];seen=set()
                    from urllib.parse import urlsplit
                    for row in raw:
                        if not isinstance(row,dict):continue
                        url=row.get('href') or row.get('url') or ''
                        if not isinstance(url,str) or len(url)>2000 or url in seen:continue
                        try:
                            parsed=urlsplit(url)
                            if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None,443):continue
                        except ValueError:continue
                        seen.add(url)
                        title=row.get('title');snippet=row.get('body') or row.get('snippet') or ''
                        results.append(dict(title=(title if isinstance(title,str) and title else 'Untitled')[:500],url=url,
                            snippet=(snippet if isinstance(snippet,str) else '')[:3000]))
                        if len(results)>=inputs['max_results']:break
                    if results:
                        logger.info('public_search_attempt backend=%s round=%s outcome=success',backend,round_number+1)
                        return {'results':results}
                    outcome='no_usable_results'
                except RuntimeFailure as error:
                    if error.code not in {'SEARCH_BACKEND_TIMEOUT','SEARCH_BUSY','SEARCH_BACKEND_UNAVAILABLE'}:raise
                    outcome={'SEARCH_BUSY':'busy','SEARCH_BACKEND_TIMEOUT':'timeout','SEARCH_BACKEND_UNAVAILABLE':'backend_unavailable'}[error.code]
                except Exception as error:
                    name=type(error).__name__.lower()
                    outcome='rate_limited' if 'ratelimit' in name else 'timeout' if 'timeout' in name else 'backend_error'
                detail=dict(backend=backend,round=round_number+1,outcome=outcome,elapsed_seconds=round(time.monotonic()-started,3))
                attempts.append(detail)
                # Never log query text, URLs, exception messages or internal data.
                logger.warning('public_search_attempt %s',detail)
        failure=RuntimeFailure('SEARCH_UNAVAILABLE','Public search backends returned no usable results within the accepted search budget. Completed internal work is preserved; retry the search through recovery.',503)
        failure.provider_diagnostic=dict(kind='public_search',attempts=attempts)
        raise failure
