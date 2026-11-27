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




def backend_search(inputs, backend, deadline, diagnostic):
    """Kill and reap a stalled SDK before trying another backend."""
    import json, os, subprocess, sys
    from pathlib import Path
    from runtime.execution_control import check_execution
    check_execution()
    if diagnostic.stopped.is_set():
        raise RuntimeFailure('EXECUTION_STOPPED', 'Public search was stopped.')
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise RuntimeFailure('SEARCH_BACKEND_TIMEOUT', 'Search attempt deadline expired.', 503)
    request = dict(inputs, backend=backend, timeout=max(.1, remaining - .25))
    env = {k:v for k,v in os.environ.items() if k in {
        'PATH','LANG','LC_ALL','SSL_CERT_FILE','SSL_CERT_DIR','HTTP_PROXY','HTTPS_PROXY','NO_PROXY',
        'http_proxy','https_proxy','no_proxy'}}
    process = None
    try:
        # Registration and cancellation are atomic: no process can escape stop().
        with diagnostic.lock:
            if diagnostic.stopped.is_set() or time.monotonic() >= deadline:
                raise RuntimeFailure('SEARCH_BACKEND_TIMEOUT', 'Search attempt deadline expired.', 503)
            process = subprocess.Popen([sys.executable, str(Path(__file__).with_name('search_worker.py'))],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, env=env)
            diagnostic.process = process
        payload = json.dumps(request)
        while True:
            remaining = deadline - time.monotonic()
            if diagnostic.stopped.is_set():
                raise RuntimeFailure('EXECUTION_STOPPED', 'Public search was stopped.')
            if remaining <= 0:
                raise RuntimeFailure('SEARCH_BACKEND_TIMEOUT', 'Search attempt deadline expired.', 503)
            try:
                output, _ = process.communicate(input=payload, timeout=min(.1, remaining))
                break
            except subprocess.TimeoutExpired:
                payload = None
                # The outer runtime guard checks current authority continuously.
                # Do not compile/revalidate the same workflow concurrently in
                # both threads on every poll. Standalone calls retain checks.
                if not diagnostic.supervised:check_execution()
        received_at = time.monotonic()
        if received_at >= deadline:
            raise RuntimeFailure('SEARCH_BACKEND_TIMEOUT', 'Search attempt deadline expired.', 503)
        check_execution()  # Fresh authority before accepting a provider result.
        if diagnostic.stopped.is_set():
            raise RuntimeFailure('EXECUTION_STOPPED', 'Public search was stopped.')
        if process.returncode != 0:
            return dict(outcome='backend_error')
        result = json.loads(output)
        if not isinstance(result, dict):
            return dict(outcome='backend_error')
        # Parent-observed arrival, never a timestamp supplied by a provider.
        result['_received_at'] = received_at
        return result
    finally:
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=1)
            for stream in (process.stdin, process.stdout):
                if stream is not None:stream.close()
        with diagnostic.lock:
            diagnostic.process = None


# Explicit engines avoid DDGS auto fanout and disabled aliases falling back to auto.
SEARCH_BACKENDS = ('bing_rss', 'yahoo', 'brave')


