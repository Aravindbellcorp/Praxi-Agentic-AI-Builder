"""Architecture and fail-closed gate checks on isolated source fixtures."""
from pathlib import Path
import shutil
import subprocess
import sys

from scripts.check_architecture import CORE, violations
from runtime.execution_control import InvocationCapacity, guarded_call, invocation_deadline
from runtime.service import RuntimeFailure
import pytest
import time

ROOT = Path(__file__).resolve().parents[1]


def test_execution_core_has_no_reverse_api_imports():
    assert violations(ROOT) == []


def test_deliberate_forbidden_import_rejects_release(tmp_path):
    for name in CORE:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    with (tmp_path / CORE[0]).open('a') as handle:
        handle.write('\nimport workflow_api.main\n')
    evidence = tmp_path / 'evidence'
    result = subprocess.run([sys.executable, str(ROOT / 'scripts/release_gate.py'),
        '--architecture-only', '--root', str(tmp_path), '--evidence', str(evidence)], capture_output=True)
    assert result.returncode != 0
    import json
    gate = json.loads((evidence / 'gate.json').read_text())
    assert not gate['passed'] and gate['checks'][0]['exit_code'] != 0
    # Correct the fixture; the same gate must accept it afterward.
    shutil.copy2(ROOT / CORE[0], tmp_path / CORE[0])
    result = subprocess.run([sys.executable, str(ROOT / 'scripts/release_gate.py'),
        '--architecture-only', '--root', str(tmp_path), '--evidence', str(evidence)], capture_output=True)
    assert result.returncode == 0
    assert json.loads((evidence / 'gate.json').read_text())['passed']


def test_expired_enclosing_deadline_cannot_consume_capacity():
    capacity = InvocationCapacity(1)
    marker = invocation_deadline.set(time.monotonic()-1)
    calls = []
    try:
        with pytest.raises(RuntimeFailure) as error:
            guarded_call(lambda: None, lambda: calls.append(True), timeout=10,
                         timeout_code='TEST_TIMEOUT', capacity=capacity)
    finally:
        invocation_deadline.reset(marker)
    assert error.value.code == 'TEST_TIMEOUT' and not calls
    assert capacity.diagnostics()['in_flight'] == 0


def test_activation_rejects_missing_or_stale_gate_receipt(tmp_path):
    import json
    from scripts.release_artifacts import verify_gate
    receipt=tmp_path/'gate.json'
    receipt.write_text(json.dumps(dict(profile='backend',passed=True,checks=[])))
    with pytest.raises(ValueError,match='Release rejected'):
        verify_gate(ROOT,receipt)


def test_distributable_source_excludes_generated_browser_and_npm_cache(tmp_path):
    from scripts.release_artifacts import managed
    for relative in ['frontend/src/app.ts','frontend/.npm-cache/log.txt',
                     'frontend/.browser-cache/browser.dat','frontend/.next-old/chunk.js']:
        path=tmp_path/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fixture')
    assert set(managed(tmp_path,'frontend'))=={'frontend/src/app.ts'}


def test_gate_digest_hashes_source_inside_private_release_directories(tmp_path):
    from scripts.release_gate import source_digest
    root=tmp_path/'.local'/'release';path=root/'runtime'/'example.py'
    path.parent.mkdir(parents=True);path.write_text('VALUE = 1\n')
    before=source_digest(root);path.write_text('VALUE = 2\n')
    assert source_digest(root)!=before


def test_operator_data_root_retains_procurement_containment(tmp_path):
    import os,json
    env={**os.environ,'BUILDER_PROJECT_ROOT':str(tmp_path)}
    code="""from pathlib import Path
import os
from connector_extension.procurement.store import ProcurementStore,ProcurementError,STATE_ROOT
assert STATE_ROOT == Path(os.environ['BUILDER_PROJECT_ROOT'])/'.local/connector-extension'
store=ProcurementStore(STATE_ROOT/'native-test')
try:ProcurementStore(Path(os.environ['BUILDER_PROJECT_ROOT'])/'outside')
except ProcurementError as exc:assert exc.code=='STATE_PATH_INVALID'
else:raise AssertionError('Containment guard was bypassed')
"""
    result=subprocess.run([sys.executable,'-c',code],cwd=ROOT,env=env,capture_output=True,text=True)
    assert result.returncode==0,result.stderr
