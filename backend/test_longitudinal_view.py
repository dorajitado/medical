"""Known LPS transforms applied to actual synthetic DICOM/HU planes."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4
import nibabel as nib
import numpy as np
from pydicom.uid import generate_uid
from .analysis import AnalysisManager
from .analysis_runtime import CONFIGURATIONS
from .analysis_volume import convert_source, restore_output
from .extended_workflow import ExtendedWorkflow
from .intake import register_file
from .storage import Store
from .test_intake import ct_bytes


def known_run(store, origin_x, date):
    """Identical analytic HU objects in frames separated by two millimetres."""
    study_uid,series_uid=generate_uid(),generate_uid();job=str(uuid4())
    with store.connect() as c:c.execute("INSERT INTO import_jobs(id,status,total) VALUES (?,'running',4)",(job,))
    x,y,z=np.indices((5,4,4));hu=(x+10*y+100*z).astype('<i2')
    for plane in range(4):
        raw=ct_bytes(study_uid,series_uid,Rows=4,Columns=5,PixelSpacing=[1,1],ImagePositionPatient=[origin_x,0,plane],
                     PixelRepresentation=1,PixelData=hu[:,:,plane].T.copy().tobytes(),RescaleSlope=1,RescaleIntercept=0,
                     StudyDate=date,StudyDescription='SYNTHETIC PRIOR GEOMETRY',SeriesDescription='SYNTHETIC KNOWN HU',SliceThickness=1)
        path=store.root/'staging'/f'{uuid4()}.part';path.write_bytes(raw)
        assert register_file(store,path,job)['outcome']=='imported'
    with store.connect() as c:
        c.execute("UPDATE import_jobs SET status='completed' WHERE id=?",(job,))
        series=dict(c.execute('SELECT id,study_id FROM series WHERE series_uid=?',(series_uid,)).fetchone())
    run=str(uuid4());folder=store.root/'analysis'/run;folder.mkdir(parents=True)
    source=convert_source(store,series['id'],folder,'lung_nodules')
    mask=np.zeros(hu.shape,dtype=np.uint8);mask[2,1,1]=2
    nib.save(nib.Nifti1Image(mask,np.array(source['affine_ras'])),folder/'prediction.nii.gz')
    result=restore_output(folder,'lung_nodules');(folder/'metrics.json').write_text('{}')
    snapshot={'configuration':CONFIGURATIONS['lung_nodules'],'runtime':{'weights_digest':'0'*64,'source':'synthetic known arrays'}}
    with store.connect() as c:c.execute("INSERT INTO analysis_runs(id,series_id,model_id,status,stage,snapshot) VALUES (?,?,'lung_nodules','completed','completed',?)",(run,series['id'],json.dumps(snapshot)))
    return series['study_id'],run,result,hu


class PriorImageTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name);self.store=Store(self.root);self.store.initialize()
        self.current,self.cr,self.cv,self.hu=known_run(self.store,0,'20260102')
        self.prior,self.pr,self.pv,_=known_run(self.store,-2,'20250102')
        self.analysis=AnalysisManager(self.store,enabled=False);self.service=ExtendedWorkflow(self.store,self.analysis)
        self.links=[{'current_ref':self.cr+'/'+self.cv['findings'][0]['id'],'prior_ref':self.pr+'/'+self.pv['findings'][0]['id'],'confirmed':True,'reason':'known synthetic same object'}]
        self.landmarks=[[[0,0,0],[-2,0,0]],[[1,0,0],[-1,0,0]],[[0,1,0],[-2,1,0]]]

    def tearDown(self):self.analysis.close();self.temp.cleanup()

    def version(self,landmarks=None):
        return self.service.longitudinal(self.current,self.prior,self.cr,self.pr,self.links,True,self.landmarks if landmarks is None else landmarks)

    def test_real_hu_plane_matches_after_prior_to_current_rigid_mapping(self):
        version=self.version();preview=self.service.alignment_preview(version['id'],1)
        self.assertEqual(preview['overlap_fraction'],1)
        np.testing.assert_allclose(preview['current_hu'],self.hu[:,:,1].T.ravel(),atol=1e-5)
        np.testing.assert_allclose(preview['current_hu'],preview['prior_hu'],atol=1e-5)
        self.assertIsNone(version['payload']['links'][0]['changes']['diameter_mm']['delta'])
        confirmed=self.service.confirm_alignment(version['id'],True,'known matching HU planes',[1,2])
        self.assertEqual(confirmed['payload']['parent_version_id'],version['id'])
        self.assertEqual(confirmed['payload']['links'][0]['changes']['diameter_mm']['delta'],0)
        old=json.loads(self.service.row('longitudinal_versions',version['id'])['payload'])
        self.assertNotIn('alignment_review',old)

    def test_outside_prior_field_is_invalid_not_air_or_normal(self):
        identity=[[[0,0,0],[0,0,0]],[[1,0,0],[1,0,0]],[[0,1,0],[0,1,0]]]
        preview=self.service.alignment_preview(self.version(identity)['id'],1)
        self.assertAlmostEqual(preview['overlap_fraction'],3/5)
        valid=np.array(preview['prior_valid']).reshape(4,5)
        self.assertTrue(valid[:,:3].all());self.assertFalse(valid[:,3:].any())
        np.testing.assert_allclose(np.array(preview['prior_hu']).reshape(4,5)[:,:3],self.hu[2:,:,1].T)

    def test_confirmation_requires_valid_overlap_and_rejects_changed_inputs(self):
        version=self.version()
        for confirmed,note,slices in [(False,'note',[1]),(True,'',[1]),(True,'note',[])]:
            with self.assertRaises(ValueError):self.service.confirm_alignment(version['id'],confirmed,note,slices)
        for z in [-1,4]:
            with self.assertRaises(ValueError):self.service.alignment_preview(version['id'],z)
        with self.assertRaises(ValueError):self.service.alignment_preview(self.version([])['id'],1)
        path=self.analysis.directory(self.pr)/'input.nii.gz';path.write_bytes(path.read_bytes()+b'CHANGED')
        with self.assertRaises(ValueError):self.service.confirm_alignment(version['id'],True,'note',[1])

    def test_large_misalignment_cannot_be_confirmed_as_valid(self):
        landmarks=[[[100,0,0],[0,0,0]],[[101,0,0],[1,0,0]],[[100,1,0],[0,1,0]]]
        version=self.version(landmarks)
        self.assertEqual(self.service.alignment_preview(version['id'],1)['overlap_fraction'],0)
        with self.assertRaises(ValueError):self.service.confirm_alignment(version['id'],True,'note',[1])
