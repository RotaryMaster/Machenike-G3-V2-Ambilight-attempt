"""Read-only Linux joystick events. No grabs, output reports or dependencies."""
import os, glob, struct, fcntl, errno, select
from pathlib import Path
from vector_preview import C
# Linux joystick ioctl: _IOR('j', nr, length)
def query(fd,nr,length):
    buf=bytearray(length); fcntl.ioctl(fd,0x80000000 | (length<<16) | (ord('j')<<8) | nr,buf,True); return buf

def candidates():
    for name in sorted(glob.glob('/dev/input/js*')):
        root=Path('/sys/class/input')/Path(name).name/'device'
        try:
            vendor=(root/'id/vendor').read_text().strip().lower(); product=(root/'id/product').read_text().strip().lower(); label=(root/'name').read_text().strip()
        except OSError:continue
        if (vendor,product) in {('045e','028e'),('413d','2131')} or 'machenike' in label.lower() or 'g3v2' in label.lower():
            yield name,label,vendor,product

class LiveInput(C.QObject):
    def __init__(self,preview,status):
        super().__init__(preview); self.preview=preview; self.status=status; self.fd=None; self.notifier=None; self.axes={}; self.keys=set(); self.axmap=[]; self.btnmap=[]; self.enabled=False; self.on_state=None; self.on_key=None; self.device_id=None
        self.frame=C.QTimer(self); self.frame.setSingleShot(True); self.frame.setInterval(33); self.frame.timeout.connect(self.draw)
        self.retry=C.QTimer(self); self.retry.setInterval(2000); self.retry.timeout.connect(self.health_check)
    def set_enabled(self,on):
        self.enabled=on
        if on:self.connect_device()
        else:self.stop(); self.status.setText('Animações desativadas')
    def stop(self):
        self.retry.stop(); self.frame.stop()
        if self.notifier is not None:self.notifier.setEnabled(False); self.notifier.deleteLater(); self.notifier=None
        if self.fd is not None:os.close(self.fd); self.fd=None
        self.axes.clear(); self.keys.clear(); self.draw(); self.preview.reset_input_fade()
    def connect_device(self):
        if not self.enabled or self.fd is not None:return
        choices=list(candidates())
        physical=[]; virtual=[]
        for choice in choices:
            root=Path('/sys/class/input')/Path(choice[0]).name/'device'
            try:
                resolved=root.resolve(strict=True)
                if '/devices/virtual/' in str(resolved):
                    if choice[2:]==('045e','028e') and (root/'id/version').read_text().strip()=='0001':virtual.append(choice)
                else:physical.append(choice)
            except OSError:continue
        if len(physical)!=1:
            self.status.setText('Nenhum controle físico compatível' if not physical else 'Mais de um controle físico compatível; seleção ambígua.')
            self.retry.start(); return
        options=physical+ (virtual if len(virtual)==1 and physical[0][2:]==('045e','028e') else [])
        fd=None; error=None
        for name,label,vendor,product in options:
            try:
                fd=os.open(name,os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC)
                self.axmap=list(query(fd,0x32,64)); self.btnmap=list(struct.unpack('=512H',query(fd,0x34,1024)))
                break
            except OSError as e:
                error=e
                if fd is not None:os.close(fd); fd=None
        if fd is None:
            self.status.setText('Entrada indisponível: '+str(error)); self.retry.start(); return
        self.device_id=f"{vendor}:{product}:{label}" + (":virtual" if (name,label,vendor,product) in virtual else ""); self.fd=fd; self.source_path=name; self.source_identity=self.identity(name); self.retry.start(); self.notifier=C.QSocketNotifier(fd,C.QSocketNotifier.Type.Read,self); self.notifier.activated.connect(self.receive)
        self.status.setText(f'Entrada ativa: {label} ({vendor}:{product}) · {name} · somente leitura')
    @staticmethod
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
    def receive(self,*_):
        if self.fd is None:return
        try:
            data=os.read(self.fd,4096)
            if not data:raise OSError(errno.ENODEV,'Controle desconectado')
            for _,value,typ,num in struct.iter_unpack('=IhBB',data):
                typ_raw=typ; typ &= 0x7f
                if typ==2 and num<len(self.axmap):self.axes[self.axmap[num]]=value
                elif typ==1 and num<len(self.btnmap):
                    code=self.btnmap[num]
                    if value:
                        self.keys.add(code)
                        if not (typ_raw & 0x80) and self.on_key:self.on_key(code)
                    else:self.keys.discard(code)
            if not self.frame.isActive():self.frame.start()
        except BlockingIOError:pass
        except (OSError,struct.error):
            self.stop(); self.status.setText('Controle desconectado; aguardando reconexão'); self.retry.start()
    def draw(self):
        self.preview.set_input(dict(self.axes),set(self.keys))
        if self.on_state:self.on_state(dict(self.axes),set(self.keys))
