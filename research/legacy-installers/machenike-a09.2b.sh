#!/usr/bin/env bash
set -Eeuo pipefail
if command -v wl-copy >/dev/null; then exec > >(tee >(wl-copy)) 2>&1; fi
python3 -B -u - <<'PY'
import ast, pathlib, os, sys, tempfile, shutil, subprocess, time
H=pathlib.Path.home(); B=H/'.local/share/machenike-control-v011b'; S=H/'.local/state/machenike-control'; P=B/'service.py'; M=B/'contextual_ams2.py'; U='machenike-control.service'
print('=== A09.2b - TELEMETRIA INTEGRADA / SHADOW SEM RGB ===')
def run(*a): return subprocess.run(a,check=True)
assert not M.exists(), 'Modulo ja existe'
sys.path.insert(0,str(B)); import games,monitor,ams2_udp,contextual
run('systemctl','--user','is-active','--quiet',U)
assert not monitor.Detector(games.scan()).sample(), 'Feche os jogos'
assert not list(S.glob('*.auto.json')), 'Restauracao pendente'
old=P.read_text(); tree=ast.parse(old)
engine=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Engine')
tick=next(n for n in engine.body if isinstance(n,ast.FunctionDef) and n.name=='tick')
assert len(tick.args.args)==1 and not tick.decorator_list
assert 'self.active' in ast.get_source_segment(old,tick)
assert 'self.owner' in ast.get_source_segment(old,tick)
assert 'def main' in old
module='''import time
import ams2_udp
import contextual

APPID='steam:'+ams2_udp.APPID
# Shadow mode: no Bluetooth, no profile reads/writes, no RGB operations.
class Bridge:
    def __init__(self,receiver=None,clock=time.monotonic,logger=print):
        self.r=receiver if receiver is not None else ams2_udp.Receiver()
        self.clock=clock; self.log=logger; self.state=None; self.retry=0
        self.engine=contextual.ContextEngine()
    def report(self,state):
        if state!=self.state:
            self.state=state; self.log('A09 AMS2 shadow: '+state,flush=True)
    def close(self):
        self.r.close()
        if self.engine.session is not None:self.engine.end(self.clock())
        if self.state is not None:self.report('inativo'); self.state=None
        self.retry=0
    def tick(self,active,enabled,blocked=False):
        if not enabled or blocked or not isinstance(active,dict) or len(active)!=1 or str(next(iter(active))).removeprefix('steam:')!=ams2_udp.APPID:
            if self.state is not None or self.r.sock is not None:self.close()
            return
        now=self.clock()
        if self.r.sock is None:
            if now<self.retry:return
            self.retry=now+15
            if not self.r.open(APPID):self.report('porta UDP indisponivel'); return
            self.report('aguardando UDP')
        sample=self.r.poll(APPID,now)
        if sample is None:
            if self.engine.session is not None:self.engine.end(now)
            self.report('aguardando UDP'); return
        if self.engine.session is None:
            # Synthetic base for shadow validation only; never sent to controller.
            self.engine.begin(APPID,dict(hex='00BFEF',brightness=75,effect=0,speed=1000,flags=['apply','brightness','breathing']),now)
        # RPM is a distinct state, not combat or critical health.
        self.report('RPM alto' if sample['near_limit'] else 'telemetria recebida')
    def selftest():pass

def selftest():
    class R:
        sock=None; sample=None
        def open(self,appid):self.sock=True; return True
        def close(self):self.sock=None
        def poll(self,appid,now):return self.sample
    r=R(); logs=[]; b=Bridge(r,lambda:10,lambda s,**kw:logs.append(s))
    b.tick({},True); assert r.sock is None
    b.tick({APPID:[]},True); assert r.sock and b.state=='aguardando UDP'
    r.sample={'near_limit':True}; b.tick({APPID:[]},True); assert b.state=='RPM alto'
    n=len(logs); b.tick({APPID:[]},True); assert len(logs)==n
    b.tick({APPID:[]},False); assert r.sock is None and b.engine.session is None
    b.tick({'steam:123':[]},True); assert r.sock is None
    print('[OK] Ativacao por jogo, expiração, fechamento, deduplicacao')
if __name__=='__main__':selftest()
'''
# Preserve original tick body; add a guarded hook after it, even on early return.
lines=old.splitlines(keepends=True); i=tick.lineno-1
assert lines[i].strip()=='def tick(self):', 'Ancora tick divergente'
lines[i]=lines[i].replace('def tick(self):','def _a092b_original_tick(self):')
wrapper='''    def tick(self):
        try:
            return self._a092b_original_tick()
        finally:
            try:
                if not hasattr(self,'_a092b_bridge'):
                    import contextual_ams2
                    self._a092b_bridge=contextual_ams2.Bridge()
                self._a092b_bridge.tick(self.active,self.enabled,self.blocked)
            except Exception as exc:
                if not getattr(self,'_a092b_failed',False):
                    print('A09 shadow desativado:',exc,flush=True)
                self._a092b_failed=True
                if hasattr(self,'_a092b_bridge'):
                    try:self._a092b_bridge.close()
                    except Exception:pass

'''
# Do not retry unexpected internal failures every tick.
wrapper=wrapper.replace("if not hasattr(self,'_a092b_bridge'):","if getattr(self,'_a092b_failed',False):\n                    return_shadow=False\n                else:\n                    return_shadow=True\n                if return_shadow and not hasattr(self,'_a092b_bridge'):").replace('                self._a092b_bridge.tick(self.active,self.enabled,self.blocked)','                if return_shadow:self._a092b_bridge.tick(self.active,self.enabled,self.blocked)')
lines[i:i]=[wrapper]; new=''.join(lines)
compile(new,str(P),'exec'); ns={'__name__':'test'};exec(compile(module,str(M),'exec'),ns);ns['selftest']()
# Test exact wrapper with fake engine, no real hardware.
t=ast.parse(new); c=next(n for n in t.body if isinstance(n,ast.ClassDef) and n.name=='Engine'); w=next(n for n in c.body if isinstance(n,ast.FunctionDef) and n.name=='tick'); env={};exec(compile(ast.Module(body=[w],type_ignores=[]),'<wrapper>','exec'),env)
class Fake:
    active={};enabled=True;blocked=False;_a092b_failed=True
    def _a092b_original_tick(self):return 42
assert env['tick'](Fake())==42
S.joinpath('backups').mkdir(parents=True,exist_ok=True); backup=pathlib.Path(tempfile.mkdtemp(prefix='A09.2b-',dir=S/'backups'));shutil.copy2(P,backup/'service.py')
def atomic(p,s):
    fd,t=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:f.write(s);f.flush();os.fsync(f.fileno())
        if p.exists():shutil.copymode(p,t)
        os.replace(t,p)
    finally:pathlib.Path(t).unlink(missing_ok=True)
changed=False
try:
    run('systemctl','--user','stop',U)
    assert P.read_text()==old and not M.exists()
    changed=True;atomic(M,module);atomic(P,new)
    run(sys.executable,'-B',str(M));run('systemctl','--user','start',U);time.sleep(4);run('systemctl','--user','is-active','--quiet',U)
except BaseException:
    run('systemctl','--user','stop',U)
    if changed:atomic(P,old);M.unlink(missing_ok=True)
    run('systemctl','--user','start',U);raise
print('=== A09.2b INSTALADA ===\nModo observacao; RGB intacto; backend reiniciado; GUI preservada.\nBackup:',backup)
PY
