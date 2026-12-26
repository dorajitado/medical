"""Explicit local viewer profile of the retained private QA copy, never production.

The workspace path is strictly bounded to qa_real_performance output. A separate
owned Orthanc on 8044 prevents private images entering synthetic QA on 8043.
"""
from contextlib import asynccontextmanager
import json
from pathlib import Path
from uuid import uuid4
from starlette.concurrency import run_in_threadpool
from .analysis_runtime import ROOT
from .app import create_app
from .native_imaging import configure, launch

home=(ROOT/'data'/'qa-day-finish').resolve()
proof=json.loads((home/'real-performance-results.json').read_text(encoding='utf-8'))
workspace=Path(proof['workspace']).resolve()
if workspace.parent!=home or not workspace.name.startswith('real-performance-') or proof.get('private_medical_copy') is not True:
    raise RuntimeError('Only the explicitly created private performance QA copy is allowed')
# Use a fresh native mirror for each opt-in run so a previous failed UI attempt
# cannot silently turn the cold-open criterion into a warmed-cache measurement.
config=configure(workspace/('imaging-profile-'+str(uuid4())),8044,8006)
app=create_app(workspace,allowed_origins={'http://127.0.0.1:8006'},imaging_path=config,analysis_enabled=False)
original_lifespan=app.router.lifespan_context

@asynccontextmanager
async def lifespan(application):
    imaging=None
    try:
        async with original_lifespan(application):
            imaging=await run_in_threadpool(launch,config)
            yield
    finally:
        if imaging is not None and imaging.poll() is None:
            imaging.terminate();await run_in_threadpool(imaging.wait,15)

app.router.lifespan_context=lifespan
