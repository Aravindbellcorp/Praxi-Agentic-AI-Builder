"""Fail closed on dependency regressions at the stabilized execution boundary."""
import argparse
import ast
import json
from pathlib import Path

CORE = ('runtime/service.py', 'runtime/graph.py', 'runtime/delegation.py', 'runtime/executors.py')

# Saved Python import paths used by existing integrations. Each facade may only
# resolve its one application-owned implementation; no dispatch lives here.
# Removal condition: downstream consumers migrate to workflow_api imports.
COMPATIBILITY = {
    'runtime/action_plans.py': 'workflow_api.execution_actions',
    'runtime/aggregate_math.py': 'workflow_api.aggregate_math',
    'runtime/capability_composition.py': 'workflow_api.composition_execution',
    'runtime/crew.py': 'workflow_api.agent_models',
    'runtime/subway_percentages.py': 'workflow_api.subway_percentages',
    'runtime/subway_query_model.py': 'workflow_api.subway_query_model',
}
# Existing public-search adapter uses connector base/schema definitions only.
# Removal condition: move adapter and its patched legacy imports together.
ADAPTER_IMPORTS = {('runtime/supplier_search.py', 'connector_extension.catalog'),
                   ('runtime/supplier_search.py', 'connector_extension.common')}


def violations(root):
    errors = []
    for relative in CORE:
        if not (root / relative).is_file():
            errors.append(relative + ': required execution boundary missing')
    for path in sorted((root / 'runtime').rglob('*.py')):
        relative = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(), filename=relative)
        allowed = COMPATIBILITY.get(relative)
        for node in ast.walk(tree):
            modules = ([node.module or ''] if isinstance(node, ast.ImportFrom) else
                       [a.name for a in node.names] if isinstance(node, ast.Import) else [])
            for module in modules:
                if module.split('.')[0] in {'workflow_api', 'connector_extension', 'fastapi'}:
                    if (relative, module) not in ADAPTER_IMPORTS:
                        errors.append(f'{relative}:{node.lineno}: reverse dependency {module}')
            if isinstance(node, ast.Call):
                name = (node.func.id if isinstance(node.func, ast.Name) else
                        node.func.attr if isinstance(node.func, ast.Attribute) else '')
                if name in {'__import__', 'import_module'}:
                    target = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
                    if not (allowed and name == 'import_module' and target == allowed):
                        errors.append(f'{relative}:{node.lineno}: dynamic imports forbidden in execution core')
        # Business workflow metadata cannot return to the coordinator.
        if relative == 'runtime/delegation.py':
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and node.value in {'inventory_report_compiler', 'procurement_required_reviews'}:
                    errors.append(f'{relative}:{node.lineno}: business policy belongs in application hooks')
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
