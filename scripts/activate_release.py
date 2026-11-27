"""Activate a preverified private systemd release manifest; preserve live data."""
import argparse
import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import time

import httpx
from scripts.release_artifacts import hashes, verify_gate


def prop(unit, name):
    return subprocess.check_output(['systemctl', 'show', unit, '--property='+name, '--value'], text=True).strip()


def privileged(*arguments):
    return subprocess.run(['sudo', '-n', *arguments], check=True, capture_output=True, text=True, timeout=300)


def configuration(path):
    return dict((key, json.loads(value)) for key,value in
                (line.split('=',1) for line in Path(path).read_text().splitlines() if line and not line.startswith('#')))


def readiness(unit):
    headers={}
    if unit.get('tenant'):
        cfg=configuration(unit['configuration']);tenant=unit['tenant']
        payload=f'{tenant}.{int(time.time())+60}.{secrets.token_hex(24)}'
        mac=hmac.new(cfg['BUILDER_'+tenant.upper()+'_PROXY_SECRET'].encode(),payload.encode(),hashlib.sha256).hexdigest()
        headers['x-builder-client-assertion']=payload+'.'+mac
    path='/login' if unit['kind']=='frontend' else '/session'
    return httpx.get('http://127.0.0.1:'+str(unit['port'])+path,headers=headers,timeout=10).status_code==200


def verify(manifest):
    for variant in manifest['backends']:
        app=Path(variant['directory'])
        if hashes(app)!=variant['source_hashes']:
            raise ValueError('Candidate source differs from reviewed variant: '+variant['variant'])
        if verify_gate(app,Path(variant['gate']),variant['variant'])!=variant['gate_sha256']:
            raise ValueError('Gate receipt changed')
        metadata=app/'runtime/release.json'
        if hashlib.sha256(metadata.read_bytes()).hexdigest()!=variant['metadata_sha256']:
            raise ValueError('Release metadata changed')
    front=manifest['frontend'];gate=json.loads(Path(front['gate']).read_text());checks={x['name']:x['exit_code'] for x in gate.get('checks',[])}
    if (not gate.get('passed') or gate.get('profile')!='frontend' or
            not {'tests','types','lint','build'}<=checks.keys() or any(checks.values()) or
            gate.get('source_hashes')!=hashes(Path(front['directory']).parent,'frontend')):
        raise ValueError('Frontend gate missing, failed or stale')
    for name,sha in front['build_hashes'].items():
        if hashlib.sha256((Path(front['directory'])/name).read_bytes()).hexdigest()!=sha:
            raise ValueError('Frontend build changed')
    for unit in manifest['units']:
        if prop(unit['unit'],'WorkingDirectory')!=unit['previous_directory']:
            raise ValueError('Running release changed during preparation: '+unit['unit'])
        if any(Path(p).name>=manifest['override_name'] for p in prop(unit['unit'],'DropInPaths').split()):
            raise ValueError('Unexpected newer systemd override')


def idle(databases):
    for path in databases:
        with sqlite3.connect(Path(path).as_uri()+'?mode=ro',uri=True,timeout=15) as db:
            for table,column,states in [('runtime_runs',"json_extract(document,'$.status')",('queued','running')),
                ('builder_planning_jobs','state',('queued','running')),
                ('business_investigation_runs',"json_extract(document,'$.status')",('queued','running')),
                ('data_query_jobs','state',('queued','validating','running','finalizing','cancel_requested'))]:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                    count=db.execute('SELECT count(*) FROM '+table+' WHERE '+column+' IN ('+','.join('?'*len(states))+')',states).fetchone()[0]
                    if count:return False
    return True


def activate(path, apply=False):
    os.umask(0o077);manifest=json.loads(path.read_text());verify(manifest)
    if not apply:return {'passed':True,'activation_attempted':False}
    base=path.parent;backups=base/'backups';backups.mkdir(mode=0o700,exist_ok=False)
    for unit in manifest['units']:
        (backups/(unit['unit']+'.txt')).write_bytes(privileged('systemctl','cat',unit['unit']).stdout.encode())
    for _ in range(36):
        if idle(manifest['databases']):break
        time.sleep(5)
    else:raise RuntimeError('Active work did not reach a safe deployment boundary')
    installed=[];stopped=False
    try:
        verify(manifest)
        units=[u['unit'] for u in manifest['units']]
        privileged('systemctl','stop',*units);stopped=True
        records=[]
        for index,database in enumerate(manifest['databases']):
            backup=backups/(str(index)+'-'+Path(database).name)
            with sqlite3.connect(Path(database).as_uri()+'?mode=ro',uri=True,timeout=30) as source,sqlite3.connect(backup) as target:
                source.backup(target)
                if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Backup integrity failed')
            records.append(dict(database=database,backup=str(backup)))
        (base/'database-backups.json').write_text(json.dumps(records,indent=2))
        for unit in manifest['units']:
            destination=Path('/etc/systemd/system')/(unit['unit']+'.d')/manifest['override_name']
            if destination.exists():raise ValueError('Override already exists')
            override=base/(unit['unit']+'.conf')
            override.write_text('[Service]\nWorkingDirectory='+unit['directory']+'\nEnvironment=BUILDER_PROJECT_ROOT='+manifest['project_root']+'\nExecStart=\nExecStart='+unit['exec_start']+'\nTimeoutStopSec=240\n')
            privileged('install','-m','644',str(override),str(destination));installed.append(str(destination))
        privileged('systemctl','daemon-reload');privileged('systemctl','start',*units)
        for unit in manifest['units']:
            for _ in range(60):
                try:
                    if readiness(unit):break
                except httpx.HTTPError:pass
                time.sleep(1)
            else:raise RuntimeError('Authenticated readiness failed: '+unit['unit'])
        states={u['unit']:{k:prop(u['unit'],k) for k in ['ActiveState','MainPID','WorkingDirectory']} for u in manifest['units']}
        if any(v['ActiveState']!='active' for v in states.values()):raise RuntimeError('A service did not stay active')
        result=dict(release_id=manifest['release_id'],source_revision=manifest['source_revision'],deployed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),services=states,backups=records,rollback_overrides=installed,migrations='No DDL migration')
        (base/'deployment-result.json').write_text(json.dumps(result,indent=2));return result
    except BaseException:
        for destination in installed:privileged('unlink',destination)
        privileged('systemctl','daemon-reload')
        if stopped:privileged('systemctl','start',*[u['unit'] for u in manifest['units']])
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--manifest',type=Path,required=True);parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    result=activate(args.manifest,args.apply);print(json.dumps({'passed':True,'release_id':result.get('release_id'),'activation_attempted':args.apply}))


if __name__=='__main__':main()
