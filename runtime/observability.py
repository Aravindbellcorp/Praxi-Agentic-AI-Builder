"""Redacted OpenTelemetry export; no workflow/input/provider payload export."""
from datetime import datetime
from collections import OrderedDict
from threading import Lock

SAFE_DETAILS = {'status', 'node_id', 'outcome', 'approval_id', 'error_code', 'correlation_id', 'trace_reference'}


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
        span = self.tracer.start_span(event['event_type'], **options)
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
    provider = TracerProvider()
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
            return result
        def shutdown(self):return self.inner.shutdown()
        def force_flush(self,timeout_millis=30000):return self.inner.force_flush(timeout_millis)
        def diagnostics(self):
            with self.lock:return dict(self.health)
    exporter=MeasuredExporter()
    provider.add_span_processor(BatchSpanProcessor(exporter,max_queue_size=2048,max_export_batch_size=128))
    observer = OpenTelemetryObserver(provider.get_tracer('agentic-ai-builder.runtime'))
    observer.provider = provider
    observer.diagnostics=exporter.diagnostics
    return observer
