#!/usr/bin/env bash
set -Eeuo pipefail
if command -v wl-copy >/dev/null; then exec > >(tee >(wl-copy)) 2>&1; fi
python3 -B -u - <<'PY'
import ast, os, pathlib, tempfile, shutil, subprocess, signal, time, sys
H=pathlib.Path.home(); GUI=H/'.local/share/machenike-control-v012a32'; BASE=H/'.local/share/machenike-control-v011b'; STATE=H/'.local/state/machenike-control'; Q=GUI/'qt_app.py'; UNIT='machenike-control.service'; LAUNCHER=H/'.local/bin/machenike-control-compact'
print('=== A08.6.7 - COMPACT GAME AND PROFILE CARDS ===')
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
assert 'CLASSIFIER_REVISION=2' in (BASE/'ambience.py').read_text()
assert 'def library_profile_info' in s and 'def edit_saved_profile' in s and '_load_shared_game_module' in s
run('systemctl','--user','is-active','--quiet',UNIT); original_pid=pid()
def patch(a,b):
    global s
    if s.count(a)!=1: raise RuntimeError('Ancora inesperada: '+a[:160])
    s=s.replace(a,b,1)
# Shared local image selection; no network, no persistent image cache.
helper=r'''    @staticmethod
    def steam_art(aid,fallback=None):
        aid=str(aid)
        if aid.isdigit():
            home=pathlib.Path.home()
            roots=(home/'.local/share/Steam',home/'.steam/steam',home/'.var/app/com.valvesoftware.Steam/.local/share/Steam')
            for root in roots:
                c=root/'appcache/librarycache'
                for name in ('header.jpg','header.png','library_hero.jpg','library_hero.png'):
                    for p in (c/(aid+'_'+name),c/aid/name):
                        if p.is_file(): return p
                    folder=c/aid
                    if folder.is_dir():
                        p=next((x for x in sorted(folder.glob('*/'+name)) if x.is_file()),None)
                        if p: return p
                for p in (c/(aid+'_library_600x900.jpg'),c/aid/'library_600x900.jpg'):
                    if p.is_file(): return p
                folder=c/aid
                if folder.is_dir():
                    p=next((x for x in sorted(folder.glob('*/library_600x900.jpg')) if x.is_file()),None)
                    if p: return p
        return fallback

    def card_art(self,path,width,height,color=None):
        pix=G.QPixmap(width,height); pix.fill(G.QColor('#303740'))
        painter=G.QPainter(pix)
        try:
            art_height=height-14 if color is not None else height
            img=G.QImage()
            if path:
                reader=G.QImageReader(str(path)); reader.setAutoTransform(True)
                size=reader.size()
                if size.isValid():
                    size.scale(C.QSize(width,art_height),C.Qt.AspectRatioMode.KeepAspectRatio)
                    reader.setScaledSize(size)
                img=reader.read()
            if not img.isNull():
                img=img.scaled(width,art_height,C.Qt.AspectRatioMode.KeepAspectRatio,C.Qt.TransformationMode.SmoothTransformation)
                painter.drawImage((width-img.width())//2,(art_height-img.height())//2,img)
            else:
                painter.setPen(G.QColor('#D0D5DB'))
                painter.drawText(C.QRect(0,0,width,art_height),C.Qt.AlignmentFlag.AlignCenter,'Sem capa local')
            if color is not None:
                painter.fillRect(0,art_height,width,14,G.QColor('#'+color) if color else G.QColor('#777777'))
        finally: painter.end()
        return pix

    def reflow_library(self):
        if not getattr(self,'library_loaded',False): return
        grid=getattr(self,'library_grid',None)
        if grid is None: return
        cards=[entry[0] for entry in self.library_cards if not entry[0].isHidden()]
        columns=max(1,min(4,(self.lib.viewport().width()-12)//210))
        signature=(columns,tuple(id(card) for card in cards))
        if signature==getattr(self,'library_grid_signature',None): return
        self.library_grid_signature=signature
        for entry in self.library_cards: grid.removeWidget(entry[0])
        for col in range(4): grid.setColumnStretch(col,1 if col<columns else 0)
        for index,card in enumerate(cards): grid.addWidget(card,index//columns,index%columns)

'''
patch('    def reload_profiles(self):',helper+'    def reload_profiles(self):')
# Profile view: retain QListWidget user role, selection and double-click.
patch('self.saved.setIconSize(C.QSize(36,36)); self.saved.setSpacing(3);','self.saved.setViewMode(W.QListView.ViewMode.IconMode); self.saved.setResizeMode(W.QListView.ResizeMode.Adjust); self.saved.setMovement(W.QListView.Movement.Static); self.saved.setWrapping(True); self.saved.setWordWrap(True); self.saved.setUniformItemSizes(True); self.saved.setGridSize(C.QSize(205,145)); self.saved.setIconSize(C.QSize(180,88)); self.saved.setSpacing(3);')
# Replace the loop through AST source rather than relying on escaped newline formatting.
tree=ast.parse(s); win=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Window'); method=next(n for n in win.body if isinstance(n,ast.FunctionDef) and n.name=='reload_profiles'); loop=next(n for n in ast.walk(method) if isinstance(n,ast.For) and any(isinstance(x,ast.Attribute) and x.attr=='addItem' for x in ast.walk(n)))
segment=ast.get_source_segment(s,loop); assert 'profile_visual' in segment and 'UserRole' in segment
lines=s.splitlines(keepends=True); lines[loop.lineno-1:loop.end_lineno]=['''            reverse_names={name:key[6:] for key,name in names.items() if isinstance(key,str) and key.startswith('steam:')}
            for key in sorted(profiles,key=lambda k:profile_label(k,names).casefold()):
                color,detail=self.profile_visual(profiles[key])
                label=profile_label(key,names)
                aid=key[6:] if key.startswith('steam:') else reverse_names.get(key,'')
                details=detail.split(' · ')
                if details and details[0].startswith('#'): details=details[1:]
                item=W.QListWidgetItem(label+'\\n'+' · '.join(details))
                item.setIcon(G.QIcon(self.card_art(self.steam_art(aid),180,88,color or '')))
                item.setSizeHint(C.QSize(200,140))
                item.setData(C.Qt.ItemDataRole.UserRole,key)
                item.setToolTip(label+'\\n'+detail+'\\n'+key)
                self.saved.addItem(item)
''']; s=''.join(lines)
# Grid responds to viewport resize; no timer or worker added.
patch('self.lib=W.QScrollArea();','''self.library_grid_signature=None
        class CompactLibraryScroll(W.QScrollArea):
            def resizeEvent(scroll,event):
                super().resizeEvent(event)
                if getattr(self,'library_loaded',False): self.reflow_library()
        self.lib=CompactLibraryScroll();''')
