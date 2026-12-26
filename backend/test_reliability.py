"""Regression for review findings RR-01/02 using isolated synthetic data only."""
import json
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4
import numpy as np
from fastapi.testclient import TestClient
from .app import create_app
from .analysis import AnalysisManager
from .ct_review import CTReview
from .geometry import GeometryError
from .qa_findings_fixture import create_fixture
from .storage import Store
from .workspace_lock import WorkspaceBusy, WorkspaceLock


class WorkspaceOwnershipTests(unittest.TestCase):
    def test_duplicate_failed_bind_preserves_the_live_owners_jobs(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with TestClient(create_app(root), base_url='http://127.0.0.1:8000') as first:
                store = Store(root); study, series, run, job = [str(uuid4()) for _ in range(4)]
                with store.connect() as c:
                    c.execute('INSERT INTO studies(id,study_uid) VALUES (?,?)',(study,study))
                    c.execute("INSERT INTO series(id,series_uid,study_id,metadata) VALUES (?,?,?,'{}')",(series,series,study))
                    c.execute("INSERT INTO analysis_runs(id,series_id,model_id,status,stage,snapshot) VALUES (?,?,'total','running','inference','{}')",(run,series))
                    c.execute("INSERT INTO import_jobs(id,status,total) VALUES (?,'running',1)",(job,))
                with self.assertRaises(WorkspaceBusy):
                    with TestClient(create_app(root), base_url='http://127.0.0.1:8000'): pass
                with socket.socket() as occupied:
                    occupied.bind(('127.0.0.1',0));occupied.listen(1)
                    code='import sys;from pathlib import Path;import uvicorn;from backend.app import create_app;uvicorn.run(create_app(Path(sys.argv[1])),host="127.0.0.1",port=int(sys.argv[2]),access_log=False)'
                    child=subprocess.run([sys.executable,'-c',code,str(root),str(occupied.getsockname()[1])],capture_output=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    self.assertNotEqual(child.returncode,0)
                # A non-owner manager's shutdown is also forbidden from changing jobs.
                AnalysisManager(store, enabled=False).close()
                with store.connect() as c:
                    self.assertEqual(c.execute('SELECT status FROM analysis_runs WHERE id=?',(run,)).fetchone()[0],'running')
                    self.assertEqual(c.execute('SELECT status FROM import_jobs WHERE id=?',(job,)).fetchone()[0],'running')
                self.assertEqual(first.get('/api/health').status_code,200)
                # Even a custom-port/offline-check bypass cannot restore over a
                # live owner's DB. No backup is read after ownership rejection.
                from .maintenance import restore_backup
                with self.assertRaises(WorkspaceBusy):restore_backup(store,'unused','RESTORE unused',check_ports=False)
            # Once the real owner exits, genuine restart recovery is still required.
            with TestClient(create_app(root), base_url='http://127.0.0.1:8000'):
                with store.connect() as c:self.assertEqual(c.execute('SELECT stage FROM analysis_runs WHERE id=?',(run,)).fetchone()[0],'interrupted')

    def test_os_releases_workspace_lock_after_crash_and_scopes_it_by_workspace(self):
        with TemporaryDirectory() as temporary:
            root=Path(temporary)
            with WorkspaceLock(root):
                with self.assertRaises(WorkspaceBusy):WorkspaceLock(root).acquire()
                with WorkspaceLock(root/'other'):pass
            code='import os,sys;from pathlib import Path;from backend.workspace_lock import WorkspaceLock;lock=WorkspaceLock(Path(sys.argv[1]));lock.acquire();os._exit(0)'
            subprocess.run([sys.executable,'-c',code,str(root)],check=True,timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            with WorkspaceLock(root):pass


class ArtifactConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
        self.fixture=create_fixture(self.root);self.store=Store(self.root)
        self.manager=AnalysisManager(self.store,enabled=False);self.service=CTReview(self.store,self.manager)
        self.run=self.fixture['runs']['lung_nodules'];self.folder=self.manager.directory(self.run)

    def tearDown(self):
        self.manager.close();self.temp.cleanup()

    def assert_all_current_consumers_reject(self):
        for function,args in [(self.manager.result,(self.run,)),(self.manager.slice,(self.run,8)),(self.manager.surfaces,(self.run,))]:
            with self.subTest(consumer=function.__name__):
                with self.assertRaises((GeometryError,OSError,ValueError)):function(*args)
        snapshot=self.service.snapshot(self.fixture['series_id'])['payload']['integrated_review']
        coverage=next(c for c in snapshot['coverage'] if c['model_id']=='lung_nodules')
        self.assertEqual(coverage['status'],'output_error')
        self.assertFalse(any(c['model_id']=='lung_nodules' for c in snapshot['candidates']))

    def test_changed_labels_invalidate_a_previously_cached_completed_run(self):
        self.manager.result(self.run);self.manager.slice(self.run,8)
        labels=np.load(self.folder/'labels.npy');np.save(self.folder/'labels.npy',np.zeros_like(labels),allow_pickle=False)
        self.assert_all_current_consumers_reject()

    def test_missing_or_changed_selection_map_is_never_accepted_by_summary_or_ct(self):
        self.manager.result(self.run)
        (self.folder/'components.npy').unlink()
        self.assert_all_current_consumers_reject()

    def test_input_hu_corruption_rejects_even_if_the_output_mask_is_intact(self):
        path=self.folder/'input.nii.gz';path.write_bytes(path.read_bytes()+b'CHANGED')
        self.assert_all_current_consumers_reject()

    def test_new_manifest_binds_json_metrics_and_masks_independently(self):
        result=self.manager.result(self.run)
        manifest=self.manager.artifacts.capture(self.folder,result)
        with self.store.connect() as c:
            row=c.execute('SELECT snapshot FROM analysis_runs WHERE id=?',(self.run,)).fetchone()
            snapshot=json.loads(row[0]);snapshot['artifact_manifest']=manifest
            c.execute('UPDATE analysis_runs SET snapshot=? WHERE id=?',(json.dumps(snapshot),self.run))
        self.manager.result(self.run)
        path=self.folder/'result.json';value=json.loads(path.read_text(encoding='utf-8'))
        value['findings'][0]['diameter_mm']+=1
        path.write_text(json.dumps(value),encoding='utf-8')
        self.assert_all_current_consumers_reject()

    def test_valid_hash_with_wrong_grid_or_source_record_is_rejected(self):
        import hashlib
        path=self.folder/'labels.npy';np.save(path,np.zeros((2,2,2),dtype=np.uint8))
        result=json.loads((self.folder/'result.json').read_text(encoding='utf-8'))
        result['labels_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
        (self.folder/'result.json').write_text(json.dumps(result),encoding='utf-8')
        self.assert_all_current_consumers_reject()

    def test_new_report_snapshot_cannot_reuse_a_corrupt_historical_comparison(self):
        study=self.service.row('series',self.fixture['series_id'])['study_id'];report=str(uuid4())
        with self.store.connect() as c:c.execute("INSERT INTO report_versions(id,study_id,source,text) VALUES (?,?,'personal_note','SYNTHETIC nodule note')",(report,study))
        extraction=self.service.extract(report)
        comparison=self.service.compare(extraction['id'],self.fixture['series_id'],[self.run])
        self.service.summary(study,comparison['id'])
        path=self.folder/'labels.npy';path.write_bytes(path.read_bytes()+b'CHANGED')
        with self.assertRaises(ValueError):self.service.summary(study,comparison['id'])
