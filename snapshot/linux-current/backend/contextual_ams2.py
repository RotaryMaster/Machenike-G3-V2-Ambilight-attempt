import time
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