patch('self.library_cards.clear()','self.library_cards.clear()\n        self.library_grid=None\n        self.library_grid_signature=None')
patch('l=W.QVBoxLayout(panel)\n            for g,cols,src in result:', '''outer=W.QVBoxLayout(panel)
            outer.setContentsMargins(4,4,4,4)
            l=W.QGridLayout()
            l.setSpacing(6)
            outer.addLayout(l)
            outer.addStretch(1)
            self.library_grid=l
            for g,cols,src in result:''')
patch("f=W.QFrame(); f.setObjectName('card'); fl=W.QVBoxLayout(f); fl.addWidget(W.QLabel(g['name']+' · AppID '+str(g['id'])))",'''f=W.QFrame(panel); f.setObjectName('card'); fl=W.QVBoxLayout(f)
                fl.setContentsMargins(6,6,6,6); fl.setSpacing(4)
                art=W.QLabel(); art.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
                art.setPixmap(self.card_art(self.steam_art(g['id'],g.get('cover')),180,80))
                fl.addWidget(art)
                title=W.QLabel(g['name']); title.setWordWrap(True)
                title.setToolTip(g['name']+' · AppID '+str(g['id']))
                fl.addWidget(title)''')
patch('swatch.setFixedSize(28,28)','swatch.setFixedSize(16,16)')
patch("'Cores sugeridas pela ambientação'","'Sugestões ambientais'")
patch("b=self.button(row,'#'+col,lambda _,n=g,c=col:self.choose(n,c)); b.setStyleSheet('border-left: 8px solid #'+col)",'''b=self.button(row,'',lambda _,n=g,c=col:self.choose(n,c))
                    b.setToolTip('#'+col); b.setAccessibleName('Selecionar cor #'+col)
                    b.setMinimumSize(18,22); b.setMaximumHeight(24)
                    b.setStyleSheet('QPushButton {background-color:#'+col+';border:1px solid #777777;border-radius:4px;padding:0;} QPushButton:hover {border:2px solid #FFFFFF;}')''')