class SupplierSearchConnector(Connector):
    planning_input_defaults = {'region': 'in-en', 'max_results': 5}
    search_lock = threading.Lock()
    next_search = 0.0

    def __init__(self, tool):super().__init__(tool, None)

    def adapter_readiness(self):
        """Check local installation only; discovery must never perform a search."""
        from importlib.util import find_spec
        required = ('ddgs', 'primp', 'lxml') if self.definition['tool_id'] == SEARCH['tool_id'] else ()
        ready = all(find_spec(name) is not None for name in required)
        return dict(ready=ready, error_code=None if ready else 'SEARCH_DEPENDENCY_UNAVAILABLE')

    def execute(self, grant, inputs, effect_id, deadline):
        health = self.adapter_readiness()
        if not health['ready']:
            raise RuntimeFailure(health['error_code'], 'Public search runtime dependencies are unavailable. Install the locked public-research profile before retrying.', 503)
        if self.definition['tool_id'] == PAGE['tool_id']:
            return fetch_public_page(inputs['url'], deadline-time.monotonic())
        from runtime.execution_control import check_execution, invocation_deadline
        from runtime.search_diagnostics import current_search, SearchDiagnostic
        diagnostic = current_search.get() or SearchDiagnostic()
        enclosing = invocation_deadline.get()
        deadline = min(deadline, enclosing) if enclosing is not None else deadline
        # Preserve the Registry cap; retain time for cleanup and durable reporting.
        deadline -= 3
        logger = logging.getLogger(__name__)
        diagnostic.update(final_reason='searching')
        backends = SEARCH_BACKENDS
        try:
            for index, backend in enumerate(backends):
                started = time.monotonic()
                remaining = deadline-started
                if remaining < .5:break
                # Equal shares ensure a stalled primary leaves time for fallback.
                attempt_deadline = min(deadline, started + remaining/(len(backends)-index))
                detail = dict(backend=backend, round=1, outcome='started', elapsed_seconds=0,
                    remaining_seconds=round(max(0, remaining),3), timeout_boundary=None,
                    fallback=index > 0)
                detail['_started']=started
                diagnostic.append(detail)
                locked = False
                try:
                    if time.monotonic() >= attempt_deadline:
                        raise RuntimeFailure('SEARCH_BACKEND_TIMEOUT', 'Search attempt deadline expired.',503)
                    locked = self.search_lock.acquire(timeout=max(0,min(.5,attempt_deadline-time.monotonic())))
                    if not locked:
                        detail['outcome']='busy'
                        continue
                    pause = min(max(0,type(self).next_search-time.monotonic()),max(0,attempt_deadline-time.monotonic()))
                    while pause > 0:
                        time.sleep(min(.1,pause))
                        if diagnostic.stopped.is_set():
                            raise RuntimeFailure('EXECUTION_STOPPED','Public search was stopped.')
                        if not diagnostic.supervised:check_execution()
                        pause=min(max(0,type(self).next_search-time.monotonic()),max(0,attempt_deadline-time.monotonic()))
                    if diagnostic.stopped.is_set():
                        raise RuntimeFailure('EXECUTION_STOPPED','Public search was stopped.')
                    if time.monotonic() >= attempt_deadline:
                        raise RuntimeFailure('SEARCH_BACKEND_TIMEOUT','Search attempt deadline expired.',503)
                    type(self).next_search = time.monotonic()+1
                    response = backend_search(inputs, backend, attempt_deadline, diagnostic)
                    check_execution()
                    # Provider time is bounded at arrival. Runtime verification
                    # still consumes the enclosing invocation/run deadline.
                    if response.get('_received_at', time.monotonic()) >= attempt_deadline:
                        raise RuntimeFailure('SEARCH_BACKEND_TIMEOUT','Search attempt deadline expired.',503)
                    if response.get('outcome') == 'dependency_unavailable':
                        detail['outcome'] = 'dependency_unavailable'
                        raise RuntimeFailure('SEARCH_DEPENDENCY_UNAVAILABLE', 'Public search runtime dependencies are unavailable. Install the locked public-research profile before retrying.', 503)
                    worker=response.get('worker',{})
                    for key in ('startup_seconds','provider_seconds'):
                        value=worker.get(key)
                        if type(value) in (int,float) and 0<=value<=120:detail[key]=round(value,3)
                    results=[];seen=set()
                    from urllib.parse import urlsplit
                    for row in response.get('rows',[]):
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
                        detail['outcome']='success'
                        diagnostic.update(final_reason='success')
                        return {'results':results}
                    detail['outcome']=response.get('outcome') if response.get('outcome') in {'timeout','rate_limited','backend_error','backend_unavailable','blocked','no_results'} else 'no_usable_results'
                    if detail['outcome']=='timeout':detail['timeout_boundary']='provider'
                except RuntimeFailure as error:
                    if error.code not in {'SEARCH_BACKEND_TIMEOUT','SEARCH_BUSY'}:
                        if error.code != 'SEARCH_DEPENDENCY_UNAVAILABLE':
                            detail['outcome']='cancelled' if error.code=='EXECUTION_STOPPED' else 'denied'
                        diagnostic.update(final_reason=error.code)
                        raise
                    detail['outcome']='busy' if error.code=='SEARCH_BUSY' else 'timeout'
                    detail['timeout_boundary']='attempt' if error.code=='SEARCH_BACKEND_TIMEOUT' else None
                except Exception:
                    detail['outcome']='backend_error'
                finally:
                    if locked:self.search_lock.release()
                    detail.update(elapsed_seconds=round(max(0,time.monotonic()-started),3),
                        remaining_seconds=round(max(0,deadline-time.monotonic()),3))
                    detail.pop('_started',None)
                    logger.warning('public_search_attempt %s',detail)
            diagnostic.update(final_reason='deadline_exhausted' if time.monotonic()>=deadline else 'backends_exhausted')
            failure=RuntimeFailure('SEARCH_UNAVAILABLE',
                'Public search returned no usable results within its deadline. Completed internal work is preserved; bounded read recovery requires remaining approved retry, call and time budgets.',503)
            failure.provider_diagnostic=diagnostic.snapshot()
            raise failure
        finally:
            diagnostic.stop()
