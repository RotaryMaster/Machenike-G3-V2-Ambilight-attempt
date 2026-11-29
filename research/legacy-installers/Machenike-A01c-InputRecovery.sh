#!/usr/bin/env bash
set -euo pipefail
python3 - <<'PY'
import os, pathlib, hashlib, subprocess, tempfile, shutil, signal, time
home=pathlib.Path.home(); root=home/'.local/share/machenike-control-v012a32'; p=root/'live_input.py'; gui=root/'qt_app.py'; launcher=home/'.local/bin/machenike-control-compact'
s=p.read_text()
if hashlib.sha256(p.read_bytes()).hexdigest()!='ac75b6f6ce6d4b2598f0ff1962e1e79d772ce16661e9d8d775e7bcb928bcf771':
    raise SystemExit('Versão diferente de A01b; nenhum arquivo alterado.')
def replace(a,b):
    global s
    if s.count(a)!=1:raise RuntimeError('Âncora inesperada: '+a)
    s=s.replace(a,b,1)
replace('import os, glob, struct, fcntl, errno','import os, glob, struct, fcntl, errno, select')
replace('self.retry.timeout.connect(self.connect_device)','self.retry.timeout.connect(self.health_check)')
replace('self.fd=fd; self.retry.stop(); self.notifier=', 'self.fd=fd; self.source_path=name; self.source_identity=self.identity(name); self.retry.start(); self.notifier=')
replace('    def receive(self,*_):','''    @staticmethod
    def identity(name):
        try:
            st=os.stat(name)
            return (st.st_dev,st.st_ino,st.st_rdev,str((Path('/sys/class/input')/Path(name).name/'device').resolve(strict=True)))
        except OSError:return None
    def health_check(self):
        if not self.enabled:return
        if self.fd is None:self.connect_device(); return
        try:
            current=self.identity(self.source_path)
            st=os.fstat(self.fd)
            if current is None or current!=self.source_identity or current[:3]!=(st.st_dev,st.st_ino,st.st_rdev) or not os.access(self.source_path,os.R_OK):
                raise OSError(errno.ENODEV,'Entrada substituída ou acesso revogado')
            poll=select.poll(); poll.register(self.fd,select.POLLIN|select.POLLERR|select.POLLHUP|select.POLLNVAL)
            events=poll.poll(0)
            if any(mask & (select.POLLERR|select.POLLHUP|select.POLLNVAL) for _,mask in events):raise OSError(errno.ENODEV,'Entrada inválida')
            if self.notifier is None:raise OSError(errno.ENODEV,'Notificador ausente')
            if not self.notifier.isEnabled():self.notifier.setEnabled(True)
            if any(mask & select.POLLIN for _,mask in events):self.receive()
        except OSError as e:
            print('A01c: recuperando entrada:',e,flush=True)
            self.stop()
            if self.enabled:self.connect_device()
    def receive(self,*_):''')
compile(s,str(p),'exec')
subprocess.run(['systemctl','--user','is-active','--quiet','machenike-control.service'],check=True)
backuproot=home/'.local/state/machenike-control/backups';backuproot.mkdir(parents=True,exist_ok=True)
backup=pathlib.Path(tempfile.mkdtemp(prefix='A01c-',dir=backuproot)); shutil.copy2(p,backup/p.name)
print('Backup:',backup,flush=True)
def launch():
    with (backup/'gui.log').open('ab') as log:return subprocess.Popen([str(launcher)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
for proc in pathlib.Path('/proc').iterdir():
    if not proc.name.isdigit():continue
    try:
        if proc.stat().st_uid==os.getuid() and os.fsencode(str(gui)) in (proc/'cmdline').read_bytes().split(b'\0'):
            os.kill(int(proc.name),signal.SIGTERM)
            for _ in range(50):
                if not proc.exists():break
                time.sleep(.1)
            else:raise SystemExit('GUI não encerrou; código intacto.')
    except (FileNotFoundError,ProcessLookupError,PermissionError):pass
try:
    tmp=p.with_suffix('.a01c');tmp.write_text(s);tmp.chmod(0o600);os.replace(tmp,p)
    child=launch();time.sleep(3)
    if child.poll() is not None:raise RuntimeError('GUI encerrou; consulte gui.log')
except BaseException:
    shutil.copy2(backup/p.name,p);launch();raise
print('A01c aplicada. GUI PID:',child.pid,'; backend intacto.')
PY
