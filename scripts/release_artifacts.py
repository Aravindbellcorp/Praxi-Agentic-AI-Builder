"""Reproduce source variants from an exact Git revision and verify critical gates."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile

BACKEND_DIRS = ('runtime', 'workflow_api', 'planner', 'registry', 'shared', 'connector_extension', 'ontology', 'tests', 'scripts')
EXTENSIONS = {'.py', '.json', '.ttl', '.nt', '.rdf', '.txt', '.yaml', '.yml', '.csv', '.sql'}


def managed(root, kind='backend'):
    files = {}
    directories = ('frontend',) if kind == 'frontend' else BACKEND_DIRS
    for directory in directories:
        candidates=[]
        excluded={'.local','__pycache__','.pytest_cache','node_modules','.next','.npm-cache','.browser-cache','.cache','coverage','test-results','playwright-report'}
        for parent, directories, names in os.walk(root / directory, followlinks=False):
            directories[:]=sorted(d for d in directories if d not in excluded and not d.startswith('.next-') and not (Path(parent)/d).is_symlink())
            candidates.extend(Path(parent)/name for name in sorted(names))
        for path in candidates:
            relative = path.relative_to(root)
            if not path.is_file() or path.is_symlink() or set(relative.parts) & {'.local', '__pycache__', '.pytest_cache', 'node_modules', '.next', '.npm-cache', '.browser-cache', '.cache', 'coverage', 'test-results', 'playwright-report'}:
                continue
            if kind == 'frontend':
                if path.name.startswith('.env') or path.suffix == '.tsbuildinfo':
                    continue
            elif path.suffix not in EXTENSIONS or relative.as_posix() == 'runtime/release.json':
                continue
            files[relative.as_posix()] = path
    if kind == 'backend':
        for path in [*root.glob('requirements*.txt'), root / 'conftest.py']:
            if path.is_file(): files[path.name] = path
        for name in ('package.json', 'package-lock.json'):
            path = root / 'frontend' / name
            if path.is_file(): files['frontend/' + name] = path
    return files


def hashes(root, kind='backend'):
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in managed(root, kind).items()}


def verify_gate(root, receipt, expected_variant=None):
    from scripts.release_gate import source_digest
    gate = json.loads(receipt.read_text())
    checks = {item['name']: item['exit_code'] for item in gate.get('checks', [])}
    if expected_variant is not None and gate.get('variant') != expected_variant:
        raise ValueError('Release rejected: gate receipt belongs to a different source variant')
    required = {'architecture', 'contracts', 'dependencies', 'lock', 'backend', 'postgres'}
    if (gate.get('profile') != 'backend' or not gate.get('passed') or
            not required <= checks.keys() or any(checks[name] != 0 for name in required) or
            gate.get('source_digest') != source_digest(root)):
        raise ValueError('Release rejected: missing, failed or stale mandatory gate receipt')
    return hashlib.sha256(receipt.read_bytes()).hexdigest()


def export_revision(repository, revision, destination):
    archive = subprocess.check_output(['git', 'archive', '--format=tar', revision], cwd=repository)
    destination.mkdir(parents=True, exist_ok=False)
    with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
        bundle.extractall(destination, filter='data')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--revision', required=True)
    parser.add_argument('--variant', required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--gate', type=Path)
    args = parser.parse_args()
    revision = subprocess.check_output(['git', 'rev-parse', '--verify', args.revision + '^{commit}'], cwd=args.repository, text=True).strip()
    index = json.loads(subprocess.check_output(['git', 'show', revision + ':deployment/variants/index.json'], cwd=args.repository))
    entry = index['variants'][args.variant]
    export_revision(args.repository, revision, args.destination)
    patch = args.destination / entry['patch']
    if hashlib.sha256(patch.read_bytes()).hexdigest() != entry['patch_sha256']:
        raise ValueError('Source variant patch integrity failed')
    if patch.stat().st_size:
        subprocess.run(['git', 'apply', '--check', str(patch)], cwd=args.destination, check=True)
        subprocess.run(['git', 'apply', str(patch)], cwd=args.destination, check=True)
    actual = hashes(args.destination, entry['kind'])
    if actual != entry['files']:
        raise ValueError('Reproduced source does not match reviewed variant manifest')
    receipt = verify_gate(args.destination, args.gate, args.variant) if args.gate else None
    print(json.dumps(dict(revision=revision, variant=args.variant, source_verified=True, gate_sha256=receipt)))


if __name__ == '__main__':
    main()
