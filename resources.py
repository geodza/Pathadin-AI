"""Local status only. NVIDIA telemetry requires an explicit button press."""
import csv
import ctypes
import io
import os
from pathlib import Path
import subprocess
import time
from importlib.metadata import version,PackageNotFoundError

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog,QVBoxLayout,QScrollArea
from annotations import translator
from appearance import box,label,button,rule

TEXT="""
Resource monitor|Ressursimonitor|Монитор ресурсов|რესურსების მონიტორი|Ressourcenmonitor|Moniteur de ressources|Monitor de recursos|Monitoraggio risorse
CPU runtime|CPU käituskeskkond|Исполнение на ЦП|CPU გარემო|CPU-Laufzeit|Exécution CPU|Ejecución en CPU|Esecuzione CPU
Logical processors|Loogilised protsessorid|Логические процессоры|ლოგიკური პროცესორები|Logische Prozessoren|Processeurs logiques|Procesadores lógicos|Processori logici
System CPU|Süsteemi CPU|Загрузка ЦП|სისტემის CPU|System-CPU|CPU système|CPU del sistema|CPU di sistema
System memory|Süsteemimälu|Память системы|სისტემის მეხსიერება|Systemspeicher|Mémoire système|Memoria del sistema|Memoria di sistema
In use|Kasutuses|Используется|გამოყენებულია|Belegt|Utilisée|En uso|In uso
Not available|Pole saadaval|Недоступно|მიუწვდომელია|Nicht verfügbar|Indisponible|No disponible|Non disponibile
Read NVIDIA metrics|Loe NVIDIA mõõdikuid|Показатели NVIDIA|NVIDIA მონაცემები|NVIDIA-Werte lesen|Lire les mesures NVIDIA|Consultar datos NVIDIA|Leggi dati NVIDIA
Hardware readings only. Inference uses the CPU.|Ainult seadme näidud. Mudelid töötavad CPU-l.|Только показатели устройства. Модели работают на ЦП.|მხოლოდ აპარატურის მაჩვენებლები. მოდელები იყენებენ CPU-ს.|Nur Hardwarewerte. Inferenz erfolgt auf der CPU.|Mesures matérielles uniquement. Les modèles utilisent le CPU.|Datos de hardware. Los modelos usan la CPU.|Solo dati hardware. I modelli usano la CPU.
"""


class Memory(ctypes.Structure):
    _fields_=[('size',ctypes.c_uint32),('load',ctypes.c_uint32),
              ('total',ctypes.c_uint64),('available',ctypes.c_uint64),
              ('other',ctypes.c_uint64*5)]


def sample():
    """Return system busy/total ticks and physical bytes used/total when available."""
    if os.name=='nt':
        kernel=ctypes.windll.kernel32
        idle,kernel_time,user=[ctypes.c_uint64() for _ in range(3)]
        cpu=ram=None
        if kernel.GetSystemTimes(ctypes.byref(idle),ctypes.byref(kernel_time),ctypes.byref(user)):
            total=kernel_time.value+user.value
            cpu=(total-idle.value,total)
        mem=Memory()
        mem.size=ctypes.sizeof(mem)
        if kernel.GlobalMemoryStatusEx(ctypes.byref(mem)):
            ram=(mem.total-mem.available,mem.total)
        return cpu,ram
    try:
        import psutil
        times=psutil.cpu_times()
        total=sum(times)-getattr(times,'guest',0)-getattr(times,'guest_nice',0)
        mem=psutil.virtual_memory()
        return (total-times.idle-getattr(times,'iowait',0),total),(mem.total-mem.available,mem.total)
    except (ImportError,OSError,AttributeError):
        return None,None


def trusted_tool():
    if os.name!='nt':
        return None
    roots=[]
    path=ctypes.create_unicode_buffer(32768)
    if 0<ctypes.windll.kernel32.GetSystemDirectoryW(path,len(path))<len(path):
        roots.append(Path(path.value))
    if ctypes.windll.shell32.SHGetFolderPathW(None,0x26,None,0,path)==0:
        roots.append(Path(path.value)/'NVIDIA Corporation'/'NVSMI')
    for folder in roots:
        exe=folder/'nvidia-smi.exe'
        if (folder.is_absolute() and not folder.drive.startswith('\\\\') and exe.is_file()
                and exe.resolve()==exe):
            return exe
    return None


