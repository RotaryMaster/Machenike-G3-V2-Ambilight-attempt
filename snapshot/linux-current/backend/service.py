#!/usr/bin/env python3
import os, socket, time, json, fcntl, pathlib, hashlib, traceback, signal
import app, games, monitor, rgb
import select, fastwake
STATE=app.STATE
PREF=STATE/'automation-v011b.json'
STATUS=STATE/'service-v011b-status.json'
SOCK=pathlib.Path(os.environ.get('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}'))/'machenike-control-v011b.sock'

def values(d):
    v={}
    if 'apply' in d['flags']: v['apply']=bytes.fromhex(d['hex'])
    if 'brightness' in d['flags']: v['brightness']=round(d['brightness']*255/100)
    if 'breathing' in d['flags']: v['breathing']=d['effect']==1
    if 'speed' in d['flags']: v['speed']=d['speed']
    if not v: raise ValueError('Perfil vazio')
    rgb.combined(bytes(6),v); return v

def pending(): return list(STATE.glob('*.auto.json'))

def restore():
    files=pending()
    if not files: return None,'Nenhum backup automático pendente.'
    mac=app.load_json(app.CACHE,{}).get('mac','')
    if not app.MAC.fullmatch(mac) or len(files)!=1 or files[0].name!=hashlib.sha256(mac.encode()).hexdigest()+'.auto.json':
        raise RuntimeError('Backup não corresponde ao endereço validado; preservado.')
    # Never redirect a pending restoration to a different controller.
    return rgb.operate(app.TOOLS,mac,'auto_restore',{})

RETRY_DELAYS=(5,15,30,60,120,300)
POLICY=STATE/'lighting-policy-a03.json'
VISIBILITY=SOCK.parent/'machenike-a03-visible'
MODES=('normal','games','games_gui')
def policy_pending(): return list(STATE.glob('*.policy.json'))
def gui_visible():
    try:
        for f in VISIBILITY.glob('*.json'):
            try:
                pid=int(f.stem); data=json.loads(f.read_text()); p=pathlib.Path('/proc')/str(pid)
                if p.stat().st_uid!=os.getuid(): continue
                fields=(p/'stat').read_text().rsplit(')',1)[1].split()
                if fields[0] not in ('Z','X') and fields[19]==data['start']: return True
            except (OSError,ValueError,KeyError,IndexError,TypeError): continue
    except OSError: pass
    return False

class ReconnectEvents:
    # Kernel uevents, read-only; no udev daemon dependency or BLE polling.
    def __init__(self):
        self.sock=None; self.deadline=None
        try:
            self.sock=socket.socket(socket.AF_NETLINK,socket.SOCK_DGRAM,15)
            self.sock.bind((0,1)); self.sock.setblocking(False)
        except OSError as exc:
            if self.sock is not None: self.sock.close()
            self.sock=None; print('A05b: uevents indisponíveis:',exc,flush=True)
    @staticmethod
    def matches(raw):
        env=dict(x.split(b'=',1) for x in raw.split(b'\0') if b'=' in x)
        if env.get(b'ACTION')!='add'.encode(): return False
        sub=env.get(b'SUBSYSTEM'); name=env.get(b'NAME',env.get(b'HID_NAME',b'')).lower()
        prod=env.get(b'PRODUCT',b'').lower().split(b'/')
        hid=env.get(b'HID_ID',b'').lower().split(b':')
        if sub==b'usb' and len(prod)==3:
            return prod[:2]==[b'413d',b'2131'] and env.get(b'DEVTYPE')==b'usb_device'
        if sub==b'input' and len(prod)==4:
            try: ids=tuple(int(v,16) for v in prod[1:3])
            except ValueError: return False
            return ids==(0x413d,0x2131) or (ids==(0x45e,0x28e) and b'zhixu' in name)
        if sub==b'hid' and len(hid)==3:
            try: ids=tuple(int(v,16) for v in hid[1:])
            except ValueError: return False
            return ids==(0x413d,0x2131) or (ids==(0x45e,0x28e) and b'zhixu' in name)
        return False
    def drain(self):
        for _ in range(64):
            try: raw,addr=self.sock.recvfrom(16384)
            except BlockingIOError: break
            except OSError: break
            if addr[0]==0 and self.matches(raw): self.deadline=time.monotonic()+1.0
    def close(self):
        if self.sock is not None: self.sock.close()

