"""Explicit local real-series resource profile in a separate workspace.

Reads the production DB in SQLite read-only mode and copies selected managed
DICOM files locally. Copies retain medical data and are NOT claimed anonymized;
the entire output is Git-excluded. No reports, diagnoses or remote service are
used. A production analysis starting during QA takes priority and cancels QA.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from uuid import uuid4
import psutil
import numpy as np
from fastapi.testclient import TestClient
from .app import create_app
from .analysis_runtime import ROOT
from .geometry import source_path
from .intake import register_file
from .storage import Store

HEADERS={'X-Workspace-Request':'1'}


def source_connection():
    return sqlite3.connect((ROOT/'data'/'workspace.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)


def production_state():
    """Compare content digests without emitting report text or patient fields."""
    with source_connection() as c:
        tables={table:c.execute('SELECT * FROM '+table+' ORDER BY id').fetchall() for table in ['studies','series','instances','report_versions']}
        active=c.execute("SELECT COUNT(*) FROM analysis_runs WHERE status IN ('queued','running')").fetchone()[0]
    digest=hashlib.sha256(json.dumps(tables,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return {'inventory_and_reports_sha256':digest,'active_analysis_runs':active,'counts':{name:len(rows) for name,rows in tables.items()}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--series-id',required=True)
    parser.add_argument('--confirmed',action='store_true',help='Explicitly authorize a local private-data performance copy, not clinical evaluation.')
    args=parser.parse_args()
    if not args.confirmed:parser.error('--confirmed is required; no data was read')
    before=production_state()
    if before['active_analysis_runs']:raise RuntimeError('Production analysis is active; no QA started')
    home=ROOT/'data'/'qa-day-finish';home.mkdir(exist_ok=True)
    workspace=home/('real-performance-'+str(uuid4()))
    # Pre-register engineering limits before observing this series's results.
    criteria={'seconds_per_model':600,'tree_rss_bytes':32*1024**3,'cuda_reserved_bytes':9*1024**3,
              'health_p95_seconds':1.0,'plane_p95_seconds':2.5,'sampling_interval_seconds':.5,
              'scope':'one selected existing series; local private copy; not clinical accuracy, thin-slice population coverage or user waiting-time approval'}
    (home/'real-performance-criteria.json').write_text(json.dumps(criteria,indent=2),encoding='utf-8')
    with source_connection() as c:
        selected=c.execute('SELECT id FROM series WHERE id=?',(args.series_id,)).fetchone()
        c.row_factory=sqlite3.Row
        rows=[dict(row) for row in c.execute('SELECT * FROM instances WHERE series_id=? ORDER BY id',(args.series_id,))]
    if selected is None or not rows:raise RuntimeError('Selected source series missing')
    source_store=Store(ROOT/'data'); process=psutil.Process();results={};health_times=[]
    evidence={'workspace':str(workspace),'criteria':criteria,'clinical_accuracy':'not_evaluated','private_medical_copy':True,'source_before':before}
    def save():
        (home/'real-performance-results.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    with TestClient(create_app(workspace),base_url='http://127.0.0.1:8000') as client:
        target=Store(workspace);job=str(uuid4())
        with target.connect() as c:c.execute("INSERT INTO import_jobs(id,status,total) VALUES (?,'running',?)",(job,len(rows)))
        for row in rows:
            content=source_path(source_store,row['stored_name']).read_bytes()
            if hashlib.sha256(content).hexdigest()!=row['sha256']:raise RuntimeError('Source original SHA differs')
            path=workspace/'staging'/f'{uuid4()}.part';path.write_bytes(content)
            if register_file(target,path,job)['outcome']!='imported':raise RuntimeError('QA copy import failed')
        with target.connect() as c:
            c.execute("UPDATE import_jobs SET status='completed' WHERE id=?",(job,))
            series_id=c.execute('SELECT id FROM series').fetchone()[0]
        evidence['series_id']=series_id
        plan=client.get(f'/api/series/{series_id}/ct-plan');plan.raise_for_status()
        evidence['input_summary']=plan.json()['input_summary']
        save()
        for model in plan.json()['models']:
            if not model['eligible']:
                results[model['id']]={'status':'not_supported','within_limits':False,'reason':'input/runtime not eligible'};continue
            if production_state()['active_analysis_runs']:raise RuntimeError('Production analysis takes priority')
            started=time.monotonic();response=client.post(f'/api/series/{series_id}/analyses',headers=HEADERS,json={'model_id':model['id'],'confirmed':True});response.raise_for_status();rid=response.json()['id'];peak=0
            while True:
                rss=0
                for child in [process,*process.children(recursive=True)]:
                    try:rss+=child.memory_info().rss
                    except psutil.Error:pass
                peak=max(peak,rss)
                tick=time.monotonic();health=client.get('/api/health');health.raise_for_status();health_times.append(time.monotonic()-tick)
                listing=client.get(f'/api/series/{series_id}/analyses');listing.raise_for_status()
                run=next(item for item in listing.json()['items'] if item['id']==rid)
                if run['status'] not in {'queued','running'}:break
                if (production_state()['active_analysis_runs'] or time.monotonic()-started>criteria['seconds_per_model'] or peak>criteria['tree_rss_bytes']):
                    client.post(f'/api/analyses/{rid}/cancel',headers=HEADERS,json={});raise RuntimeError('QA cancelled due to engineering limit or production priority')
                time.sleep(.5)
            wall=time.monotonic()-started
            output=client.get(f'/api/analyses/{rid}/result')
            metrics=output.json().get('metrics',{}) if output.status_code==200 else {}
            plane_times=[]
            if run['status']=='completed':
                depth=evidence['input_summary']['shape_xyz'][2]
                for z in sorted(set([0,depth//4,depth//2,3*depth//4,depth-1])):
                    tick=time.monotonic();plane=client.get(f'/api/analyses/{rid}/slices/{z}');plane.raise_for_status();plane_times.append(time.monotonic()-tick)
            plane_p95=float(np.percentile(plane_times,95)) if plane_times else None
            results[model['id']]={'run_id':rid,'status':run['status'],'wall_seconds':wall,'sampled_tree_peak_rss_bytes':peak,
                                  'metrics':metrics,'plane_seconds':plane_times,'plane_p95_seconds':plane_p95,
                                  'within_limits':run['status']=='completed' and wall<=criteria['seconds_per_model'] and peak<=criteria['tree_rss_bytes'] and metrics.get('cuda_peak_reserved_bytes',10**30)<=criteria['cuda_reserved_bytes'] and plane_p95 is not None and plane_p95<=criteria['plane_p95_seconds']}
            evidence['results']=results;save()
            print(json.dumps({'model':model['id'],'status':run['status'],'wall_seconds':round(wall,3),'plane_p95_seconds':plane_p95,'within_limits':results[model['id']]['within_limits']}),flush=True)
        evidence['health_p95_seconds']=float(np.percentile(health_times,95))
        evidence['ct_review_status']=client.get(f'/api/series/{series_id}/ct-review').json()['status']
    evidence['source_after']=production_state()
    evidence['production_source_preserved']=before['inventory_and_reports_sha256']==evidence['source_after']['inventory_and_reports_sha256']
    evidence['passed']=all(r['within_limits'] for r in results.values()) and evidence['health_p95_seconds']<=criteria['health_p95_seconds'] and evidence['production_source_preserved']
    save()
    print(json.dumps({'passed':evidence['passed'],'health_p95_seconds':evidence['health_p95_seconds'],'production_source_preserved':evidence['production_source_preserved']}),flush=True)
    if not evidence['passed']:raise SystemExit('A criterion failed; review retained measurements, do not mark full acceptance')


if __name__=='__main__':main()
