"""Run from the root of the source distribution with the desktop dependencies."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parent
qa=root/'desktop_checks'
with tempfile.TemporaryDirectory(prefix='PathadinChecks-') as tmp:
    env=dict(os.environ,PATHADIN_WORKSPACE_HOME=str(Path(tmp)/'profile'),
             PATHADINAI_DATA=str(Path(tmp)/'scratch'),PYTHON_DOTENV_DISABLED='1',
             QT_QPA_PLATFORM='offscreen',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
    env['PYTHONPATH']=os.pathsep.join([str(root),str(qa),env.get('PYTHONPATH','')])
    standalone=['test_masks','test_compare','test_review','test_resources','test_guided','test_figures']
    cases=['method_tests','method_packtest']+[p.stem for p in sorted(qa.glob('test_*.py')) if p.stem not in standalone]
    def run(*args):
        subprocess.run([sys.executable,'-X','faulthandler','-B',*args],cwd=root,env=env,check=True)
    run('desktop_main.py','--self-test')
    run('-m','unittest','-v',*cases)
    for name in standalone:
        run(str(qa/(name+'.py')))
