"""The Windows launcher can change ports but cannot take over a busy data folder."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from launch import workspace_lock


class DesktopGuardTests(unittest.TestCase):
    def test_desktop_skips_server_initialization_when_workspace_busy(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ,LOCALAPPDATA=folder,PYTHON_DOTENV_DISABLED='1',
                       PYTHONPATH=os.pathsep.join((str(root),os.environ.get('PYTHONPATH',''))))
            home = Path(folder)/'Pathadin AI'/'data'
            with workspace_lock(home):
                result = subprocess.run([sys.executable,'-B','packaging/windows/launcher/desktop.py'],
                                        cwd=root,env=env,stdin=subprocess.DEVNULL,capture_output=True,
                                        timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.assertEqual(result.returncode,19)
            self.assertEqual(list(home.iterdir()),[home/'.pathadin.lock'])