class Engine:
    def __init__(self):
        self.enabled=bool(app.load_json(PREF,{'enabled':True})['enabled']); self.active={}; self.owner=None; self.candidate=None; self.samples=0; self.attempted=None; self.blocked=False; self.detail='Iniciado'; self.count=0; self.ms=0; self.detector=None; self.refresh=0
        self.retry_at=0; self.retry_count=0; self.retry_mode=None
        self.policy=app.load_json(POLICY,{}).get('mode','normal')
        if self.policy not in MODES: self.policy='normal'
        self.policy_off_confirmed=False; self.policy_revision=0; self.gaming_mode=False; self.reconnect_target=None
        self.game_catalog={}
        self.automatic_key=None
        self.automatic_data=None
    def publish(self):
        app.save_json(STATUS,dict(gaming_mode=self.gaming_mode,policy=self.policy,policy_pending=bool(policy_pending()),policy_revision=self.policy_revision,enabled=self.enabled,sessions=self.active,owner=self.owner,pending=bool(pending()),blocked=self.blocked,retry_in=max(0,round(self.retry_at-time.monotonic())),retry_mode=self.retry_mode,detail=self.detail,samples=self.count,scan_ms=self.ms,pid=os.getpid()))
    def clear_retry(self):
        self.retry_at=0; self.retry_count=0; self.retry_mode=None
    def operation(self,mode,v):
        print('OPERAÇÃO',mode,flush=True)
        try:
            b,d=restore() if mode=='auto_restore' else app.transact(mode,v)
            self.clear_retry(); self.blocked=False
            if mode in ('auto_apply','policy_off','policy_gaming'):
                self.reconnect_target=b if (pending() or policy_pending()) else None
            elif mode in ('auto_restore','policy_on'): self.reconnect_target=None
            self.detail=d; print('RESULTADO',mode,d,b.hex() if b else '',flush=True); return b,d
        except rgb.ConnectError as e:
            self.detail=str(e); self.blocked=False
            if self.retry_mode!=mode: self.clear_retry()
            self.retry_mode=mode
            delay=RETRY_DELAYS[min(self.retry_count,len(RETRY_DELAYS)-1)]
            self.retry_count+=1; self.retry_at=time.monotonic()+delay
            if mode=='auto_apply': self.attempted=None
            print(f'RECOVERY: {mode} conexão indisponível; nova tentativa em {delay}s',flush=True)
            raise
        except Exception as e:
            self.clear_retry(); self.detail=str(e); self.blocked=True; print(traceback.format_exc(),flush=True); raise
        finally: self.publish()
    def reconnect(self):
        if not self.enabled or self.blocked or self.retry_mode or self.reconnect_target is None: return
        if not (pending() or policy_pending()): return
        mac=app.load_json(app.CACHE,{}).get('mac','')
        if not app.MAC.fullmatch(mac): return
        try:
            b,d=rgb.operate(app.TOOLS,mac,'reconnect_verify',self.reconnect_target)
            print('A05b:',d,flush=True)
        except rgb.ConnectError as exc:
            print('A05b: reconexão ainda indisponível; sem gravação:',exc,flush=True)
        except Exception as exc:
            self.blocked=True; self.detail=str(exc); self.publish(); print(traceback.format_exc(),flush=True)
    def reconcile_policy(self):
        # Called only from the existing detector/IPC loop, never a new worker.
        idle=self.enabled and self.policy!='normal' and not self.active
        mode='policy_gaming' if idle and self.gaming_mode else ('policy_off' if idle and not (self.policy=='games_gui' and gui_visible()) else 'policy_on')
        if pending() or self.blocked: return False
        if self.retry_mode in ('policy_off','policy_on','policy_gaming') and self.retry_mode not in (mode,'policy_on'): self.clear_retry()
        if time.monotonic()<self.retry_at: return False
        if mode==self.policy_off_confirmed: return True
        files=policy_pending()
        if files:
            if len(files)!=1: raise RuntimeError('Múltiplos backups de política.')
            data=json.loads(files[0].read_text()); original=bytes.fromhex(data['original']); target=bytes.fromhex(data['target'])
            saved='policy_off' if target==original[:5]+b'\x00' else 'policy_gaming' if target==rgb.gaming_target(original) else None
            if saved is None: raise RuntimeError('Backup de política inválido.')
            if mode!=saved:
                self.operation('policy_on',{}); self.policy_revision+=1; self.policy_off_confirmed=False; self.publish()
        if mode!='policy_on':
            self.operation(mode,{}); self.policy_revision+=1; self.policy_off_confirmed=mode; self.publish()
        else: self.policy_off_confirmed=False
        return True
    def automatic_game_profile(self,key):
        if (
            self.automatic_key==key
            and self.automatic_data is not None
        ):
            return self.automatic_data

        game=self.game_catalog.get(str(key),{
            'id':str(key),
            'name':self.active[key][0],
            'cover':None
        })

        try:
            cache=app.load_json(
                app.PROFILES.parent/'palettes-v08.json',{}
            )
        except Exception:
            cache={}

        profile,source=games.automatic_profile(game,cache)

        self.automatic_key=key
        self.automatic_data=profile

        print(
            'PERFIL TEMPORARIO:',
            game['name'],
            '#'+profile['hex'],
            source,
            flush=True
        )

        return profile

    def tick(self):
        try:
            return self._a092b_original_tick()
        finally:
            try:
                if getattr(self,'_a092b_failed',False):
                    return_shadow=False
                else:
                    return_shadow=True
                if return_shadow and not hasattr(self,'_a092b_bridge'):
                    import contextual_ams2
                    self._a092b_bridge=contextual_ams2.Bridge()
                if return_shadow:self._a092b_bridge.tick(self.active,self.enabled,self.blocked)
            except Exception as exc:
                if not getattr(self,'_a092b_failed',False):
                    print('A09 shadow desativado:',exc,flush=True)
                self._a092b_failed=True
                if hasattr(self,'_a092b_bridge'):
                    try:self._a092b_bridge.close()
                    except Exception:pass

    def _a092b_original_tick(self):
        if not self.enabled and not pending() and not policy_pending(): self.clear_retry(); return
        now=time.monotonic()
        if self.detector is None or now>=self.refresh:
            catalog=games.scan()
            self.game_catalog={
                str(g['id']):g for g in catalog
            }
            self.detector=monitor.Detector(catalog)
            self.refresh=now+60
        t=time.monotonic(); self.active=self.detector.sample(); self.gaming_mode=getattr(self.detector,'gaming_mode',False); self.ms=round((time.monotonic()-t)*1000,2); self.count+=1
        key=next(iter(self.active)) if len(self.active)==1 else None
        if not self.active or (
            key is not None and key!=self.automatic_key
        ):
            self.automatic_key=None
            self.automatic_data=None
        if key!=self.candidate: self.candidate=key; self.samples=1
        else: self.samples+=1
        if self.blocked or self.samples<2: return
        if self.retry_mode=='auto_apply' and not pending() and (not self.enabled or not key or key!=self.owner):
            self.clear_retry(); self.attempted=None; self.owner=None
        if self.retry_mode in ('policy_off','policy_on','policy_gaming') and not pending():
            if not self.reconcile_policy(): return
        if now<self.retry_at: return
        if pending():
            # On restart owner is unknown: do not overwrite an existing session while any game runs.
            if not self.enabled or not self.active or (self.owner is not None and key!=self.owner and len(self.active)<=1):
                self.operation('auto_restore',{}); self.owner=None; self.attempted=None
            return
        if not self.reconcile_policy(): return
        if not self.enabled: return
        if not key:
            if not self.active: self.attempted=None; self.owner=None
            return
        if key==self.attempted: return
        profiles=app.load_json(app.PROFILES,{})
        profile=profiles.get('steam:'+str(key))
        if profile is None:
            profile=profiles.get(self.active[key][0])
        if not profile:
            profile=self.automatic_game_profile(key)

        self.attempted=key; self.owner=key; self.operation('auto_apply',values(profile))
    def request(self,r):
        mode=r['mode']
        if mode=='status': return {'ok':True,'status':dict(gaming_mode=self.gaming_mode,policy=self.policy,policy_pending=bool(policy_pending()),policy_revision=self.policy_revision,enabled=self.enabled,detail=self.detail,sessions=self.active,blocked=self.blocked,pending=bool(pending()),retry_in=max(0,round(self.retry_at-time.monotonic())),retry_mode=self.retry_mode)}
        if mode=='policy':
            choice=r.get('policy')
            if choice not in MODES: raise ValueError('Política inválida')
            app.save_json(POLICY,{'mode':choice}); self.policy=choice; self.policy_off_confirmed=False
            if self.retry_mode in ('policy_off','policy_on','policy_gaming'): self.clear_retry()
            self.publish(); return {'ok':True,'detail':'Política salva; aplicada pelo ciclo de automação.'}
        if mode=='enable':
            self.reconnect_target=None
            self.enabled=bool(r['enabled']); self.policy_off_confirmed=False; app.save_json(PREF,{'enabled':self.enabled}); self.attempted=None; self.candidate=None; self.samples=0
            if not self.enabled and pending() and not self.blocked and time.monotonic()>=self.retry_at: self.operation('auto_restore',{})
            if not self.enabled: self.active={}; self.owner=None
            self.publish(); return {'ok':True}
        if mode=='recover':
            self.enabled=False; app.save_json(PREF,{'enabled':False}); self.blocked=False; self.clear_retry(); b,d=self.operation('auto_restore',{}); self.owner=None; self.attempted=None
            if policy_pending(): b,d=self.operation('policy_on',{})
            self.policy_off_confirmed=False; self.policy_revision+=1; self.publish(); return {'ok':True,'value':b.hex() if b else None,'detail':d}
        if mode not in ('combined','restore','read'): raise ValueError('Operação inválida')
        if pending() and mode!='read': raise RuntimeError('Perfil automático ativo; desative automação para restaurar antes de alterar.')
        if mode!='read' and self.enabled and self.policy=='games' and not self.active:
            raise RuntimeError('RGB somente em jogos: selecione outro modo para editar.')
        if mode!='read' and policy_pending():
            if self.enabled and self.policy=='games': raise RuntimeError('RGB somente em jogos: selecione outro modo para editar.')
            if self.enabled and self.policy=='games_gui' and not gui_visible(): raise RuntimeError('Abra a interface para editar o RGB.')
            if self.blocked: raise RuntimeError('Recuperação de política necessária.')
            self.operation('policy_on',{}); self.policy_off_confirmed=False; self.policy_revision+=1
        # A visible GUI may restore the policy backup as its initial read.
        # This avoids an extra BLE roundtrip and respects recovery backoff.
        if mode=='read' and self.enabled and self.policy=='games_gui' and gui_visible() and not self.gaming_mode and policy_pending() and not pending() and not self.blocked:
            if self.retry_mode in ('policy_off','policy_gaming'): self.clear_retry()
            if time.monotonic()>=self.retry_at:
                b,d=self.operation('policy_on',{}); self.policy_off_confirmed=False; self.policy_revision+=1; self.publish()
                return {'ok':True,'value':b.hex(),'detail':d,'policy_revision':self.policy_revision}
        v=r.get('values',{}); v={k:bytes.fromhex(x) if k=='apply' else x for k,x in v.items()}
        # Manual errors must not disable the automation state machine.
        b,d=app.transact(mode,v)
        if mode!='read': self.policy_off_confirmed=False
        return {'ok':True,'value':b.hex(),'detail':d}

