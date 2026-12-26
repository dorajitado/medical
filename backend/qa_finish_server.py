"""Isolated known-HU prior pairs and evaluation-entry UI acceptance only."""
from unittest.mock import patch
from .qa_ct_review_server import root, store, SyntheticQueue, ROOT
from .app import create_app
from .analysis import AnalysisManager
from .extended_workflow import ExtendedWorkflow
from .test_longitudinal_view import known_run

current,cr,cv,_=known_run(store,0,'20260102')
prior,pr,pv,_=known_run(store,-2,'20250102')
manager=AnalysisManager(store,enabled=False)
try:
    service=ExtendedWorkflow(store,manager)
    version=service.longitudinal(current,prior,cr,pr,[{'current_ref':cr+'/'+cv['findings'][0]['id'],'prior_ref':pr+'/'+pv['findings'][0]['id'],'confirmed':True,'reason':'synthetic known object'}],True,[[[0,0,0],[-2,0,0]],[[1,0,0],[-1,0,0]],[[0,1,0],[-2,1,0]]])
finally:
    manager.close()
with patch('backend.app.AnalysisManager',SyntheticQueue):
    app=create_app(root,allowed_origins={'http://127.0.0.1:8007'},imaging_path=ROOT/'data'/'qa-imaging'/'orthanc.json',analysis_enabled=False)

@app.get('/api/qa/finish')
def known_ids():
    return {'current_study':current,'prior_study':prior,'version_id':version['id'],'source':'synthetic geometry; not real inference or clinical evaluation'}

# QA metadata must precede the application's static catch-all route.
app.router.routes.insert(0,app.router.routes.pop())
