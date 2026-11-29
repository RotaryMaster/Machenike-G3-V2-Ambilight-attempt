#!/usr/bin/env bash
set -Eeuo pipefail
if command -v wl-copy >/dev/null; then exec > >(tee >(wl-copy)) 2>&1; fi
python3 -B -u - <<'PY'
import ast, os, pathlib, tempfile, shutil, subprocess, signal, time, sys
H=pathlib.Path.home(); GUI=H/'.local/share/machenike-control-v012a32'; BASE=H/'.local/share/machenike-control-v011b'; STATE=H/'.local/state/machenike-control'; Q=GUI/'qt_app.py'; UNIT='machenike-control.service'; LAUNCHER=H/'.local/bin/machenike-control-compact'
print('=== A08.7.6a - GERENCIAMENTO EXTERNO ===')
def run(*args): return subprocess.run(args,check=True)
def pid(): return subprocess.check_output(['systemctl','--user','show',UNIT,'-p','MainPID','--value'],text=True).strip()
def atomic(p,s):
    fd,t=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f: f.write(s); f.flush(); os.fsync(f.fileno())
        if p.exists(): shutil.copymode(p,t)
        os.replace(t,p)
    finally:
        if os.path.exists(t): os.unlink(t)
old=Q.read_text(); s=old
assert 'def reflow_library' in s and 'def manage_external_games' not in s
assert (BASE/'external_inventory.py').is_file()
run('systemctl','--user','is-active','--quiet',UNIT); original_pid=pid()
anchor="self.button(bl,'Atualizar biblioteca',self.scan)"
assert s.count(anchor)==1
s=s.replace(anchor,anchor+"; self.button(bl,'Jogos externos',self.manage_external_games)",1)
anchor='    def reflow_library(self):'
assert s.count(anchor)==1
helper="    def manage_external_games(self,*args):\n        import importlib.util, subprocess\n        base=pathlib.Path.home()/'.local/share/machenike-control-v011b'\n        spec=importlib.util.spec_from_file_location('external_inventory_ui',base/'external_inventory.py')\n        inv=importlib.util.module_from_spec(spec); spec.loader.exec_module(inv)\n        state=pathlib.Path.home()/'.local/state/machenike-control/external-decisions-v1.json'\n        def read():\n            if not state.exists():return {}\n            data=json.loads(state.read_text())\n            if not isinstance(data,dict):raise ValueError('Cadastro externo inválido')\n            return data\n        def persist(data):\n            import tempfile,os\n            state.parent.mkdir(parents=True,exist_ok=True)\n            fd,tmp=tempfile.mkstemp(dir=state.parent)\n            try:\n                with os.fdopen(fd,'w') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())\n                os.replace(tmp,state)\n            finally:\n                if os.path.exists(tmp):os.unlink(tmp)\n        def work():\n            catalog=games.scan(); rows,issues=inv.inventory(steam=catalog)\n            return catalog,rows,issues,read()\n        def done(result,err):\n            if err:self.status.setText(str(err));return\n            catalog,rows,issues,decisions=result\n            dlg=W.QDialog(self);dlg.setWindowTitle('Jogos externos');dlg.resize(650,460)\n            layout=W.QVBoxLayout(dlg)\n            notice=W.QLabel('Classifique os candidatos. Associações Steam instaladas podem ativar a detecção existente; os demais ficam cadastrados para integração posterior.');notice.setWordWrap(True);layout.addWidget(notice)\n            show=W.QCheckBox('Mostrar aplicativos ignorados');layout.addWidget(show)\n            scroll=W.QScrollArea();scroll.setWidgetResizable(True);layout.addWidget(scroll,1)\n            msg=W.QLabel('');msg.setWordWrap(True);layout.addWidget(msg)\n            def refresh(*args):\n                panel=W.QWidget(); box=W.QVBoxLayout(panel)\n                for r in sorted(rows,key=lambda x:x['name'].casefold()):\n                    key=r['provider']+':'+r['key']; d=decisions.get(key,{})\n                    if d.get('kind')=='ignored' and not show.isChecked():continue\n                    card=W.QFrame();card.setObjectName('card');v=W.QVBoxLayout(card);v.setContentsMargins(6,6,6,6)\n                    title=W.QLabel(r['name']+' · '+r['provider']);title.setWordWrap(True);v.addWidget(title)\n                    label=W.QLabel({'ignored':'Ignorado','independent':'Jogo independente — automação pendente','steam_pending':'Steam — associação pendente','steam_active':'Steam — associação cadastrada'}.get(d.get('kind'),'Classificação pendente')+(' · AppID '+d['appid'] if d.get('appid') else ''));label.setWordWrap(True);v.addWidget(label)\n                    def set_kind(kind,k=key,row=r):\n                        try:\n                            if decisions.get(k,{}).get('kind')=='steam_active':raise ValueError('Remova a associação ativa pelo comando machenike-game-link antes de reclassificar.')\n                            updated=dict(decisions);updated[k]={'kind':kind,'name':row['name'],'origin':row['origin']};persist(updated);decisions.clear();decisions.update(updated);refresh()\n                        except Exception as e:msg.setText(str(e))\n                    def associate(k=key,row=r):\n                        try:\n                            if decisions.get(k,{}).get('kind')=='steam_active':raise ValueError('Associação já cadastrada.')\n                            choices=[str(g['id'])+' — '+g['name'] for g in catalog]+['Outro AppID Steam (não instalado)']\n                            choice,ok=W.QInputDialog.getItem(dlg,'Associar à Steam','Confirme a identidade do jogo:',choices,0,False)\n                            if not ok:return\n                            if choice==choices[-1]:\n                                aid,ok=W.QInputDialog.getText(dlg,'AppID Steam','AppID oficial do jogo:')\n                                if not ok:return\n                                aid=aid.strip()\n                                if not aid.isascii() or not aid.isdigit() or not 0<int(aid)<2**32:raise ValueError('AppID inválido')\n                                kind='steam_pending'\n                            else:\n                                aid=choice.split(' — ',1)[0]\n                                exe,_=W.QFileDialog.getOpenFileName(dlg,'Selecione o executável REAL do jogo',str(pathlib.Path(row['origin']).parent))\n                                if not exe:return\n                                prefix=''\n                                if pathlib.Path(exe).suffix.casefold()=='.exe':\n                                    prefix=W.QFileDialog.getExistingDirectory(dlg,'Selecione o prefixo Wine real',str(pathlib.Path(row['origin']).parent))\n                                    if not prefix:return\n                                cmd=[str(pathlib.Path.home()/'.local/bin/machenike-game-link'),'add',aid,exe]\n                                if prefix:cmd+=['--prefix',prefix]\n                                cp=subprocess.run(cmd,capture_output=True,text=True,timeout=8)\n                                if cp.returncode:raise RuntimeError(cp.stderr or cp.stdout)\n                                kind='steam_active'\n                            updated=dict(decisions);updated[k]={'kind':kind,'appid':aid,'name':row['name'],'origin':row['origin']};persist(updated);decisions.clear();decisions.update(updated);refresh()\n                        except Exception as e:msg.setText(str(e))\n                    if d.get('kind')=='ignored':self.button(v,'Restaurar candidato',lambda _,fn=set_kind:fn('candidate'))\n                    else:\n                        self.button(v,'Associar à Steam',lambda _,fn=associate:fn())\n                        self.button(v,'Jogo independente',lambda _,fn=set_kind:fn('independent'))\n                        self.button(v,'Ignorar aplicativo',lambda _,fn=set_kind:fn('ignored'))\n                    box.addWidget(card)\n                box.addStretch(1);scroll.setWidget(panel)\n            show.toggled.connect(refresh);refresh()\n            if issues:msg.setText('Avisos de inventário: '+str(len(issues)))\n            self.button(layout,'Fechar',dlg.accept);dlg.exec()\n        self.task(work,done)\n\n"
s=s.replace(anchor,helper+anchor,1)
compile(s,str(Q),'exec')
print('[OK] Sintaxe e integracao com biblioteca existente')
(STATE/'backups').mkdir(parents=True,exist_ok=True); backup=pathlib.Path(tempfile.mkdtemp(prefix='A08.7.6a-',dir=STATE/'backups')); shutil.copy2(Q,backup/'qt_app.py'); print('Backup:',backup)
def pids():
    out=[]
    for p in pathlib.Path('/proc').iterdir():
        if not p.name.isdecimal() or int(p.name) in (os.getpid(),os.getppid()): continue
        try:
            if p.stat().st_uid!=os.getuid(): continue
            a=(p/'cmdline').read_bytes().split(b'\0')
            if len(a)>1 and pathlib.Path(os.fsdecode(a[0])).name.startswith('python') and pathlib.Path(os.fsdecode(a[1])).resolve()==Q.resolve(): out.append(int(p.name))
        except (OSError,ValueError): pass
    return out
