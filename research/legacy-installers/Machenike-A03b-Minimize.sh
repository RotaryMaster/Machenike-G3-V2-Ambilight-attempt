#!/usr/bin/env bash
set -euo pipefail
python3 - <<'PY'
import pathlib,hashlib,os,shutil,tempfile,subprocess,signal,time
home=pathlib.Path.home(); p=home/'.local/share/machenike-control-v012a32/qt_app.py'; launcher=home/'.local/bin/machenike-control-compact'
s=p.read_text()
if hashlib.sha256(p.read_bytes()).hexdigest()!='40070ed4fb0da64b6618c6a631b8cc647993de011fd802616a65b9aab2c482c2':raise SystemExit('Versão diferente da A03 auditada; nada alterado.')
def replace(a,b):
    global s
    if s.count(a)!=1:raise RuntimeError('Âncora inesperada: '+a)
    s=s.replace(a,b,1)
replace('    def sync_activity(self):\n        active=self.isVisible() and not self.isMinimized() and not self.closing', '''    def sync_activity(self,*_):
        handle=self.windowHandle()
        native_minimized=handle is not None and (handle.visibility()==G.QWindow.Visibility.Minimized or handle.windowState()==C.Qt.WindowState.WindowMinimized)
        active=self.isVisible() and not self.isMinimized() and not native_minimized and not self.closing''')
replace('        if hasattr(self,\'timer\') and e.type()==C.QEvent.Type.WindowStateChange:self.sync_activity()', '''        if hasattr(self,'timer') and e.type()==C.QEvent.Type.WindowStateChange:
            self.sync_activity(); C.QTimer.singleShot(0,self.sync_activity)''')
replace("        if hasattr(self,'timer'):self.sync_activity()\n    def navigate", '''        if hasattr(self,'timer'):
            handle=self.windowHandle()
            if handle is not None and getattr(self,'activity_handle',None) is not handle:
                self.activity_handle=handle
                handle.visibilityChanged.connect(self.sync_activity)
                handle.windowStateChanged.connect(self.sync_activity)
            self.sync_activity(); C.QTimer.singleShot(0,self.sync_activity)
    def navigate''')
compile(s,str(p),'exec')
subprocess.run(['systemctl','--user','is-active','--quiet','machenike-control.service'],check=True)
root=home/'.local/state/machenike-control/backups';root.mkdir(parents=True,exist_ok=True)
backup=pathlib.Path(tempfile.mkdtemp(prefix='A03b-',dir=root));shutil.copy2(p,backup/p.name); print('Backup:',backup,flush=True)
def launch():
    with (backup/'gui.log').open('ab') as log:return subprocess.Popen([str(launcher)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
def atomic(data):
    fd,name=tempfile.mkstemp(dir=p.parent,prefix='.a03b-')
    try:
        with os.fdopen(fd,'wb') as f:f.write(data)
        os.chmod(name,0o600);os.replace(name,p)
    finally:
        if os.path.exists(name):os.unlink(name)
pids=[]
for proc in pathlib.Path('/proc').iterdir():
    if not proc.name.isdecimal():continue
    try:
        if proc.stat().st_uid==os.getuid() and os.fsencode(str(p)) in (proc/'cmdline').read_bytes().split(b'\0'):
            os.kill(int(proc.name),signal.SIGTERM);pids.append(proc)
    except (FileNotFoundError,PermissionError,ProcessLookupError):pass
for _ in range(50):
    alive=[]
    for proc in pids:
        try:
            if (proc/'stat').read_text().rsplit(')',1)[1].split()[0]!='Z':alive.append(proc)
        except FileNotFoundError:pass
    if not alive:break
    time.sleep(.1)
else:raise SystemExit('GUI não encerrou; código intacto.')
child=None
try:
    atomic(s.encode());child=launch();time.sleep(3)
    if child.poll() is not None:raise RuntimeError('GUI encerrou; consulte gui.log')
except BaseException:
    if child and child.poll() is None:child.terminate();child.wait(timeout=5)
    atomic((backup/p.name).read_bytes());launch();raise
print('A03b aplicada. GUI PID:',child.pid,'; backend intacto.')
PY
