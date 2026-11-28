"""Focused Phase 2 boundaries; all collectors/providers are isolated."""
import json
from pathlib import Path
from unittest.mock import patch

from runtime.observability import configured_observer, shutdown_observer, OpenTelemetryObserver
from scripts.check_architecture import violations, CORE
from workflow_api.delegation_policy import policy


def test_disabled_telemetry_never_initializes_exporter():
    with patch('runtime.observability.otlp_observer', side_effect=AssertionError):
        assert configured_observer({})[0] is None
        assert configured_observer({'OTEL_SDK_DISABLED':'true','OTEL_EXPORTER_OTLP_TRACES_ENDPOINT':'https://collector/v1/traces'})[0] is None


def test_exporter_initialization_failure_is_sanitized():
    with patch('runtime.observability.otlp_observer', side_effect=ValueError('private endpoint')):
        observer, health = configured_observer({'OTEL_EXPORTER_OTLP_TRACES_ENDPOINT':'https://collector/v1/traces'})
    assert observer is None and health['last_error']=='TELEMETRY_INITIALIZATION_FAILED'
    assert 'private' not in json.dumps(health)


def test_application_attaches_observer_at_normal_startup(tmp_path):
    from workflow_api.main import create_app
    observer=object()
    with patch('runtime.observability.configured_observer', return_value=(observer, {'state':'ready'})) as factory:
        app=create_app(database=tmp_path/'app.sqlite', runtime_enabled=True, start_workers=False, planning_worker_enabled=False, logging_env={})
    assert app.state.workflow_service.runtime_runner.runtime.observer is observer
    factory.assert_called_once_with({})


def test_local_otlp_delivery_measures_real_interval():
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread
    received=[]
    class Collector(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(self.rfile.read(int(self.headers['Content-Length'])))
            self.send_response(200);self.end_headers()
        def log_message(self,*args):pass
    server=HTTPServer(('127.0.0.1',0),Collector)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    observer=None
    try:
        observer,health=configured_observer({'OTEL_EXPORTER_OTLP_TRACES_ENDPOINT':f'http://127.0.0.1:{server.server_port}/v1/traces'})
        assert observer is not None and health['state']=='ready'
        observer.export(dict(event_id='evt_controlled',run_id='run_controlled',workflow_id='wf_controlled',workflow_version=1,
            source='runtime',event_type='execution.result',details=dict(started_at=100,ended_at=102.5,invocation_id='inv_controlled',parent_invocation_id='parent_controlled',correlation_id='corr_controlled',executor='tool',registered_id='controlled_tool',provider_id='controlled_provider')))
        observer.export(dict(event_id='evt_parent',run_id='run_controlled',workflow_id='wf_controlled',workflow_version=1,
            source='runtime',event_type='execution.result',details=dict(started_at=99,ended_at=103,invocation_id='parent_controlled')))
        observer.export(dict(event_id='evt_run',run_id='run_controlled',workflow_id='wf_controlled',workflow_version=1,
            source='runtime',event_type='run.completed',details=dict(started_at=98,ended_at=104)))
        assert observer.provider.force_flush(timeout_millis=5000)
        assert received and observer.diagnostics()['exported_spans']==3
        from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
        request=ExportTraceServiceRequest();request.ParseFromString(received[0])
        spans=request.resource_spans[0].scope_spans[0].spans
        span=spans[0]
        assert len({s.trace_id for s in spans})==1
        assert span.parent_span_id==spans[1].span_id
        assert spans[1].parent_span_id==spans[2].span_id
        assert span.end_time_unix_nano-span.start_time_unix_nano==2_500_000_000
        assert any(a.key=='provider_id' and a.value.string_value=='controlled_provider' for a in span.attributes)
        assert any(a.key=='registered_id' and a.value.string_value=='controlled_tool' for a in span.attributes)
        assert any(a.key=='correlation_id' and a.value.string_value=='corr_controlled' for a in span.attributes)
    finally:
        shutdown_observer(observer)
        server.shutdown();server.server_close();thread.join(timeout=2)


def test_architecture_checks_noncore_module_and_qualified_dynamic_import(tmp_path):
    import shutil
    root=Path(__file__).resolve().parents[1]
    for name in CORE:
        target=tmp_path/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,target)
    extra=tmp_path/'runtime'/'new_boundary.py'
    extra.write_text('import workflow_api.main\n')
    assert any('new_boundary.py' in error for error in violations(tmp_path))
    extra.write_text('import importlib\nvalue=importlib.import_module("workflow_api.main")\n')
    assert any('dynamic imports forbidden' in error for error in violations(tmp_path))
    extra.write_text('VALUE = 1\n')
    assert not violations(tmp_path)


def test_domain_policy_preserves_exact_inventory_and_procurement_requirements():
    schema={'properties':{'external_risks':{}}}
    child=dict(output_schema=schema,capabilities=['web_search','read_public_page'])
    workflow={'metadata':dict(inventory_report_compiler=1,procurement_required_reviews=['review_a','review_b'])}
    assert policy(workflow,dict(output_schema=schema),[child])==(True,frozenset({'review_a','review_b'}))
    assert policy({},dict(output_schema=schema),[child])==(False,frozenset())
    assert not policy(workflow,dict(output_schema=schema),[child,child])[0]
