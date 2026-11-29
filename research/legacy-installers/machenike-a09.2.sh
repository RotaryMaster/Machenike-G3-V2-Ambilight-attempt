#!/usr/bin/env bash
set -Eeuo pipefail
exec > >(tee >(wl-copy)) 2>&1
python3 -B - <<'PY'
import pathlib,hashlib, tempfile,os,subprocess,sys,shutil
base=pathlib.Path.home()/'.local/share/machenike-control-v011b'
assert hashlib.sha256((base/'contextual.py').read_bytes()).hexdigest()=='e3c8048f176864029b4254dc4325e22d4c9389870470cb7310de41023bbdfd4d','A09.1 divergente'
code=r'''
"""AMS2 PCARS2 UDP physics adapter; no RGB, no background work."""
import socket,struct,math,time
APPID='1066890'
PORT=5606

def decode(data):
    if len(data) not in (556,559) or data[10:12]!=b'\x00\x02': return None
    participant=struct.unpack_from('<b',data,12)[0]
    if participant<0: return None
    speed=struct.unpack_from('<f',data,36)[0]
    rpm,maximum=struct.unpack_from('<HH',data,40)
    if not math.isfinite(speed) or not 0<=speed<=200 or not 500<=maximum<=30000 or rpm>maximum*1.3: return None
    return dict(participant=participant,rpm=rpm,max_rpm=maximum,speed=speed,ratio=rpm/maximum,sequence=struct.unpack_from('<I',data,4)[0])

class Receiver:
    def __init__(self):
        self.sock=None; self.latest=None; self.last=0; self.high=False; self.peer=None
    def open(self,appid):
        if str(appid).removeprefix('steam:')!=APPID: self.close(); return False
        if self.sock is not None: return True
        sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        try:
            sock.setblocking(False); sock.bind(('0.0.0.0',PORT))
        except OSError:
            sock.close(); return False
        self.sock=sock; return True
    def close(self):
        if self.sock is not None: self.sock.close()
        self.sock=None; self.latest=None; self.last=0; self.high=False; self.peer=None
    def poll(self,appid,now=None):
        now=time.monotonic() if now is None else now
        if str(appid).removeprefix('steam:')!=APPID: self.close(); return None
        if self.sock is None: return None
        for _ in range(32):
            try: data,peer=self.sock.recvfrom(1501)
            except BlockingIOError: break
            except OSError: self.close(); return None
            sample=decode(data)
            if sample is None: continue
            if self.peer is not None and peer!=self.peer and now-self.last<2: continue
            if self.latest is not None and peer==self.peer and now-self.last<2:
                delta=(sample['sequence']-self.latest['sequence'])&0xffffffff
                if not 0<delta<0x80000000: continue
            self.peer=peer; self.latest=sample; self.last=now
        if self.latest is None or now-self.last>1.5:
            self.high=False; return None
        ratio=self.latest['ratio']
        self.high=ratio >= (0.85 if self.high else 0.95)
        return dict(self.latest, near_limit=self.high)

def selftest():
    d=bytearray(559); d[10:12]=b'\x00\x02'; struct.pack_into('<fHH',d,36,30.,7600,8000)
    assert decode(d)['ratio']==.95
    assert decode(d[:40]) is None
    d[11]=1; assert decode(d) is None; d[11]=2
    struct.pack_into('<f',d,36,float('nan')); assert decode(d) is None
    r=Receiver(); assert not r.open('1'); assert r.poll(APPID) is None
    print('[OK] Parser, limites, versao, sessao e ausencia de dados')
if __name__=='__main__': selftest()
'''
compile(code,'ams2_udp.py','exec'); ns={'__name__':'test'};exec(code,ns);ns['selftest']()
p=base/'ams2_udp.py'
if p.exists(): raise SystemExit('Modulo existente; nenhuma alteracao')
fd,tmp=tempfile.mkstemp(dir=base)
try:
 with os.fdopen(fd,'w') as f:f.write(code)
 os.link(tmp,p)
 try: subprocess.run([sys.executable,'-B',str(p)],check=True)
 except BaseException: p.unlink(); raise
finally: pathlib.Path(tmp).unlink(missing_ok=True)
print('=== A09.2a INSTALADA ===\nAdaptador UDP instalado; nenhum socket aberto permanentemente.\nBackend, GUI e RGB intactos.\nRollback: remover somente',p)
PY
