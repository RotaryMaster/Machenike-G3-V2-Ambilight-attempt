"""Steam log notifications are hints, never proof of a game session."""
import ctypes, os, pathlib, struct, time

class SteamWake:
    def __init__(self, home=None):
        self.fd=-1; self.paths=set(); self.files={}; self.home=pathlib.Path(home or pathlib.Path.home())
        try:
            self.lib=ctypes.CDLL(None,use_errno=True)
            self.lib.inotify_init1.argtypes=[ctypes.c_int]; self.lib.inotify_init1.restype=ctypes.c_int
            self.lib.inotify_add_watch.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_uint32]; self.lib.inotify_add_watch.restype=ctypes.c_int
            self.fd=self.lib.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
            self.refresh()
        except (OSError,AttributeError): self.close()
    def refresh(self):
        if self.fd<0:return
        for rel in ('.local/share/Steam/logs','.steam/steam/logs','.var/app/com.valvesoftware.Steam/.local/share/Steam/logs'):
            p=(self.home/rel).resolve()
            if not p.is_dir():continue
            if p not in self.paths and self.lib.inotify_add_watch(self.fd,os.fsencode(p),0x80|0x100|0x400|0x800)>=0:self.paths.add(p)
            f=p/"gameprocess_log.txt"
            if f.is_file() and f not in self.files.values():
                wd=self.lib.inotify_add_watch(self.fd,os.fsencode(f),0x2|0x8|0x400|0x800)
                if wd>=0:self.files[wd]=f
    def drain(self):
        hint=False
        # Bound work per wake even if another program floods the directory.
        for _ in range(4):
            try: data=os.read(self.fd,65536)
            except BlockingIOError:break
            except OSError:self.close();break
            pos=0
            while pos+16<=len(data):
                wd,mask,cookie,n=struct.unpack_from('iIII',data,pos);pos+=16
                name=data[pos:pos+n].split(b'\0',1)[0];pos+=n
                if wd in self.files:hint=True
                if mask & (0x400|0x800|0x8000): self.paths.clear(); self.files.pop(wd,None)
                if name==b'gameprocess_log.txt' or mask&0x4000:hint=True; self.refresh()
        return hint
    def close(self):
        if self.fd>=0:os.close(self.fd);self.fd=-1

class Schedule:
    def __init__(self):self.last=-1e9;self.confirm=False;self.hint=False
    def due(self,now):
        return now-self.last>= (0.5 if self.confirm else 1.0 if self.hint else 3.0)
    def sampled(self,now,confirm):self.last=now;self.confirm=confirm;self.hint=False
    def delay(self,now):return max(0, self.last+(0.5 if self.confirm else 1.0 if self.hint else 3.0)-now)
