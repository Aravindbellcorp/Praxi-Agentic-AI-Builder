"""Frontend quality receipt for the exact source and lockfile being deployed."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from scripts.release_artifacts import hashes


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--evidence',type=Path,required=True)
    args=parser.parse_args();root=args.root.resolve();front=root/'frontend'
    args.evidence.mkdir(parents=True,exist_ok=True)
    before=hashes(root,'frontend');checks=[]
    commands=[('tests',['npm','run','test','--','src/features/builder/NodeTrace.test.tsx','src/features/runs/StopRun.test.tsx','src/features/investigations/composition.test.tsx','src/features/investigations/reliability.test.tsx']),
              ('types',['npm','run','typecheck']),
              ('lint',['node','node_modules/eslint/bin/eslint.js','src/features/builder/NodeTrace.tsx','src/features/builder/trace-attempts.ts','src/features/builder/useWorkflowTrace.ts','src/features/builder/NodeTrace.test.tsx','src/domain/types.ts','src/api/compositions.ts','src/features/investigations/ConnectedPlan.tsx','src/features/investigations/CompositionPanels.tsx']),
              ('build',['npm','run','build'])]
    for name,command in commands:
        with (args.evidence/(name+'.log')).open('w') as log:
            status=subprocess.run(command,cwd=front,stdout=log,stderr=subprocess.STDOUT).returncode
        checks.append(dict(name=name,command=command,exit_code=status))
        if status:break
    passed=len(checks)==len(commands) and all(c['exit_code']==0 for c in checks) and hashes(root,'frontend')==before
    result=dict(profile='frontend',passed=passed,checks=checks,source_hashes=before,
                build_id=(front/'.next/BUILD_ID').read_text().strip() if (front/'.next/BUILD_ID').exists() else None,
                lock_sha256=hashlib.sha256((front/'package-lock.json').read_bytes()).hexdigest())
    (args.evidence/'gate.json').write_text(json.dumps(result,indent=2));print(json.dumps(dict(passed=passed)))
    return 0 if passed else 1


if __name__=='__main__':raise SystemExit(main())
