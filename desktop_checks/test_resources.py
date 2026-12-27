"""No external tools are invoked in this test."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import subprocess
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QMainWindow
from PySide6.QtCore import QTimer
from appearance import STYLE
import resources as r

raw='GPU 1, 25, 800, 8192\n"GPU, 2", N/A, 900, 1024\nmissing\nInvalid, 133, 100, 8\n'
assert r.parse_metrics(raw)==[('GPU 1','25%','800 / 8,192 MiB'),('GPU, 2',None,'900 / 1,024 MiB')]
assert not r.parse_metrics('')
app=QApplication.instance() or QApplication([])
app.setStyleSheet(STYLE)
win=QMainWindow()
win.t=lambda v:v
with patch.object(r,'trusted_tool',return_value=None),patch.object(r.subprocess,'run') as command:
    assert not r.read_nvidia()
    command.assert_not_called()
with patch.object(r,'trusted_tool',return_value=Path('C:/Windows/System32/nvidia-smi.exe')),patch.object(
        r.subprocess,'run') as command,patch.object(r,'sample',side_effect=[
            ((100,500),(2**30,4*2**30)),((120,550),(2**30,4*2**30))]):
    command.return_value.stdout=raw.encode()
    d=r.Monitor(win)
    d.timer.stop()
    d.show()
    d.update_stats()
    assert d.system.text()=='40.0%'
    assert d.ram.text()=='1.0 / 4.0 GiB'
    command.assert_not_called()
    d.gpu()
    assert 'GPU 1' in d.graphics.text()
    assert command.call_args.kwargs['creationflags']==0x08000000
    assert command.call_args.kwargs['timeout']==2
    command.side_effect=subprocess.TimeoutExpired('tool',2)
    d.gpu()
    assert d.graphics.text()=='Not available'
    d.grab()
    d.close()
with patch.object(r,'sample',return_value=(None,None)),patch.object(r.subprocess,'run') as command:
    for lang in ['en','et','ru','ka','de','fr','es','it']:
        win.lang=lang
        QTimer.singleShot(20,lambda:app.activeModalWidget().reject())
        r.show_resources(win)
    command.assert_not_called()
print('PASS • CPU deltas • memory • eight languages • GPU parsing • unavailable • timer • no actual utility calls')
