"""Invocation-local public-search metadata; never contains queries or provider bodies."""
from contextvars import ContextVar
from threading import Lock, Event
from copy import deepcopy
from subprocess import TimeoutExpired
import time

current_search = ContextVar('public_search_diagnostics', default=None)

class SearchDiagnostic:
    def __init__(self, *, supervised=False):
        # Only the owning runtime sets this after installing its cancellation
        # hook. Standalone callers still check authority during every wait.
        self.supervised = supervised
        self.lock = Lock()
        self.stopped = Event()
        self.process = None
        self.data = dict(kind='public_search', attempts=[], final_reason='not_started')

    def update(self, **values):
        with self.lock:
            self.data.update(values)

    def append(self, value):
        with self.lock:
            self.data['attempts'].append(value)

    def snapshot(self):
        with self.lock:
            result = deepcopy(self.data)
            for item in result['attempts']:
                started=item.pop('_started',None)
                if item.get('outcome')=='started' and started is not None:
                    item['elapsed_seconds']=round(max(0,time.monotonic()-started),3)
                    if result.get('timeout_boundary')=='connector':
                        item.update(outcome='timeout',timeout_boundary='connector')
            return result

    def stop(self):
        self.stopped.set()
        with self.lock:
            process = self.process
        if process is not None:
            try:
                process.kill()
                process.wait(timeout=1)
            except (OSError, TimeoutExpired):
                pass


def safe_attempts(values):
    """Only known provider identities, outcomes and bounded scalar timings persist."""
    import math
    allowed_backends={'auto','bing','duckduckgo','bing_rss','yahoo','brave'}
    outcomes={'busy','timeout','backend_error','rate_limited','no_usable_results','backend_unavailable','blocked','no_results','success'}
    result=[]
    for item in values[:6] if isinstance(values,list) else []:
        if not isinstance(item,dict) or item.get('backend') not in allowed_backends or item.get('round') not in (1,2) or item.get('outcome') not in outcomes:continue
        def seconds(value):return type(value) in (int,float) and math.isfinite(value) and 0<=value<=300
        if not seconds(item.get('elapsed_seconds')):continue
        entry={k:item[k] for k in ('backend','round','outcome','elapsed_seconds')}
        for key in ('remaining_seconds','startup_seconds','provider_seconds'):
            if seconds(item.get(key)):entry[key]=item[key]
        if type(item.get('fallback')) is bool:entry['fallback']=item['fallback']
        if item.get('timeout_boundary') in (None,'attempt','provider','connector'):entry['timeout_boundary']=item.get('timeout_boundary')
        result.append(entry)
    return result