patch("self.button(row,'Editar',lambda _,n=g:self.choose(n,None)); fl.addLayout(row); l.addWidget(f)","fl.addLayout(row); self.button(fl,'Editar',lambda _,n=g:self.choose(n,None))")
patch('l.addStretch()\n            self.lib.setWidget(panel)','self.lib.setWidget(panel)')
# Reflow after existing filter sets explicit visibility, preserve all filter semantics.
patch("f'Nenhum resultado · {total} jogos na biblioteca'\n        )", "f'Nenhum resultado · {total} jogos na biblioteca'\n        )\n        self.reflow_library()")
compile(s,str(Q),'exec'); print('[OK] Sintaxe e ancoras')
# Verify methods and preserved handlers structurally.
t=ast.parse(s); w=next(n for n in t.body if isinstance(n,ast.ClassDef) and n.name=='Window'); methods={n.name:n for n in w.body if isinstance(n,ast.FunctionDef)}
for name in ('steam_art','card_art','reflow_library','choose','edit_saved_profile','load_selected','filter_library','scan','reload_profiles'): assert name in methods,name
assert 'itemDoubleClicked.connect(self.edit_saved_profile)' in s and 'games.ambience.fetch_metadata(aid)' in s
print('[OK] Edicao, filtros e consulta de ambientacao preservados')
# Exercise exact image locator against a synthetic Steam cache, without touching user data.
ns={'pathlib':pathlib}; node=methods['steam_art']; mod=ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])); exec(compile(mod,'<art-test>','exec'),ns)
with tempfile.TemporaryDirectory() as tmp:
    root=pathlib.Path(tmp); c=root/'.local/share/Steam/appcache/librarycache/42'; c.mkdir(parents=True); art=c/'header.jpg'; art.touch()
    from unittest.mock import patch as mockpatch
    with mockpatch.object(pathlib.Path,'home',return_value=root):
        assert ns['steam_art']('42')==art and ns['steam_art']('99') is None
print('[OK] Localizador de capas e fallback')
# Qt rendering smoke test using the actual GUI environment, offscreen; no controller access.
qtpy=H/'.local/share/machenike-control-v012a/venv/bin/python'
# Use the Qt binding available in the actual GUI environment.
import textwrap
code="""try:
    from PySide6 import QtWidgets as W, QtGui as G, QtCore as C
except ImportError:
    from PyQt6 import QtWidgets as W, QtGui as G, QtCore as C
app=W.QApplication([])
class Test:
"""+textwrap.indent(ast.get_source_segment(s,methods['card_art']),'    ')+'\np=Test().card_art(None,180,88,"AABBCC")\nassert p.width()==180 and p.height()==88\nprint("[OK] Renderizacao Qt offscreen")\n'
env=dict(os.environ,QT_QPA_PLATFORM='offscreen'); subprocess.run([str(qtpy),'-B','-c',code],env=env,check=True)
(STATE/'backups').mkdir(parents=True,exist_ok=True); backup=pathlib.Path(tempfile.mkdtemp(prefix='A08.6.7-',dir=STATE/'backups')); shutil.copy2(Q,backup/'qt_app.py'); print('Backup:',backup)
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
    atomic(STATE/'rollback-a08.6.7',str(backup)+'\n')
except BaseException as e:
    print('ERRO:',e); close()
    if changed: shutil.copy2(backup/'qt_app.py',Q)
    launch(); print('[OK] Rollback concluido'); raise
print('=== A08.6.7 APLICADO ===')
print('GUI:',pids(),'Backend preservado:',original_pid)
print('Capas: somente arquivos Steam locais; cache de imagens em disco: 0')
print('HEX: somente tooltip; perfis e backend intactos')
print('Novos servicos/timers/dependencias: 0')
print('Backup:',backup)
PY
