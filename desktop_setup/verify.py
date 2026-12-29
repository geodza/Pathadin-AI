"""Build and run only a redirected, registry-free test installer inside a temporary folder."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
TITLE = 'Pathadin Workspace 0.5.1'


def files(base, exclude_setup=False):
    items = {}
    for p in base.rglob('*'):
        if p.is_symlink() or getattr(p,'is_junction',lambda:False)():
            raise ValueError(f'Unexpected link {p}')
        relative = p.relative_to(base)
        if exclude_setup and relative.parts[0] == '.setup':
            continue
        if p.is_file():
            with p.open('rb') as stream:
                items[relative] = hashlib.file_digest(stream, 'sha256').digest()
    return items


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def verify(compiler,stage,root):
    script = HERE / 'Workspace.iss'
    check(os.name=='nt' and compiler.name.casefold()=='iscc.exe', 'Use Inno Setup 7 on Windows.')
    check(root.name.startswith('workspace-qa-') and not list(root.iterdir()), 'Use a fresh scratch directory.')
    check(not any(c in str(root) for c in "{}'"), 'Choose a simple local scratch path.')
    check(not root.is_relative_to(stage) and not stage.is_relative_to(root), 'Keep the payload separate.')
    expected = files(stage)
    check(Path('Pathadin Workspace.exe') in expected, 'Expected the extracted application.')
    check(Path('app/object_count.py') in expected, 'Missing the native object counting module.')
    home = root / 'User'
    home.mkdir()
    target = home / 'Programs' / TITLE
    temp = root / 'Temp'
    temp.mkdir()
    start = home / 'TestLinks' / 'Programs' / (TITLE + '.lnk')
    desktop = home / 'TestLinks' / 'Desktop' / (TITLE + '.lnk')
    env = dict(os.environ, TEMP=str(temp), TMP=str(temp), USERPROFILE=str(home),
               APPDATA=str(home), LOCALAPPDATA=str(home), HOME=str(home), PUBLIC=str(home),
               PATHADIN_WORKSPACE_HOME=str(home/'WorkspaceData'))
    for path in (start,desktop):
        path.parent.mkdir(parents=True)
    sentinel = home / 'Pathadin AI' / 'data' / 'keep.txt'
    sentinel.parent.mkdir(parents=True)
    sentinel.write_bytes(b'old release')
    previous = home / 'Programs' / 'Pathadin Workspace 0.5' / 'Pathadin Workspace.exe'
    previous.parent.mkdir(parents=True)
    previous.write_bytes(b'previous preview')
    proc = dict(cwd=root, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    flags = [str(compiler),'--no-ide-signtools','--define=Testing',
             f'--define=Scratch={root}',f'--define=Stage={stage}',f'--output-dir={root}']
    pre = subprocess.run([*flags,'--preprocess',str(script)],check=True,**proc).stdout
    plan = pre.decode('utf-8-sig',errors='replace')
    for literal in ('CreateUninstallRegKey=no','OutputBaseFilename=Workspace-QA',
                    'PrivilegesRequired=lowest','DefaultDirName='+str(target),
                    'AppVersion=0.5.1','VersionInfoVersion=0.5.1.0',
                    'AppId={{D0DEF7D2-727E-4C0D-8DEA-878B82EF910D}'):
        check(literal in plan, f'Missing QA setting {literal}')
    for constant in ('[run]','[uninstallrun]','[registry]','[installdelete]','[uninstalldelete]',
                     '{localappdata}','{userdesktop}','{userprograms}','{commonprograms}','{commondesktop}'):
        check(constant not in plan.lower(), 'Unexpected non-isolated setting '+constant)
    links = [line for line in plan.splitlines() if 'Filename: "{app}' in line]
    check(len(links)==2 and all(str(home/'TestLinks') in row for row in links),'Shortcuts outside QA.')
    print('QA script targets isolated paths. Compiling test variant.',flush=True)
    built = subprocess.run([*flags,'--no-compression','--quiet',str(script)],**proc)
    check(not built.returncode,repr(built.stderr[-1000:]))
    installer = root / 'Workspace-QA.exe'
    uninstaller = target / '.setup' / 'unins000.exe'

    def invoke(exe,step,*extra,should_fail=False):
        check(exe in (installer,uninstaller) and exe.resolve().is_relative_to(root),'QA paths only.')
        log = root / (step+'.log')
        cmd = [str(exe),'/SP-','/VERYSILENT','/NORESTART','/SUPPRESSMSGBOXES',f'/LOG={log}',*extra]
        print(step,flush=True)
        res = subprocess.run(cmd,**proc)
        if bool(res.returncode)!=should_fail:
            print(log.read_text(encoding='utf-8-sig',errors='replace')[-1700:] if log.exists() else res.stderr)
            raise RuntimeError(f'{step} exited with code {res.returncode}')
        if exe==uninstaller:
            deadline = time.monotonic()+35
            while exe.exists() and time.monotonic()<deadline:
                time.sleep(.15)
            check(not exe.exists(), 'Test uninstaller did not finish.')

    target.mkdir()
    marker = target / 'keep.txt'
    marker.write_bytes(b'not installer content')
    invoke(installer,'Occupied', '/LANG=english',should_fail=True)
    check(list(target.iterdir())==[marker] and marker.read_bytes()==b'not installer content',
          'Occupied folder changed.')
    marker.unlink()
    target.rmdir()
    check(not start.exists() and not desktop.exists(), 'Unexpected shortcut created.')
    invoke(installer,'Redirect', '/LANG=german',f'/DIR={home / "Wrong"}',should_fail=True)
    check(not (home/'Wrong').exists() and not target.exists(),'Directory override accepted.')
    start.write_bytes(b'preserve existing start menu link')
    invoke(installer,'Install', '/LANG=russian','/TASKS=desktopicon')
    check(files(target,True)==expected, 'Installed application differs from the payload.')
    print(f'{len(expected)} application files matched individual SHA-256 digests.',flush=True)
    check(start.read_bytes()==b'preserve existing start menu link','Start link overwritten.')
    check(desktop.is_file() and desktop.stat().st_size>64, 'Desktop link missing.')
    check(uninstaller.is_file(),'QA uninstaller missing.')
    check(not (home/'WorkspaceData').exists(),'Application data created.')
    marker.write_bytes(b'local file')
    invoke(installer,'SecondInstall','/LANG=italian',should_fail=True)
    invoke(uninstaller,'Remove')
    check(not desktop.exists() and start.read_bytes()==b'preserve existing start menu link',
          'Incorrect shortcut cleanup.')
    check(files(target)=={Path('keep.txt'):hashlib.sha256(b'local file').digest()},
          'Unmanaged files lost or installed files left behind.')
    marker.unlink()
    target.rmdir()
    start.unlink()
    invoke(installer,'DefaultInstall','/LANG=spanish')
    check(start.is_file() and not desktop.exists(),'Unexpected default shortcut behavior.')
    invoke(uninstaller,'DefaultRemove')
    check(not start.exists() and not desktop.exists(),'Installer shortcuts not removed.')
    check(sentinel.read_bytes()==b'old release', 'Old application data changed.')
    check(previous.read_bytes()==b'previous preview', 'Old desktop preview changed.')
    check(not (home/'WorkspaceData').exists(),'Workspace data created.')
    print('PASS. Only the test variant ran. The application was not launched.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('compiler',type=Path)
    parser.add_argument('stage',type=Path)
    parser.add_argument('--scratch',type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='workspace-qa-',dir=args.scratch) as root:
        verify(args.compiler.resolve(strict=True),args.stage.resolve(strict=True),Path(root).resolve())