def parse_metrics(text):
    cards=[]
    for row in csv.reader(io.StringIO(text),skipinitialspace=True):
        if len(row)!=4 or not row[0].strip():
            continue
        name,pct,used,whole=(v.strip() for v in row)
        def number(s):
            return int(s) if s.isascii() and s.isdigit() and len(s)<=10 else None
        p,u,w=map(number,(pct,used,whole))
        load=f'{p}%' if p is not None and 0<=p<=100 else None
        mem=f'{u:,} / {w:,} MiB' if u is not None and w and u<=w else None
        if load or mem:
            cards.append((name[:110],load,mem))
    return cards


def read_nvidia():
    try:
        path=trusted_tool()
        if path is None:
            return []
        result=subprocess.run([str(path),'--query-gpu=name,utilization.gpu,memory.used,memory.total',
                               '--format=csv,noheader,nounits'],
                              cwd=str(path.parent),stdin=subprocess.DEVNULL,
                              capture_output=True,timeout=2,check=True,creationflags=0x08000000)
        return parse_metrics(result.stdout.decode('utf-8','replace'))
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError,csv.Error):
        return []


class Monitor(QDialog):
    def __init__(self,win):
        super().__init__(win)
        self.t=t=translator(win,TEXT)
        self.setWindowTitle(t('Resource monitor'))
        self.resize(490,min(610,win.screen().availableGeometry().height()-85))
        self.na=t('Not available')
        self.previous=None
        outer=QVBoxLayout(self)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        sheet,col=box('v',(14,10,14,10),10,'sheet')
        scroll.setWidget(sheet)
        outer.addWidget(scroll)
        col.addWidget(label(t('Resource monitor'),'hero',True))
        try:
            runtime=version('onnxruntime')
        except PackageNotFoundError:
            runtime=self.na
        col.addWidget(label(t('CPU runtime'),'tag'))
        col.addWidget(label('ONNX Runtime  ·  '+runtime,'section'))
        col.addWidget(label(t('Logical processors')+'  ·  '+str(os.cpu_count() or self.na),'sub'))
        col.addWidget(rule())
        self.system=label(self.na,'fig')
        self.app=label(self.na,'fig')
        self.ram=label(self.na,'fig')
        for title,field in [(t('System CPU'),self.system),('Pathadin CPU',self.app),
                            (t('System memory')+'  ·  '+t('In use'),self.ram)]:
            block,line=box('h',(10,10,10,10),10,'well')
            line.addWidget(label(title,'section',True),1)
            line.addWidget(field)
            col.addWidget(block)
        col.addWidget(rule())
        col.addWidget(label(t('Hardware readings only. Inference uses the CPU.'),'sub',True))
        self.query=button(t('Read NVIDIA metrics'),fn=self.gpu,role='outline')
        self.query.setEnabled(os.name=='nt')
        col.addWidget(self.query)
        self.graphics=label(self.na if os.name!='nt' else '—','section',True)
        col.addWidget(self.graphics)
        col.addStretch()
        outer.addWidget(button(t('Close'),fn=self.accept,role='main'))
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.update_stats)
        self.update_stats()
        self.timer.start(1250)

    def update_stats(self):
        try:
            cpu,ram=sample()
        except (OSError,AttributeError,RuntimeError):
            cpu=ram=None
        clock=time.monotonic()
        process=time.process_time()
        if self.previous:
            old,start,used=self.previous
            self.system.setText(self.na)
            if cpu and old and cpu[1]>old[1]:
                load=(cpu[0]-old[0])/(cpu[1]-old[1])
                self.system.setText(f'{min(1,max(load,0)):.1%}')
            if clock>start:
                fraction=(process-used)/(clock-start)/(os.cpu_count() or 1)
                self.app.setText(f'{min(1,max(0,fraction)):.1%}')
        self.previous=cpu,clock,process
        self.ram.setText(f'{ram[0]/2**30:.1f} / {ram[1]/2**30:.1f} GiB' if ram else self.na)

    def gpu(self):
        rows=read_nvidia()
        details=[f'{name}\nGPU   {pct or self.na}    ·    VRAM   {mem or self.na}'
                 for name,pct,mem in rows]
        self.graphics.setText('\n\n'.join(details) or self.na)


def show_resources(win):
    dialog=Monitor(win)
    try:
        dialog.exec()
    finally:
        dialog.timer.stop()
        dialog.deleteLater()
