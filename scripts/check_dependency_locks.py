"""Check exact Python constraints and frontend root dependency/lock agreement."""
import importlib.metadata
import json
from pathlib import Path
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]


def main():
    locks = {}
    for line in (ROOT / 'requirements.lock.txt').read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        req = Requirement(line)
        specs = list(req.specifier)
        if len(specs) != 1 or specs[0].operator != '==':
            raise ValueError('All Python constraints must be exact pins: ' + req.name)
        name = canonicalize_name(req.name)
        if name in locks:
            raise ValueError('Duplicate lock entry: ' + req.name)
        locks[name] = req
    for path in ROOT.glob('requirements*.txt'):
        if path.name == 'requirements.lock.txt':
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith(('#', '-')):
                continue
            req = Requirement(line)
            if req.marker and not req.marker.evaluate():
                continue
            pin = locks.get(canonicalize_name(req.name))
            if pin is None or not req.specifier.contains(next(iter(pin.specifier)).version):
                raise ValueError('Requirement missing/incompatible lock: ' + req.name)
    for name, pin in locks.items():
        try:
            installed = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            continue  # Optional profiles are installed separately with this constraint set.
        if not pin.specifier.contains(installed):
            raise ValueError('Installed dependency differs from lock: ' + name)
    package = json.loads((ROOT / 'frontend/package.json').read_text())
    locked = json.loads((ROOT / 'frontend/package-lock.json').read_text())['packages']['']
    for section in ('dependencies', 'devDependencies'):
        if package.get(section, {}) != locked.get(section, {}):
            raise ValueError('Frontend dependency lock disagrees with package.json: ' + section)
    print('Python pins, installed versions and frontend lock declarations agree.')


if __name__ == '__main__':
    main()