def main():
    os.umask(0o077); STATE.mkdir(parents=True,exist_ok=True)
    with open(STATE/'service-v011b.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        SOCK.unlink(missing_ok=True)
        e=Engine(); e.publish(); wake=fastwake.SteamWake(); schedule=fastwake.Schedule(); refresh=0; reconnect=ReconnectEvents()
        # Watch atomic marker creation and removal with the existing inotify fd.
        VISIBILITY.mkdir(mode=0o700,exist_ok=True)
        if wake.fd>=0:
            wd=wake.lib.inotify_add_watch(wake.fd,os.fsencode(VISIBILITY),0x80|0x200)
            if wd>=0: wake.files[wd]=VISIBILITY
        print('FAST: inotify Steam logs:',len(wake.paths),'| fallback 3s | confirmação 0.5s | visibility events',flush=True)
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as server:
            server.bind(str(SOCK)); server.listen(4); server.settimeout(0.5)
            try:
                while True:
                    now=time.monotonic()
                    if now>=refresh:
                        wake.refresh(); refresh=now+60
                    if schedule.due(now):
                        old=e.candidate
                        try: e.tick()
                        except rgb.ConnectError: pass
                        except Exception as exc: e.blocked=True; e.detail=str(exc); e.publish(); print(traceback.format_exc(),flush=True)
                        confirm=bool((e.enabled or pending() or policy_pending()) and not e.blocked and e.samples==1)
                        if old!=e.candidate:
                            print('FAST: transição candidata',old,'->',e.candidate,'scan_ms=',e.ms,flush=True)
                        schedule.sampled(time.monotonic(),confirm)
                    if reconnect.deadline is not None and time.monotonic()>=reconnect.deadline:
                        reconnect.deadline=None; e.reconnect()
                    readers=[server]+([wake.fd] if wake.fd>=0 else [])+([reconnect.sock] if reconnect.sock is not None else [])
                    delay=min(3.0,schedule.delay(time.monotonic()))
                    if reconnect.deadline is not None: delay=min(delay,max(0,reconnect.deadline-time.monotonic()))
                    ready,_,_=select.select(readers,[],[],delay)
                    if reconnect.sock is not None and reconnect.sock in ready: reconnect.drain()
                    if wake.fd>=0 and wake.fd in ready:
                        if wake.drain() and e.enabled: schedule.hint=True
                    if server not in ready: continue
                    try: c,_=server.accept()
                    except socket.timeout: continue
                    with c:
                        c.settimeout(2)
                        try:
                            data=c.makefile('rb').readline(65537)
                            if len(data)>65536: raise ValueError('Pedido grande demais')
                            response=e.request(json.loads(data))
                        except Exception as exc: response={'ok':False,'detail':str(exc)}
                        try: c.sendall(json.dumps(response).encode()+b'\n')
                        except OSError: pass
            finally: reconnect.close(); wake.close(); SOCK.unlink(missing_ok=True)
if __name__=='__main__': main()
