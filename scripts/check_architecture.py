"""Fail closed on dependency regressions at the stabilized execution boundary."""
import argparse
import ast
import json
from pathlib import Path

CORE = ('runtime/service.py', 'runtime/graph.py', 'runtime/delegation.py', 'runtime/executors.py')


def violations(root):
    errors = []
    for relative in CORE:
        path = root / relative
        if not path.is_file():
            errors.append(relative + ': required execution boundary missing')
            continue
        tree = ast.parse(path.read_text(), filename=relative)
        for node in ast.walk(tree):
            modules = ([node.module or ''] if isinstance(node, ast.ImportFrom) else
                       [a.name for a in node.names] if isinstance(node, ast.Import) else [])
            for module in modules:
                if module.split('.')[0] in {'workflow_api', 'connector_extension', 'fastapi'}:
                    errors.append(f'{relative}:{node.lineno}: reverse dependency {module}')
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {'__import__', 'import_module'}:
                errors.append(f'{relative}:{node.lineno}: dynamic imports forbidden in execution core')
    for package in ('registry', 'shared'):
        for path in (root / package).glob('*.py'):
            for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
                modules = ([node.module or ''] if isinstance(node, ast.ImportFrom) else
                           [a.name for a in node.names] if isinstance(node, ast.Import) else [])
                for module in modules:
                    if module.split('.')[0] in {'workflow_api', 'connector_extension', 'fastapi'}:
                        errors.append(f'{path.relative_to(root)}:{node.lineno}: forbidden application dependency {module}')
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    errors = violations(args.root)
    print(json.dumps({'passed': not errors, 'violations': errors}, indent=2))
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
