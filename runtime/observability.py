"""Redacted OpenTelemetry export; no workflow/input/provider payload export."""
from datetime import datetime
from collections import OrderedDict
from threading import Lock
from contextvars import ContextVar
import hashlib

_span_identity = ContextVar("telemetry_span_identity", default=None)

def identity_number(value, size):
    return int.from_bytes(hashlib.sha256(value.encode()).digest()[:size], "big") or 1

SAFE_DETAILS = {'status', 'node_id', 'outcome', 'approval_id', 'error_code', 'correlation_id', 'trace_reference', 'executor', 'registered_id', 'registered_version', 'provider_id', 'model_id'}


class OpenTelemetryObserver:
    def __init__(self, tracer):
        self.tracer = tracer
        self.contexts = OrderedDict()
        self.lock = Lock()

    def export(self, event):
        # Only application identifiers/status are sent to the configured tracer.
        attributes = {key: event[key] for key in ('event_id', 'run_id', 'workflow_id', 'workflow_version', 'source', 'event_type')}
        attributes.update({key: value for key, value in event.get('details', {}).items()
                           if key in SAFE_DETAILS and isinstance(value, (str, int, bool))})
        details=event.get('details',{})
        # Instantaneous durable events are not execution intervals. They remain
        # in the authoritative event journal; export only measured boundaries.
        start,end=details.get('started_at'),details.get('ended_at')
        if not isinstance(start,(int,float)) or not isinstance(end,(int,float)) or end<start:
            return
        from opentelemetry.trace import set_span_in_context, Link, Status, StatusCode
        for key in ('step_id','invocation_id','parent_invocation_id','attempt','operation_id','input_ref','output_ref','duration_ms','workspace_id'):
            value=details.get(key)
            if isinstance(value,(str,int,float,bool)):attributes[key]=value
        attributes['record_type']='execution_interval'
        with self.lock:
            parent=self.contexts.get((event['run_id'],details.get('parent_invocation_id')))
            links=[Link(ctx) for iid in (details.get('upstream_invocations') or {}).values()
                   if (ctx:=self.contexts.get((event['run_id'],iid))) is not None]
        options=dict(attributes=attributes,start_time=int(start*1_000_000_000))
        if parent is not None:
            from opentelemetry.trace import NonRecordingSpan
            options['context']=set_span_in_context(NonRecordingSpan(parent))
        if links:options['links']=links
        token = None
        if getattr(self, 'stable_ids', False):
            from opentelemetry.trace import SpanContext, TraceFlags, NonRecordingSpan
            trace_id = identity_number(event['run_id'], 16)
            own_id = details.get('invocation_id') or event['run_id']
            parent_id = details.get('parent_invocation_id') or event['run_id']
            if own_id != event['run_id']:
                parent_context = SpanContext(trace_id, identity_number(parent_id, 8), False, TraceFlags(1))
                options['context'] = set_span_in_context(NonRecordingSpan(parent_context))
            token = _span_identity.set((trace_id, identity_number(own_id, 8)))
        try:
            span = self.tracer.start_span(event['event_type'], **options)
        finally:
            if token is not None:
                _span_identity.reset(token)
        if hasattr(span,'set_status'):
            span.set_status(Status(StatusCode.ERROR if details.get('error_code') else StatusCode.UNSET))
        span.end(end_time=int(end*1_000_000_000))
        if hasattr(span,'get_span_context'):
            with self.lock:
                self.contexts[(event['run_id'],details.get('invocation_id'))]=span.get_span_context()
                while len(self.contexts)>2048:self.contexts.popitem(last=False)


