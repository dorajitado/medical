"""Read-only install diagnostics; not a replacement for fresh-PC acceptance.

No workspace DB, original images or report text is opened. Optional model SHA
verification reads installed runtime files only and does not download anything.
"""
import argparse
from datetime import datetime, timezone
from importlib import metadata
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from .analysis_runtime import ROOT, runtime_status


def command(args):
    """Run fixed read-only executables without a shell or credential output."""
    try:
        response=subprocess.run(args,capture_output=True,text=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return {'ok':response.returncode==0,'text':response.stdout.strip()[:2000]}
    except (OSError,subprocess.TimeoutExpired):return {'ok':False,'text':'not available / timed out'}


def report(verify_models=False):
    versions={}
    for package in ['fastapi','uvicorn','pydicom','numpy','scipy','nibabel','reportlab','psutil']:
        try:versions[package]=metadata.version(package)
        except metadata.PackageNotFoundError:versions[package]=None
    models={model:runtime_status(verify=verify_models,model_id=model) for model in ['total','lung_nodules','pleural_pericard_effusion','monai_nodule']}
    # Retain readiness/identifiers, not installation paths containing user names.
    models={model:{key:value.get(key) for key in ['ready','reason','package_version','weights_id','weights_digest']} for model,value in models.items()}
    node=shutil.which('node')
    value={'schema':'ct-install-diagnostics-1','generated_at':datetime.now(timezone.utc).isoformat(),
           'os':platform.system()+' '+platform.release(),'python':platform.python_version(),'packages':versions,
           'node':command([node,'--version']) if node else {'ok':False,'text':'not installed'},
           'gpu':command(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader']),
           'pip_check':command([sys.executable,'-m','pip','check']),
           'disk_free_bytes':shutil.disk_usage(ROOT).free,'model_sha_verified':verify_models,'models':models,
           'assets':{'frontend':(ROOT/'dist'/'index.html').is_file(),'manual':(ROOT/'dist'/'user-manual.html').is_file(),
                     'native_imaging':all((ROOT/'runtime'/'orthanc'/name).is_file() for name in ['Orthanc.exe','OrthancDicomWeb.dll','OrthancOHIF.dll']),
                     'korean_pdf_font':Path('C:/Windows/Fonts/malgun.ttf').is_file()},
           'fresh_pc_acceptance':'not_performed','clinical_acceptance':'not_evaluated'}
    if sys.platform=='win32':
        # Python 3.10 may call Windows 11 "Windows 10" because both use kernel
        # major 10. Record the build and desktop product type explicitly.
        system=sys.getwindowsversion()
        family='Windows 11' if system.product_type==1 and system.build>=22000 else 'Windows'
        value['os']=f'{family} (kernel {system.major}.{system.minor}, build {system.build})'
    value['current_environment_ready']=all(versions.values()) and value['node']['ok'] and value['gpu']['ok'] and value['pip_check']['ok'] and all(value['assets'].values()) and all(model['ready'] for model in models.values())
    return value


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--verify-models',action='store_true');args=parser.parse_args()
    value=report(args.verify_models);folder=ROOT/'data'/'diagnostics';folder.mkdir(parents=True,exist_ok=True)
    (folder/'latest.json').write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'current_environment_ready':value['current_environment_ready'],'model_sha_verified':args.verify_models,
                      'fresh_pc_acceptance':value['fresh_pc_acceptance'],'report':'data/diagnostics/latest.json'}))
    if not value['current_environment_ready']:raise SystemExit(1)


if __name__=='__main__':main()
