"""Read-only Steam session detection, bounded polling of local /proc.
No BLE, subprocesses, screen capture or network access.
"""
import os, pathlib, time
import external_identity

class Detector:
    def __init__(self, installed, proc='/proc'):
        self.installed = {str(g['id']):g['name'] for g in installed}
        self.proc = pathlib.Path(proc)
        self.cache = {}
        self.uid = os.getuid()
        self.round = 0
        self.external_links = [r for r in external_identity.read() if r['appid'] in self.installed]
        self.gaming_mode = False

    def sample(self):
        fresh = {}; active = {}; self.gaming_mode = False
        self.round += 1
        if self.round % 5 == 0: self.cache.clear()
        for p in self.proc.iterdir():
            if not p.name.isdecimal(): continue
            try:
                if p.stat().st_uid != self.uid: continue
                stat = (p/'stat').read_text(); fields=stat.rsplit(')',1)[1].split()
                if fields[0] in ('Z','X'): continue
                if stat.split('(',1)[1].rsplit(')',1)[0] in ('gamescope','gamescope-wl'):
                    try:
                        args=(p/'cmdline').read_bytes().split(b'\0')
                        if b'-e' in args or b'--steam' in args: self.gaming_mode=True
                    except OSError: pass
                key=(p.name,fields[19])  # PID + starttime, handles PID reuse
                if key in self.cache:
                    aid=self.cache[key]
                else:
                    with (p/'environ').open('rb') as f: raw=f.read(262144)
                    env={k:v for item in raw.split(b'\0') if b'=' in item for k,v in [item.split(b'=',1)] if k in (b'SteamAppId',b'SteamGameId')}
                    ids={v.decode('ascii',errors='ignore') for v in env.values()}-{ '0', '' }
                    # Reject conflicting identifiers, never guess by executable name.
                    aid=next(iter(ids)) if len(ids)==1 else None
                    if not ids and self.external_links:
                        aid=external_identity.match(p,raw,self.external_links)
                fresh[key]=aid
                if aid in self.installed: active.setdefault(aid,[]).append(int(p.name))
            except (OSError,ValueError,IndexError): continue
        self.cache=fresh
        return {aid:(self.installed[aid],len(pids)) for aid,pids in active.items()}

def selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp)
        p=root/'123'; p.mkdir()
        def setproc(start,env):
            (p/'stat').write_text('123 (test game) S '+' '.join(['0']*18+[str(start)]))
            (p/'environ').write_bytes(env)
        setproc(1,b'SteamAppId=42\0SteamGameId=42\0')
        d=Detector([{'id':'42','name':'Test'}],root)
        assert d.sample()=={'42':('Test',1)}
        assert d.sample()=={'42':('Test',1)}
        setproc(2,b'SteamAppId=250820\0'); assert d.sample()=={}
        setproc(3,b'SteamAppId=42\0SteamGameId=99\0'); assert d.sample()=={}
        setproc(4,b'SteamAppId=42\0'); assert d.sample()=={'42':('Test',1)}
        (p/'stat').unlink(); assert d.sample()=={}
if __name__=='__main__': selftest(); print('Monitor: autoteste OK')
