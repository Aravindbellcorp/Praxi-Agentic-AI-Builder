"""Non-accepting NPS Date encoding census using the existing bounded readers."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import time
import zipfile


def main():
    from scripts import validate_subway_sales_observations as d
    spec=importlib.util.spec_from_file_location('nps_oracle',d.ROOT/'tests/test_sales_observation_projection.py')
    oracle=importlib.util.module_from_spec(spec);spec.loader.exec_module(oracle)
    out=d.ROOT/'.local/gap-evidence-20261124/subway-final-worksheets-v5-diagnostic'
    out.mkdir(exist_ok=False)
    auth={'subject':{'workspace_id':'client-subway','subject_id':'subway-client'},'scopes':['workspace:read'],
          'roles':['viewer'],'permissions':['tools.read'],'decision':'allow'}
    def resolve(workspace,owner):
        return deepcopy(auth) if (workspace,owner)==('client-subway','subway-client') and d.STATIC_APPROVAL.is_file() else {'decision':'deny'}
    scope=d.static_scope(auth,resolve);profile=d.worksheet_source_profile(scope,4,'NPS');path=Path(profile['path']).resolve()
    original_open=zipfile.ZipFile.open;opened=[]
    def scoped_open(self,name,*args,**kwargs):
        member=name.filename if hasattr(name,'filename') else str(name)
        d.need(Path(self.filename).resolve()==path and member in ('xl/workbook.xml','xl/_rels/workbook.xml.rels','xl/sharedStrings.xml','xl/worksheets/sheet7.xml'),'NPS_DIAGNOSTIC_MEMBER_SCOPE')
        opened.append(member);return original_open(self,name,*args,**kwargs)
    zipfile.ZipFile.open=scoped_open
    def audit(event,args):
        if event in ('socket.connect','socket.connect_ex','subprocess.Popen','os.system','sqlite3.connect'):raise d.limits.Blocked('NPS_DIAGNOSTIC_EXTERNAL_IO')
        if event=='open' and isinstance(args[0],(str,bytes)):
            p=Path(os.fsdecode(args[0])).resolve()
            if p.suffix.lower() in ('.xlsx','.zip','.gz','.bson') and p!=path:raise d.limits.Blocked('NPS_DIAGNOSTIC_SOURCE_SCOPE')
    sys.addaudithook(audit)
    began=time.monotonic();cpu=time.process_time();report={'acceptance_claim':False,'source_id':profile['source_id'],'snapshot_sha256':profile['snapshot_sha256'],
        'scope_sha256':d.STATIC_SCOPE_SHA,'date_field':next(f for f in profile['fields'] if f['field']=='Date'),'raw_values_persisted':False}
    try:
        before=path.stat()
        def check():
            d.static_operator_scope(auth,resolve)
            now=path.stat();d.need((now.st_ino,now.st_size,now.st_mtime_ns,now.st_ctime_ns)==(before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns),'STATIC_SOURCE_CHANGED')
        report['integrity_job']=d.static_integrity_job(auth,resolve,4)
        # Privacy-only profile: all payloads withheld from normal row projections.
        # Hooks census Date alone before those payloads are discarded. No dates invented.
        profile=deepcopy(profile)
        for f in profile['fields']:f.update(role='Potential personal/free-text data',projection_mode='withheld')
        profile.update(numeric_indices=[],calculations=[],dated=False,require_period_for_calculation=False)
        production_counts=Counter();oracle_counts=Counter()
        original_row=d.profile_row;original_oracle_row=oracle.oracle_profile_row
        def production_row(p,part,cells,headers,strings,ordinal):
            info=d.worksheet_cell(cells.get(headers['Date']),strings);state=info[0]
            if state=='observed':
                n=Decimal(info[1]);category='numeric_integral' if n==n.to_integral_value() else 'numeric_fractional'
                if not 61<=n<=100000:category='numeric_outside_supported_serial_range'
            elif state=='unsupported':category='string' if info[3] is not None else 'unsupported_native_type'
            else:category=state
            production_counts[category]+=1
            return original_row(p,part,cells,headers,strings,ordinal)
        def independent_row(p,modes,part,cells,columns,decode,position):
            from fractions import Fraction
            info=decode(cells.get(columns['Date']));quality=info[0]
            if quality=='observed':
                value=Fraction(info[1]);category='numeric_integral' if value.denominator==1 else 'numeric_fractional'
                if value<61 or value>100000:category='numeric_outside_supported_serial_range'
            elif quality=='unsupported':category='string' if info[3] is not None else 'unsupported_native_type'
            else:category=quality
            oracle_counts[category]+=1
            return original_oracle_row(p,modes,part,cells,columns,decode,position)
        d.profile_row=production_row;oracle.oracle_profile_row=independent_row
        a=d.worksheet_stream_pass(path,'NPS',profile['expected_rows'],check,profile=profile)
        b=oracle.independent_worksheet_stream(path,'NPS',profile['expected_rows'],check,profile=profile,retained_bytes=d._owned_summary_bytes(a)+d._owned_summary_bytes(profile))
        d.need(production_counts==oracle_counts and sum(production_counts.values())==profile['expected_rows'],'NPS_ENCODING_CENSUS_DISAGREEMENT')
        d.need(a['xml_sha256']==b['xml_sha256'] and a['cell_count']==b['cell_count'],'NPS_DIAGNOSTIC_PHYSICAL_DISAGREEMENT')
        d.need([(p['first_excel_row'],p['last_excel_row'],p['rows']) for p in a['partitions']]==[(p['first_excel_row'],p['last_excel_row'],p['rows']) for p in b['partitions']],'NPS_DIAGNOSTIC_PARTITIONS')
        check();report.update(status='COMPLETE_DATE_ENCODING_CENSUS_NO_ACCEPTANCE',encoding_counts=dict(production_counts),physical_data_rows=a['physical_data_rows'],
            production={k:v for k,v in a.items() if k!='partitions'},oracle={k:v for k,v in b.items() if k!='partitions'})
    except Exception as exc:report.update(status='INCOMPLETE_STOPPED',code=getattr(exc,'code','NPS_DIAGNOSTIC_FAILED'),diagnostics=getattr(exc,'diagnostics',{}))
    report.update(elapsed_seconds=time.monotonic()-began,cpu_seconds=time.process_time()-cpu,opened_zip_members=opened,
        implementation_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (out/'DATE-ENCODING-REPORT.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(json.dumps({k:report.get(k) for k in ('status','code','encoding_counts','physical_data_rows','elapsed_seconds')}),flush=True)
    return 0 if report['status']=='COMPLETE_DATE_ENCODING_CENSUS_NO_ACCEPTANCE' else 1


if __name__=='__main__':raise SystemExit(main())
