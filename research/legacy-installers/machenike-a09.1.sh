#!/usr/bin/env bash
set -Eeuo pipefail
if command -v wl-copy >/dev/null; then exec > >(tee >(wl-copy)) 2>&1; fi
python3 -B -u - <<'PY'
import pathlib, tempfile, os, subprocess, hashlib, time
base=pathlib.Path.home()/'.local/share/machenike-control-v011b'
target=base/'contextual.py'
print('=== A09.1 - MOTOR CONTEXTUAL / SEM ESCRITA RGB ===')
assert (base/'service.py').is_file() and (base/'rgb.py').is_file(), 'Instalacao nao encontrada'
source=r'''"""Pure contextual state machine. No I/O, threads, timers or hardware access."""
import math
import re

# priority, minimum confidence, maximum lifetime (seconds), RGB override, effect, brightness cap
RULES={
    'safe': (10,.8,15,None,1,55),
    'paused': (20,.9,15,None,0,25),
    'combat': (30,.85,5,'FF4820',0,80),
    'critical': (40,.95,3,'FF1828',1,85),
    'death': (50,.98,3,'8F162B',0,60),
}

class ContextEngine:
    def __init__(self, min_interval=1.5):
        if not math.isfinite(min_interval) or min_interval<1:
            raise ValueError('intervalo invalido')
        self.interval=min_interval
        self.session=None
        self.base=None
        self.events={}
        self.last=None
        self.last_at=-math.inf
        self.clock=-math.inf

    def _time(self,now):
        if not math.isfinite(now) or now<self.clock:
            raise ValueError('tempo monotonic invalido')
        self.clock=now

    def begin(self,session,profile,now):
        self._time(now)
        if self.session is not None:
            raise RuntimeError('encerre sessao anterior')
        if not isinstance(session,str) or not session:
            raise ValueError('sessao invalida')
        p=dict(profile)
        p['flags']=list(p.get('flags',[]))
        if not re.fullmatch('[0-9A-Fa-f]{6}',str(p.get('hex',''))):
            raise ValueError('cor invalida')
        if not isinstance(p.get('brightness'),int) or not 0<=p['brightness']<=100:
            raise ValueError('brilho invalido')
        if p.get('effect') not in (0,1):
            raise ValueError('efeito invalido')
        self.session=session; self.base=p; self.events.clear()
        self.last=self._signature(p); self.last_at=now

    def event(self,session,kind,confidence,ttl,now):
        self._time(now)
        if session!=self.session or self.session is None or kind not in RULES:
            return False
        _,minimum,maximum,*_=RULES[kind]
        if not math.isfinite(confidence) or not minimum<=confidence<=1:
            return False
        if not math.isfinite(ttl) or ttl<=0:
            return False
        self.events[kind]=now+min(ttl,maximum)
        return True

    def clear(self,session,kind,now):
        self._time(now)
        if session==self.session:self.events.pop(kind,None)

    @staticmethod
    def _signature(p):
        return tuple((k,p.get(k)) for k in ('hex','brightness','effect','speed'))+tuple(sorted(p['flags']))

    def desired(self,now):
        self._time(now)
        if self.session is None:return None
        self.events={k:t for k,t in self.events.items() if t>now}
        p=dict(self.base,flags=list(self.base['flags']))
        if not self.events:return p
        kind=max(self.events,key=lambda k:RULES[k][0])
        _,_,_,color,effect,cap=RULES[kind]
        # Respect profile flags; no implicit brightness/effect enablement.
        if color and 'apply' in p['flags']:p['hex']=color
        if 'brightness' in p['flags']:p['brightness']=min(p['brightness'],cap)
        if 'breathing' in p['flags']:p['effect']=effect
        return p

    def propose(self,now):
        p=self.desired(now)
        if p is None or now-self.last_at<self.interval or self._signature(p)==self.last:return None
        return p

    def acknowledge(self,profile,now):
        self._time(now)
        if self.session is None:raise RuntimeError('sem sessao')
        self.last=self._signature(profile); self.last_at=now

    def end(self,now):
        self._time(now)
        # Actual hardware restoration belongs to existing session owner.
        self.session=None; self.base=None; self.events.clear(); self.last=None


def selftest():
    p=dict(hex='123456',brightness=75,effect=0,speed=1000,flags=['apply','brightness','breathing'])
    e=ContextEngine(); e.begin('steam:42',p,0)
    assert e.propose(2) is None
    assert not e.event('steam:99','combat',1,5,2)
    assert not e.event('steam:42','combat',.5,5,2)
    assert e.event('steam:42','combat',.9,5,2)
    out=e.propose(2); assert out['hex']=='FF4820'; e.acknowledge(out,2)
    assert e.propose(3) is None
    assert e.event('steam:42','critical',1,999,3)
    out=e.propose(3.5); assert out['hex']=='FF1828'; e.acknowledge(out,3.5)
    out=e.propose(6); assert out['hex']=='FF4820'; e.acknowledge(out,6)
    assert e.propose(7) is None
    out=e.propose(7.5); assert out==p; e.acknowledge(out,7.5)
    assert e.propose(9) is None
    e.end(10); assert e.propose(11) is None
    e.begin('steam:43',dict(p,flags=['apply']),12)
    assert e.event('steam:43','critical',1,3,14)
    out=e.propose(14); assert out['effect']==0 and out['brightness']==75
    assert p['hex']=='123456'
    print('[OK] Prioridade, confianca, expiracao, intervalo, deduplicacao, sessao e flags')

if __name__=='__main__':selftest()
'''
ns={'__name__':'candidate'}; exec(compile(source,str(target),'exec'),ns); ns['selftest']()
if target.exists():
    if target.read_text()!=source: raise RuntimeError('Modulo existente diferente; nenhuma alteracao')
    print('[OK] Ja instalado')
else:
    fd,tmp=tempfile.mkstemp(dir=base)
    try:
        with os.fdopen(fd,'w') as f:f.write(source); f.flush(); os.fsync(f.fileno())
        os.chmod(tmp,0o600)
        os.link(tmp,target)
    finally:os.unlink(tmp)
    try:subprocess.run(['/usr/bin/python3','-B',str(target)],check=True)
    except BaseException:target.unlink(); raise
print('=== A09.1 INSTALADA ===')
print('Modulo:',target)
print('SHA256:',hashlib.sha256(target.read_bytes()).hexdigest())
print('Backend e GUI alterados/reiniciados: NAO')
print('Comandos RGB / rede / timers / threads: 0')
print('Rollback: remover somente',target)
PY