def close():
    for p in pids():
        try: os.kill(p,signal.SIGTERM)
        except ProcessLookupError: pass
    deadline=time.monotonic()+8
    while pids() and time.monotonic()<deadline: time.sleep(.1)
    if pids(): raise RuntimeError('GUI nao encerrou')
def launch():
    with (backup/'gui.log').open('ab') as log: subprocess.Popen([str(LAUNCHER)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    time.sleep(5)
    if not pids(): raise RuntimeError('GUI nao iniciou: '+(backup/'gui.log').read_text()[-2000:])
changed=False
try:
    close()
    if Q.read_text()!=old: raise RuntimeError('Arquivo alterado durante preparacao')
    atomic(Q,s); changed=True; launch(); run('systemctl','--user','is-active','--quiet',UNIT); assert pid()==original_pid
    atomic(STATE/'rollback-a08.7.6a',str(backup)+'\n')
except BaseException as e:
    print('ERRO:',e); close()
    if changed: shutil.copy2(backup/'qt_app.py',Q)
    launch(); print('[OK] Rollback concluido'); raise
print('=== A08.7.6a APLICADO ===')
print('GUI:',pids(),'Backend preservado:',original_pid)
print('Gerenciamento externo instalado; backend intacto')
print('Backup:',backup)
PY