def otlp_observer(endpoint, headers=None):
    """Use an operator-configured OTel or Langfuse-compatible OTLP endpoint.

    The application supplies credentials as headers directly to the exporter;
    they are never span attributes or runtime storage. No global tracer changes.
    """
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExportResult
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace.id_generator import RandomIdGenerator
    class InvocationIds(RandomIdGenerator):
        def generate_trace_id(self):
            selected = _span_identity.get()
            return selected[0] if selected else super().generate_trace_id()
        def generate_span_id(self):
            selected = _span_identity.get()
            return selected[1] if selected else super().generate_span_id()
    provider = TracerProvider(id_generator=InvocationIds())
    import time
    class MeasuredExporter:
        def __init__(self):
            self.inner=OTLPSpanExporter(endpoint=endpoint,headers=headers or {},timeout=5)
            self.lock=Lock();self.health=dict(last_successful_export=None,last_error=None,exported_spans=0,failed_batches=0,buffer_limit=2048,delivery='buffered_until_exporter_confirmation')
        def export(self,spans):
            try:result=self.inner.export(spans)
            except Exception:
                result=SpanExportResult.FAILURE
            with self.lock:
                if result==SpanExportResult.SUCCESS:
                    self.health.update(last_successful_export=time.time(),last_error=None)
                    self.health['exported_spans']+=len(spans)
                else:
                    self.health['last_error']='TELEMETRY_EXPORT_FAILED';self.health['failed_batches']+=1
            if result != SpanExportResult.SUCCESS:
                import logging
                from shared.operational_logging import log_event
                log_event(logging.getLogger(__name__), 'telemetry.collector.failed', level=logging.WARNING,
                          status='degraded', error_code='TELEMETRY_EXPORT_FAILED')
            return result
        def shutdown(self):return self.inner.shutdown()
        def force_flush(self,timeout_millis=30000):return self.inner.force_flush(timeout_millis)
        def diagnostics(self):
            with self.lock:return dict(self.health)
    exporter=MeasuredExporter()
    provider.add_span_processor(BatchSpanProcessor(exporter,max_queue_size=2048,max_export_batch_size=128,
                                                    schedule_delay_millis=1000,export_timeout_millis=5000))
    observer = OpenTelemetryObserver(provider.get_tracer('agentic-ai-builder.runtime'))
    observer.stable_ids = True
    observer.provider = provider
    observer.diagnostics=exporter.diagnostics
    return observer


def configured_observer(env):
    """Optional operator configuration; exporter failures never disable execution."""
    import logging
    from shared.operational_logging import log_event
    logger = logging.getLogger(__name__)
    if env.get('OTEL_SDK_DISABLED', '').lower() == 'true':
        return None, dict(state='disabled', delivery='disabled')
    endpoint = env.get('OTEL_EXPORTER_OTLP_TRACES_ENDPOINT')
    if not endpoint and env.get('OTEL_EXPORTER_OTLP_ENDPOINT'):
        endpoint = env['OTEL_EXPORTER_OTLP_ENDPOINT'].rstrip('/') + '/v1/traces'
    if not endpoint:
        return None, dict(state='disabled', delivery='not_configured')
    try:
        from urllib.parse import urlsplit, unquote
        parsed = urlsplit(endpoint)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('Invalid collector endpoint')
        headers = {}
        for item in env.get('OTEL_EXPORTER_OTLP_HEADERS', '').split(','):
            if item.strip():
                key, value = item.split('=', 1)
                headers[key.strip()] = unquote(value.strip())
        observer = otlp_observer(endpoint, headers)
        log_event(logger, 'telemetry.initialized', status='ready')
        return observer, dict(state='ready', delivery='unconfirmed')
    except Exception as error:
        log_event(logger, 'telemetry.initialization.failed', level=logging.WARNING,
                  status='degraded', error_code='TELEMETRY_INITIALIZATION_FAILED',
                  exception_type=type(error).__name__)
        return None, dict(state='degraded', delivery='unconfirmed', last_error='TELEMETRY_INITIALIZATION_FAILED')


def shutdown_observer(observer):
    """Bounded batch flush after execution workers have stopped."""
    import logging
    from shared.operational_logging import log_event
    provider = getattr(observer, 'provider', None)
    if provider is None:
        return
    try:
        provider.force_flush(timeout_millis=5000)
        provider.shutdown()
    except Exception as error:
        log_event(logging.getLogger(__name__), 'telemetry.shutdown.failed',
                  level=logging.WARNING, status='degraded', error_code='TELEMETRY_SHUTDOWN_FAILED',
                  exception_type=type(error).__name__)
