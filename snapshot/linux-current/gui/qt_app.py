#!/usr/bin/env python3
"""Qt-only client of the existing service; no Bluetooth access here."""
import os, sys, pathlib, json, re, tempfile, traceback, threading, unicodedata
import ipc

# A08.6.4-FIX02: motor de jogos compartilhado.
import importlib.util as _shared_import

def _load_shared_game_module(name):
    path=(
        pathlib.Path.home()
        /'.local/share/machenike-control-v011b'
        /(name+'.py')
    )

    spec=_shared_import.spec_from_file_location(name,path)

    if spec is None or spec.loader is None:
        raise ImportError(str(path))

    module=_shared_import.module_from_spec(spec)
    sys.modules[name]=module
    spec.loader.exec_module(module)
    return module

# A08.7.6b: dependencias transitivas do backend.
_shared_backend_dir=str(
    pathlib.Path.home()
    /'.local/share/machenike-control-v011b'
)

if _shared_backend_dir not in sys.path:
    sys.path.append(_shared_backend_dir)

_load_shared_game_module('ambience')
games=_load_shared_game_module('games')
_load_shared_game_module('monitor')

from input_model import mapping_allowed
try:
    from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
    Signal=C.Signal
except ImportError:
    from PyQt6 import QtCore as C, QtGui as G, QtWidgets as W
    Signal=C.pyqtSignal
HERE=pathlib.Path(__file__).resolve().parent
STATE=pathlib.Path.home()/'.local/state/machenike-control'
PROFILES=STATE/'profiles-v06.json'; PALETTES=STATE/'palettes-v08.json'
PROFILE_NAMES=STATE/'profile-names-a08.json'

def profile_names():
    names={}
    try:
        names.update(load(PROFILE_NAMES))
    except (OSError,ValueError,TypeError):
        pass
    try:
        for aid,entry in load(PALETTES).items():
            if isinstance(entry,dict) and entry.get('name'):
                names.setdefault('steam:'+str(aid),entry['name'])
    except (OSError,ValueError,TypeError):
        pass
    return names

def profile_label(key,names):
    return names.get(key,key)

def load(path):
    if not path.exists(): return {}
    return json.loads(path.read_text())
def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f: json.dump(data,f,ensure_ascii=False); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
class WheelGuard(C.QObject):
    def eventFilter(self,o,e):
        if e.type()==C.QEvent.Type.Wheel and isinstance(o,(W.QSlider,W.QComboBox,W.QSpinBox)):
            e.ignore(); return True
        return False
class Job(C.QThread):
    result=Signal(object,object)
    def __init__(self,fn): super().__init__(); self.fn=fn
    def run(self):
        try: self.result.emit(self.fn(),None)
        except Exception as e: self.result.emit(None,str(e))
from vector_preview import Preview, SHELLS
class Window(W.QMainWindow):
    delivered=Signal(object,object,object)
    completed=Signal(object)
    def __init__(self):
        super().__init__(); self.setWindowTitle('Machenike Control · 0.12A.3.2 · Compact'); self.resize(1100,680); self.jobs=set(); self.busy=False; self.status_busy=False; self.library_busy=False; self.confirmed=None; self.buttons=[]; self.delivered.connect(self.deliver,C.Qt.ConnectionType.QueuedConnection); self.completed.connect(self.job_finished,C.Qt.ConnectionType.QueuedConnection); self.pending={}; self.scan_cancel=threading.Event(); self.suppress=False; self.paused=True; self.closing=False; self.initial_read=False; self.icon_key=None; self.edit_timer=C.QTimer(self); self.edit_timer.setSingleShot(True); self.edit_timer.setInterval(450); self.edit_timer.timeout.connect(self.flush_edits)
        root=W.QWidget(); root.setObjectName('root'); self.setCentralWidget(root); outer=W.QHBoxLayout(root); outer.setContentsMargins(10,10,10,10); outer.setSpacing(10)
        side=W.QFrame(); side.setObjectName('side'); side.setFixedWidth(172); sl=W.QVBoxLayout(side); brand=W.QLabel('MACHENIKE\nCONTROL CENTER'); brand.setObjectName('brand'); sl.addWidget(brand); sl.addWidget(W.QLabel('G3 V2  /  Qt6')); self.nav=W.QListWidget(); self.nav.addItems(['Visão geral / RGB','Biblioteca Steam','Perfis','Automação','Diagnóstico']); sl.addWidget(self.nav); sl.addWidget(W.QLabel('Backend v0.11C')); outer.addWidget(side)
        right=W.QVBoxLayout(); outer.addLayout(right,1); self.head=W.QLabel('Consultando serviço…'); self.head.setObjectName('head'); self.head.setWordWrap(False); right.setSpacing(6); right.addWidget(self.head); self.stack=W.QStackedWidget(); right.addWidget(self.stack,1); self.nav.currentRowChanged.connect(self.navigate)
        self.status=W.QLabel('Edição automática · alterações agrupadas para proteger o controle.'); self.status.setWordWrap(True); self.status.setMaximumHeight(44); self.status.setMinimumHeight(20); right.addWidget(self.status)
        a,al=self.page('Iluminação do controle','Vetor editável · carcaça independente da iluminação'); self.overview_layout=al; self.preview=Preview(); self.preview.setMinimumHeight(130); self.overview_split=W.QBoxLayout(W.QBoxLayout.Direction.LeftToRight); self.overview_split.setSpacing(8); al.addLayout(self.overview_split,1); left=W.QWidget(); self.left_layout=W.QVBoxLayout(left); self.left_layout.setContentsMargins(0,0,0,0); self.overview_split.addWidget(left,1); controls=W.QWidget(); self.controls_layout=W.QVBoxLayout(controls); self.controls_layout.setContentsMargins(0,0,0,0); self.overview_split.addWidget(controls,1); vl=self.section(self.left_layout,'Controle'); vl.addWidget(self.preview,1); self.left_layout.setStretch(0,1); al=self.section(self.left_layout,'Comandos e animações')
        from live_input import LiveInput
        self.live_toggle=W.QCheckBox('Animações em tempo real · 30 FPS'); al.addWidget(self.live_toggle); self.input_status=W.QLabel('Animações desativadas'); self.input_status.setWordWrap(True); al.addWidget(self.input_status); self.live=LiveInput(self.preview,self.input_status); self.live_toggle.toggled.connect(self.sync_live)
        self.map_path=STATE/'live-extra-mapping.json'; self.learn=None
        self.extra_maps=load(self.map_path) if self.map_path.exists() else {}
        self.live.on_key=self.learn_key; self.live.on_state=self.draw_live_status
        self.learn_timer=C.QTimer(self); self.learn_timer.setSingleShot(True); self.learn_timer.timeout.connect(self.cancel_learning)
        extra=W.QGridLayout(); extra.setSpacing(4); self.extra_labels={}
        for index,name in enumerate(('T','FN','Traseiro E','Traseiro D')):
            label=W.QLabel(name+' · não mapeado'); label.setAlignment(C.Qt.AlignmentFlag.AlignCenter); extra.addWidget(label,index//2,index%2); self.extra_labels[name]=label
        al.addLayout(extra); self.button(al,'Mapear botão extra (T / FN / traseiros)',self.map_extra)
        al=self.section(self.controls_layout,'Iluminação e aparência'); self.visual_path=STATE/'visual-v012a1.json'; self.visual_label=W.QLabel('RGB: desconhecido até leitura ou aplicação confirmada.'); al.addWidget(self.visual_label)
        row=W.QHBoxLayout(); row.addWidget(W.QLabel('Carcaça')); self.shell=W.QComboBox(); self.shell.addItems(list(SHELLS)); row.addWidget(self.shell,1); self.button(row,'Cor personalizada',self.pick_shell); self.draft=W.QCheckBox('Somente prévia (não enviar)'); al.addLayout(row); al.addWidget(self.draft)
        self.shell.currentTextChanged.connect(lambda n:self.change_shell(G.QColor(SHELLS[n]))); self.draft.toggled.connect(self.set_draft)
        try:
            c=G.QColor(load(self.visual_path).get('shell',SHELLS['Preto Ônix'])); self.preview.set_shell(c)
            for n,h in SHELLS.items():
                if c.name()==h.lower(): self.shell.blockSignals(True); self.shell.setCurrentText(n); self.shell.blockSignals(False)
        except Exception:pass
        line=W.QHBoxLayout(); self.hex=W.QLineEdit('00BFEF'); self.hex.setMaxLength(7); line.addWidget(W.QLabel('RGB HEX')); line.addWidget(self.hex); self.button(line,'Escolher cor',self.pick); al.addLayout(line)
        sw=W.QHBoxLayout();
        for col in ['00BFEF','FFAA22','FF3344','A855F7','22DD88','FFFFFF']:
            b=W.QPushButton(''); b.setToolTip('#'+col); b.setAccessibleName('#'+col); b.setMinimumWidth(20); b.setFixedHeight(28); b.setStyleSheet('background:#'+col+';color:'+('#111827' if col in ['00BFEF','FFAA22','22DD88','FFFFFF'] else '#ffffff')); b.clicked.connect(lambda _,c=col:self.select_color(c)); sw.addWidget(b)
        al.addLayout(sw); self.bright=W.QSlider(C.Qt.Orientation.Horizontal); self.bright.setRange(0,100); self.bright.setValue(75); self.blabel=W.QLabel('75%'); row=W.QHBoxLayout(); row.addWidget(W.QLabel('Brilho')); row.addWidget(self.bright,1); row.addWidget(self.blabel); al.addLayout(row)
        self.effect=W.QComboBox(); self.effect.addItems(['Sólido','Breathing']); self.speed=W.QSpinBox(); self.speed.setRange(0,32767); self.speed.setValue(1000); row=W.QHBoxLayout(); row.addWidget(W.QLabel('Efeito')); row.addWidget(self.effect,1); al.addLayout(row); row=W.QHBoxLayout(); row.addWidget(W.QLabel('Velocidade (experimental)')); row.addWidget(self.speed,1); al.addLayout(row)
        row=W.QGridLayout(); self.flags={};
        for index,(k,label) in enumerate([('apply','Cor'),('brightness','Brilho'),('breathing','Efeito'),('speed','Velocidade')]):
            ck=W.QCheckBox(label); ck.setChecked(k!='speed'); self.flags[k]=ck; row.addWidget(ck,index//2,index%2)
        al.addWidget(W.QLabel('Parâmetros a alterar (os demais são preservados)')); al.addLayout(row)
        row=W.QHBoxLayout(); self.buttons.extend([self.button(row,'Ler estado',lambda:self.operation('read')),self.button(row,'Restaurar original',lambda:self.operation('restore'))]); al.addLayout(row)
        self.controls_layout.addStretch(); self.hex.textChanged.connect(lambda:self.edited('apply')); self.bright.valueChanged.connect(lambda:self.edited('brightness')); self.bright.sliderReleased.connect(lambda:self.edit_timer.start() if self.pending and not self.paused else None); self.effect.currentIndexChanged.connect(lambda:self.edited('breathing')); self.speed.valueChanged.connect(lambda:self.edited('speed')); self.preview_update()
        b,bl=self.page('Biblioteca Steam','Sugestões locais · carregar não envia comandos'); self.button(bl,'Atualizar biblioteca',self.scan); self.button(bl,'Jogos externos',self.manage_external_games); self.button(bl,'Atualizar ambientações Steam',lambda *_:self.scan(online=True))
        self.library_cards=[]
        self.library_profile_keys=set()
        self.library_profiles={}
        self.library_filter=0
        search_row=W.QHBoxLayout()
        self.library_search=W.QLineEdit()
        self.library_search.setPlaceholderText('Pesquisar jogo ou AppID...')
        self.library_search.setClearButtonEnabled(True)
        self.library_search.setAccessibleName('Pesquisar biblioteca Steam')
        search_row.addWidget(self.library_search,1)
        bl.addLayout(search_row)
        filter_row=W.QHBoxLayout()
        self.library_filter_group=W.QButtonGroup(self)
        self.library_filter_group.setExclusive(True)
        for index,label in enumerate(('Todos','Com perfil','Sem perfil')):
            button=W.QPushButton(label)
            button.setCheckable(True)
            self.library_filter_group.addButton(button,index)
            filter_row.addWidget(button,1)
            if index==0:button.setChecked(True)
        bl.addLayout(filter_row)
        self.library_count=W.QLabel('Biblioteca ainda não consultada')
        bl.addWidget(self.library_count)
        self.library_search.textChanged.connect(self.filter_library)
        self.library_filter_group.idClicked.connect(self.set_library_filter)
        self.library_grid_signature=None
        class CompactLibraryScroll(W.QScrollArea):
            def resizeEvent(scroll,event):
                super().resizeEvent(event)
                if getattr(self,'library_loaded',False): self.reflow_library()
        self.lib=CompactLibraryScroll(); self.lib.setWidgetResizable(True); bl.addWidget(self.lib,1); self.lib.setWidget(W.QLabel('Abra esta seção para consultar os jogos.'))
        c,cl=self.page('Perfis personalizados','Compatíveis com o serviço atual · identificação automática por AppID'); self.name=W.QLineEdit(); self.name.setPlaceholderText('Nome do perfil'); cl.addWidget(self.name); self.saved=W.QListWidget(); self.saved.setViewMode(W.QListView.ViewMode.IconMode); self.saved.setResizeMode(W.QListView.ResizeMode.Adjust); self.saved.setMovement(W.QListView.Movement.Static); self.saved.setWrapping(True); self.saved.setWordWrap(True); self.saved.setUniformItemSizes(True); self.saved.setGridSize(C.QSize(205,145)); self.saved.setIconSize(C.QSize(180,88)); self.saved.setSpacing(3); cl.addWidget(self.saved,1); self.saved.itemDoubleClicked.connect(self.edit_saved_profile); row=W.QHBoxLayout(); self.button(row,'Salvar configuração atual',self.save_profile); self.button(row,'Carregar e ativar',self.load_selected); cl.addLayout(row); self.reload_profiles()
        d,dl=self.page('Automação','Serviço independente: fechar a interface não interrompe os perfis.'); self.auto=W.QCheckBox('Perfis automáticos habilitados'); self.auto.setEnabled(False); self.auto.toggled.connect(self.toggle); dl.addWidget(self.auto); self.autodetail=W.QLabel('Aguardando estado do serviço'); self.autodetail.setWordWrap(True); dl.addWidget(self.autodetail); self.buttons.append(self.button(dl,'Recuperar sessão automática',self.recover)); 
        policy_card=self.section(dl,'Política de iluminação')
        self.policy=W.QComboBox(); self.policy.addItems(['Iluminação padrão','Somente jogos','Jogos e interface aberta']); self.policy.setEnabled(False)
        self.policy.currentIndexChanged.connect(lambda i:self.control('policy',policy=('normal','games','games_gui')[i]))
        policy_card.addWidget(self.policy); hint=W.QLabel('Requer automação habilitada. Jogos têm prioridade.'); hint.setWordWrap(True); policy_card.addWidget(hint); dl.addStretch()
        e,el=self.page('Diagnóstico','Comunicação local com o serviço · sem acesso direto ao Bluetooth'); self.diag=W.QPlainTextEdit(); self.diag.setReadOnly(True); el.addWidget(self.diag,1); self.button(el,'Atualizar estado',self.refresh_diag); self.button(el,'Abrir histórico do serviço',self.journal)
        self.timer=C.QTimer(self); self.timer.timeout.connect(self.refresh); self.nav.setCurrentRow(0); self.live_toggle.setChecked(True)
        self.tray=None
        self.update_icon(force=True)
        if W.QSystemTrayIcon.isSystemTrayAvailable():
            self.tray=W.QSystemTrayIcon(self.windowIcon(),self); self.tray.setToolTip('Machenike Control'); menu=W.QMenu(self); menu.addAction('Abrir',self.open_window); menu.addAction('Ocultar',self.to_tray); menu.addAction('Sair da interface',self.quit_interface); self.tray.setContextMenu(menu); self.tray.activated.connect(lambda reason:self.open_window() if reason==W.QSystemTrayIcon.ActivationReason.Trigger else None); self.tray.show(); self.button(sl,'Enviar ao tray',self.to_tray)
    def section(self,parent,title):
        f=W.QFrame(); f.setObjectName('card'); l=W.QVBoxLayout(f); l.setContentsMargins(10,8,10,8); l.setSpacing(5); h=W.QLabel(title); h.setObjectName('section'); l.addWidget(h); parent.addWidget(f); return l
    def open_window(self):
        self.showNormal(); self.raise_(); self.activateWindow()
    def to_tray(self):
        if self.tray:self.hide()
    def eventFilter(self,obj,event):
        if obj is getattr(self,'activity_handle',None) and event.type()==C.QEvent.Type.Expose:
            self.native_exposed=obj.isExposed()
            print('A03c expose:',self.native_exposed,flush=True)
            C.QTimer.singleShot(0,self.sync_activity)
        return super().eventFilter(obj,event)
    def sync_activity(self,*_):
        handle=self.windowHandle()
        native_minimized=handle is not None and (handle.visibility()==G.QWindow.Visibility.Minimized or handle.windowState()==C.Qt.WindowState.WindowMinimized)
        exposed=getattr(self,'native_exposed',None)
        active=self.isVisible() and not self.isMinimized() and not native_minimized and exposed is not False and not self.closing
        if active== (not self.paused):return
        self.paused=not active
        print("A03c visibility:",active,"widget minimized:",self.isMinimized(),"native exposed:",exposed,flush=True)
        try:
            folder=ipc.SOCK.parent/'machenike-a03-visible'; folder.mkdir(mode=0o700,exist_ok=True)
            marker=folder/(str(os.getpid())+'.json')
            if active: save(marker,{'start':pathlib.Path('/proc/self/stat').read_text().rsplit(')',1)[1].split()[19]})
            else: marker.unlink(missing_ok=True)
        except OSError as exc: self.status.setText('Falha ao informar visibilidade: '+str(exc))
        if active:
            self.timer.start(5000); self.sync_live(); self.reflow()
            if not self.busy:
                self.initial_read=True; self.operation('read')
            else:self.refresh()
            self.update_icon()
            if self.stack.currentIndex()==1 and not self.library_busy and not getattr(self,'library_loaded',False):self.scan()
        else:
            self.scan_cancel.set(); self.timer.stop(); self.edit_timer.stop(); self.learn_timer.stop(); self.learn=None
            if self.pending:self.pending.clear(); self.status.setText('Edição pendente descartada ao ocultar; releia o estado se necessário.'); self.preview.draft=self.draft.isChecked(); self.update_visual_label()
            self.live.set_enabled(False)
    def edited(self,key):
        self.preview_update()
        if self.suppress or self.paused:return
        self.preview.draft=True; self.preview.update(); self.visual_label.setText('Prévia imediata · aguardando confirmação do controle.')
        if self.draft.isChecked() or not self.flags[key].isChecked():
            self.visual_label.setText('Somente prévia · parâmetro não enviado.'); return
        h=self.hex.text().strip().lstrip('#').upper()
        if key=='apply' and not re.fullmatch('[0-9A-F]{6}',h):
            self.pending.pop(key,None); return
        self.pending[key]={'apply':h,'brightness':round(self.bright.value()*255/100),'breathing':self.effect.currentIndex()==1,'speed':self.speed.value()}[key]
        self.edit_timer.start()
    def flush_edits(self):
        if self.paused or self.busy or self.draft.isChecked() or self.bright.isSliderDown():return
        values={k:v for k,v in self.pending.items() if self.flags[k].isChecked()}; self.pending.clear()
        if values:self.control('combined',values=values)
        elif not self.draft.isChecked():self.preview.draft=False; self.preview.update(); self.update_visual_label()

    def reflow(self):
        if hasattr(self,'overview_split'):
            self.overview_split.setDirection(W.QBoxLayout.Direction.LeftToRight)
    def resizeEvent(self,e):
        super().resizeEvent(e); self.reflow()
    def page(self,title,desc):
        p=W.QWidget(); l=W.QVBoxLayout(p); l.setContentsMargins(0,0,0,0); l.setSpacing(6); h=W.QLabel(title); h.setObjectName('title'); l.addWidget(h); text=W.QLabel(desc); text.setWordWrap(True); l.addWidget(text); self.stack.addWidget(p); return p,l
    def button(self,l,text,fn):
        b=W.QPushButton(text); b.clicked.connect(fn); l.addWidget(b); return b
    def map_extra(self):
        if not self.live_toggle.isChecked() or self.live.fd is None:
            self.input_status.setText('Ative as animações e conecte o controle primeiro.'); return
        name,ok=W.QInputDialog.getItem(self,'Mapear botão','Escolha o botão físico; pressione-o após fechar esta janela.',list(self.extra_labels),0,False)
        if ok:
            self.learn=name; self.learn_timer.start(10000); self.input_status.setText('Pressione somente '+name+'; se não aparecer evento, o modo atual não expõe o botão.')
    def cancel_learning(self):
        if self.learn:
            self.input_status.setText(self.learn+': nenhum evento independente recebido.'); self.learn=None
    def learn_key(self,code):
        if not self.learn:return
        name=self.learn; self.learn=None; self.learn_timer.stop()
        mapping=self.extra_maps.setdefault(self.live.device_id,{})
        if not mapping_allowed(code,mapping,name):
            self.input_status.setText(f'{name}: código {code} padrão ou já associado; não é possível distinguir.'); return
        mapping[name]=code; save(self.map_path,self.extra_maps); self.input_status.setText(f'{name} mapeado: {code}')
    def draw_live_status(self,axes,keys):
        mapping=self.extra_maps.get(self.live.device_id,{}) if self.live.fd is not None else {}
        self.preview.set_extra_map(mapping)
        for name,label in self.extra_labels.items():
            code=mapping.get(name); pressed=code is not None and code in keys
            text=name+(' · não mapeado' if code is None else (' · pressionado' if pressed else ' · pronto'))
            if label.text()!=text:
                label.setText(text); label.setStyleSheet('background:#164e63;color:#a5f3fc;border-radius:6px;padding:4px;' if pressed else '')
    def sync_live(self,*_):
        self.learn=None; self.learn_timer.stop()
        self.live.set_enabled(not self.paused and self.live_toggle.isChecked() and self.isVisible() and not self.isMinimized() and self.stack.currentIndex()==0)
    def changeEvent(self,e):
        super().changeEvent(e)
        if hasattr(self,'timer') and e.type()==C.QEvent.Type.WindowStateChange:
            self.sync_activity(); C.QTimer.singleShot(0,self.sync_activity)
    def hideEvent(self,e):
        super().hideEvent(e)
        if hasattr(self,'timer'):self.sync_activity()
    def showEvent(self,e):
        super().showEvent(e)
        if hasattr(self,'timer'):
            handle=self.windowHandle()
            if handle is not None and getattr(self,'activity_handle',None) is not handle:
                self.activity_handle=handle; self.native_exposed=None
                handle.installEventFilter(self)
                handle.visibilityChanged.connect(self.sync_activity)
                handle.windowStateChanged.connect(self.sync_activity)
            self.sync_activity(); C.QTimer.singleShot(0,self.sync_activity)
    def navigate(self,i):
        self.stack.setCurrentIndex(i)
        if hasattr(self,'live'):self.sync_live()
        if i==1 and not self.library_busy and not getattr(self,'library_loaded',False): self.scan()
        if i==2: self.reload_profiles()
    def task(self,fn,done):
        j=Job(fn); self.jobs.add(j); j.result.connect(lambda r,e:self.delivered.emit(done,r,e),C.Qt.ConnectionType.DirectConnection); j.finished.connect(lambda:self.completed.emit(j),C.Qt.ConnectionType.DirectConnection); j.start()
    def deliver(self,done,r,err):
        done(r,err)
    def job_finished(self,j):
        self.jobs.discard(j); j.deleteLater()
        if self.closing and not self.jobs:W.QApplication.instance().quit()
    def preview_update(self,*_):
        h=self.hex.text().strip().lstrip('#'); self.blabel.setText(f'{self.bright.value()}%')
        if re.fullmatch('[0-9a-fA-F]{6}',h): self.preview.color=G.QColor('#'+h)
        self.preview.brightness=self.bright.value(); self.preview.update()
    def change_shell(self,c):
        if not c.isValid():return
        self.preview.set_shell(c); self.update_icon()
        try:save(self.visual_path,{'shell':c.name()})
        except Exception as e:self.status.setText(str(e))
    def update_icon(self,force=False):
        # Only on confirmed RGB or shell change; no polling/animation in tray.
        if self.paused and not force:return
        from vector_preview import S
        shell=self.preview.shell; val=self.confirmed
        led=G.QColor('#'+val[:6]) if val else G.QColor('#555d68')
        b=int(val[10:12],16)/255 if val else 0
        key=(shell.name(),led.name(),b)
        if key==self.icon_key:return
        self.icon_key=key
        colors={'LIGHT':shell.lighter(155).name(),'BASE':shell.name(),'DARK':shell.darker(185).name(),'DEEP':shell.darker(300).name(),'LED':led.name(),'HALO':str(.18*b),'BLEED':str(.32*b),'OPACITY':str(b),'SHINE':str(.48*b)}
        text=self.preview.template
        for k,v in colors.items():text=text.replace('@'+k+'@',v)
        renderer=S.QSvgRenderer(C.QByteArray(text.encode())); icon=G.QIcon()
        for n in (32,64,128):
            pix=G.QPixmap(n,n); pix.fill(C.Qt.GlobalColor.transparent); painter=G.QPainter(pix); painter.setRenderHint(G.QPainter.RenderHint.Antialiasing); h=n*768/1110; renderer.render(painter,C.QRectF(0,(n-h)/2,n,h)); painter.end(); icon.addPixmap(pix)
        self.setWindowIcon(icon); W.QApplication.instance().setWindowIcon(icon)
        if self.tray:self.tray.setIcon(icon)
    def pick_shell(self):
        c=W.QColorDialog.getColor(self.preview.shell,self,'Cor visual da carcaça')
        if c.isValid():self.change_shell(c)
    def set_draft(self,on):
        self.edit_timer.stop(); self.pending.clear(); self.preview.draft=on; self.preview.update(); self.update_visual_label()
        if not on and not self.paused:
            for k in self.flags:self.edited(k)
    def update_visual_label(self):
        self.visual_label.setText('Prévia local — não confirmada pelo hardware.' if self.preview.draft else ('Último B7 confirmado: #'+self.confirmed[:6].upper() if self.confirmed else 'RGB desconhecido — leitura ou aplicação necessária.'))
    def select_color(self,c):
        self.flags['apply'].setChecked(True); self.hex.setText(c); self.edited('apply')
    def pick(self):
        c=W.QColorDialog.getColor(self.preview.color,self,'Cor dos anéis')
        if c.isValid(): self.select_color(c.name()[1:].upper())
    def data(self):
        h=self.hex.text().strip().lstrip('#').upper(); flags=[k for k,v in self.flags.items() if v.isChecked()]
        if not flags: raise ValueError('Selecione pelo menos um parâmetro.')
        if 'apply' in flags and not re.fullmatch('[0-9A-F]{6}',h): raise ValueError('HEX inválido')
        return dict(hex=h,brightness=self.bright.value(),effect=self.effect.currentIndex(),speed=self.speed.value(),flags=flags)
    def operation(self,mode):
        if self.busy or self.pending:
            self.status.setText('Aguarde a edição automática terminar.'); return
        try:
            v={}
            if mode=='combined':
                d=self.data(); v={k:{'apply':d['hex'],'brightness':round(d['brightness']*255/100),'breathing':d['effect']==1,'speed':d['speed']}[k] for k in d['flags']}
        except ValueError as e: self.status.setText(str(e)); return
        self.control(mode,values=v)
    def control(self,mode,**kw):
        if self.busy or self.paused:return
        self.busy=True; self.auto.setEnabled(False); self.policy.setEnabled(False)
        for b in self.buttons:b.setEnabled(False)
        self.status.setText('Solicitação em andamento…')
        def done(r,err):
            self.busy=False
            for b in self.buttons:b.setEnabled(True)
            if err:self.status.setText(err); self.pending.clear(); self.edit_timer.stop(); self.preview.draft=True; self.visual_label.setText('Prévia não confirmada · '+err)
            else:
                if 'policy_revision' in r:self.policy_revision=r['policy_revision']
                val=r.get('value'); self.status.setText(r.get('detail','Preferência salva.')+(' · B7 '+val if val else ''))
                if val and len(val)==12:
                    self.confirmed=val; self.preview.set_confirmed(val); raw=bytes.fromhex(val); self.suppress=True
                    try:
                        if 'apply' not in self.pending:self.hex.setText(raw[:3].hex().upper())
                        if 'brightness' not in self.pending:self.bright.setValue(round(raw[5]*100/255))
                        if 'breathing' not in self.pending:self.effect.setCurrentIndex(raw[4]>>7)
                        if 'speed' not in self.pending:self.speed.setValue(int.from_bytes(raw[3:5],'little')&32767)
                    finally:self.suppress=False
                    self.preview.draft=self.draft.isChecked() or bool(self.pending); self.update_visual_label(); self.update_icon()
            if self.pending and not self.paused:self.edit_timer.start()
            self.refresh()
        self.task(lambda:ipc.request(mode,**kw),done)
    def toggle(self,on): self.control('enable',enabled=on)
    def recover(self):
        if W.QMessageBox.question(self,'Recuperação','Desativar automação e restaurar backup pendente?')==W.QMessageBox.StandardButton.Yes:self.control('recover')
    def refresh(self):
        if self.paused or self.status_busy or self.busy or self.pending:return
        self.status_busy=True
        def done(r,err):
            self.status_busy=False
            if self.paused:return
            if err:self.head.setText('Serviço indisponível · '+err); self.auto.setEnabled(False); self.confirmed=None; self.preview.set_confirmed(None); self.update_visual_label(); return
            s=r['status']; sig=(tuple(sorted(s['sessions'])),s['pending'],s['detail']); previous=getattr(self,'visual_signature',None); self.visual_signature=sig
            if previous is not None and sig!=previous:
                self.confirmed=None; self.preview.set_confirmed(None); self.update_visual_label()
            self.policy.blockSignals(True); self.policy.setCurrentIndex(('normal','games','games_gui').index(s.get('policy','normal'))); self.policy.blockSignals(False); self.policy.setEnabled(not self.busy)
            rev=s.get('policy_revision',0); oldrev=getattr(self,'policy_revision',None); self.policy_revision=rev
            self.auto.blockSignals(True); self.auto.setChecked(s['enabled']); self.auto.blockSignals(False); self.auto.setEnabled(not self.busy)
            msg=('Automação ativa' if s['enabled'] else 'Automação desativada')+'  |  '+(', '.join(v[0] for v in s['sessions'].values()) or 'Nenhum jogo')
            self.head.setText(msg); self.autodetail.setText(msg+'\n'+s['detail']+('\nBackup automático pendente' if s['pending'] else '')+('\nRecuperação necessária' if s['blocked'] else '')); 
            if not getattr(self,'show_journal',False): self.diag.setPlainText(json.dumps(s,ensure_ascii=False,indent=2))
            if ((oldrev is not None and oldrev!=rev) or (oldrev is None and rev>0)) and not self.busy and not self.pending: self.operation('read')
        self.task(lambda:ipc.request('status'),done)
    def refresh_diag(self):
        self.show_journal=False; self.refresh()
    def journal(self):
        self.show_journal=True
        import subprocess
        def work():return subprocess.run(['journalctl','--user','-u','machenike-control.service','-n','80','--no-pager'],capture_output=True,text=True,timeout=5).stdout
        self.task(work,lambda r,e:self.diag.setPlainText(e or r))
    @staticmethod
    def profile_visual(data):
        flags=data.get('flags',[])
        color=str(data.get('hex','')).upper().lstrip('#')

        if 'apply' not in flags:
            color=None
            parts=['Cor preservada']
        elif re.fullmatch('[0-9A-F]{6}',color):
            parts=['#'+color]
        else:
            color=None
            parts=['Cor invalida']

        if 'brightness' in flags:
            try:
                bright=round(float(data.get('brightness',75)))
                parts.append(f'{bright}%')
            except (ValueError,TypeError,OverflowError):
                parts.append('Brilho invalido')
        else:
            parts.append('Brilho preservado')

        if 'breathing' in flags:
            parts.append(
                'Breathing' if data.get('effect')==1
                else 'Solido'
            )
        else:
            parts.append('Efeito preservado')

        return color,' · '.join(parts)

    def profile_icon(self,color):
        pix=G.QPixmap(36,36)
        pix.fill(C.Qt.GlobalColor.transparent)

        painter=G.QPainter(pix)
        try:
            painter.setRenderHint(
                G.QPainter.RenderHint.Antialiasing
            )
            painter.setPen(G.QPen(G.QColor('#777777'),1))

            if color:
                painter.setBrush(G.QColor('#'+color))
            else:
                painter.setBrush(G.QColor('#555555'))

            painter.drawRoundedRect(
                C.QRectF(3,3,30,30),6,6
            )

            if not color:
                painter.setPen(
                    G.QPen(G.QColor('#dddddd'),2)
                )
                painter.drawLine(10,26,26,10)
        finally:
            painter.end()

        return G.QIcon(pix)

    @staticmethod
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

    def manage_external_games(self,*args):
        import importlib.util, subprocess
        base=pathlib.Path.home()/'.local/share/machenike-control-v011b'
        spec=importlib.util.spec_from_file_location('external_inventory_ui',base/'external_inventory.py')
        inv=importlib.util.module_from_spec(spec); spec.loader.exec_module(inv)
        state=pathlib.Path.home()/'.local/state/machenike-control/external-decisions-v1.json'
        def read():
            if not state.exists():return {}
            data=json.loads(state.read_text())
            if not isinstance(data,dict):raise ValueError('Cadastro externo inválido')
            return data
        def persist(data):
            import tempfile,os
            state.parent.mkdir(parents=True,exist_ok=True)
            fd,tmp=tempfile.mkstemp(dir=state.parent)
            try:
                with os.fdopen(fd,'w') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
                os.replace(tmp,state)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
        def work():
            catalog=games.scan(); rows,issues=inv.inventory(steam=catalog)
            return catalog,rows,issues,read()
        def done(result,err):
            if err:self.status.setText(str(err));return
            catalog,rows,issues,decisions=result
            dlg=W.QDialog(self);dlg.setWindowTitle('Jogos externos');dlg.resize(650,460)
            layout=W.QVBoxLayout(dlg)
            notice=W.QLabel('Classifique os candidatos. Associações Steam instaladas podem ativar a detecção existente; os demais ficam cadastrados para integração posterior.');notice.setWordWrap(True);layout.addWidget(notice)
            show=W.QCheckBox('Mostrar aplicativos ignorados');layout.addWidget(show)
            scroll=W.QScrollArea();scroll.setWidgetResizable(True);layout.addWidget(scroll,1)
            msg=W.QLabel('');msg.setWordWrap(True);layout.addWidget(msg)
            def refresh(*args):
                panel=W.QWidget(); box=W.QVBoxLayout(panel)
                for r in sorted(rows,key=lambda x:x['name'].casefold()):
                    key=r['provider']+':'+r['key']; d=decisions.get(key,{})
                    if d.get('kind')=='ignored' and not show.isChecked():continue
                    card=W.QFrame();card.setObjectName('card');v=W.QVBoxLayout(card);v.setContentsMargins(6,6,6,6)
                    title=W.QLabel(r['name']+' · '+r['provider']);title.setWordWrap(True);v.addWidget(title)
                    label=W.QLabel({'ignored':'Ignorado','independent':'Jogo independente — automação pendente','steam_pending':'Steam — associação pendente','steam_active':'Steam — associação cadastrada'}.get(d.get('kind'),'Classificação pendente')+(' · AppID '+d['appid'] if d.get('appid') else ''));label.setWordWrap(True);v.addWidget(label)
                    def set_kind(kind,k=key,row=r):
                        try:
                            if decisions.get(k,{}).get('kind')=='steam_active':raise ValueError('Remova a associação ativa pelo comando machenike-game-link antes de reclassificar.')
                            updated=dict(decisions);updated[k]={'kind':kind,'name':row['name'],'origin':row['origin']};persist(updated);decisions.clear();decisions.update(updated);refresh()
                        except Exception as e:msg.setText(str(e))
                    def associate(k=key,row=r):
                        try:
                            if decisions.get(k,{}).get('kind')=='steam_active':raise ValueError('Associação já cadastrada.')
                            choices=[str(g['id'])+' — '+g['name'] for g in catalog]+['Outro AppID Steam (não instalado)']
                            choice,ok=W.QInputDialog.getItem(dlg,'Associar à Steam','Confirme a identidade do jogo:',choices,0,False)
                            if not ok:return
                            if choice==choices[-1]:
                                aid,ok=W.QInputDialog.getText(dlg,'AppID Steam','AppID oficial do jogo:')
                                if not ok:return
                                aid=aid.strip()
                                if not aid.isascii() or not aid.isdigit() or not 0<int(aid)<2**32:raise ValueError('AppID inválido')
                                kind='steam_pending'
                            else:
                                aid=choice.split(' — ',1)[0]
                                exe,_=W.QFileDialog.getOpenFileName(dlg,'Selecione o executável REAL do jogo',str(pathlib.Path(row['origin']).parent))
                                if not exe:return
                                prefix=''
                                if pathlib.Path(exe).suffix.casefold()=='.exe':
                                    prefix=W.QFileDialog.getExistingDirectory(dlg,'Selecione o prefixo Wine real',str(pathlib.Path(row['origin']).parent))
                                    if not prefix:return
                                cmd=[str(pathlib.Path.home()/'.local/bin/machenike-game-link'),'add',aid,exe]
                                if prefix:cmd+=['--prefix',prefix]
                                cp=subprocess.run(cmd,capture_output=True,text=True,timeout=8)
                                if cp.returncode:raise RuntimeError(cp.stderr or cp.stdout)
                                kind='steam_active'
                            updated=dict(decisions);updated[k]={'kind':kind,'appid':aid,'name':row['name'],'origin':row['origin']};persist(updated);decisions.clear();decisions.update(updated);refresh()
                        except Exception as e:msg.setText(str(e))
                    if d.get('kind')=='ignored':self.button(v,'Restaurar candidato',lambda _,fn=set_kind:fn('candidate'))
                    else:
                        self.button(v,'Associar à Steam',lambda _,fn=associate:fn())
                        self.button(v,'Jogo independente',lambda _,fn=set_kind:fn('independent'))
                        self.button(v,'Ignorar aplicativo',lambda _,fn=set_kind:fn('ignored'))
                    box.addWidget(card)
                box.addStretch(1);scroll.setWidget(panel)
            show.toggled.connect(refresh);refresh()
            if issues:msg.setText('Avisos de inventário: '+str(len(issues)))
            self.button(layout,'Fechar',dlg.accept);dlg.exec()
        self.task(work,done)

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

    def reload_profiles(self):
        try:
            self.saved.clear()
            names=profile_names()
            profiles=load(PROFILES)
            self.library_profile_keys=set(profiles)
            self.library_profiles=profiles
            reverse_names={name:key[6:] for key,name in names.items() if isinstance(key,str) and key.startswith('steam:')}
            for key in sorted(profiles,key=lambda k:profile_label(k,names).casefold()):
                color,detail=self.profile_visual(profiles[key])
                label=profile_label(key,names)
                aid=key[6:] if key.startswith('steam:') else reverse_names.get(key,'')
                details=detail.split(' · ')
                if details and details[0].startswith('#'): details=details[1:]
                item=W.QListWidgetItem(label+'\n'+' · '.join(details))
                item.setIcon(G.QIcon(self.card_art(self.steam_art(aid),180,88,color or '')))
                item.setSizeHint(C.QSize(200,140))
                item.setData(C.Qt.ItemDataRole.UserRole,key)
                item.setToolTip(label+'\n'+detail+'\n'+key)
                self.saved.addItem(item)
            self.filter_library()
        except Exception as e:self.status.setText(str(e))
    def save_profile(self):
        try:
            n=self.name.text().strip();
            if not n:raise ValueError('Informe o nome do perfil.')
            key=getattr(self,'a08_profile_key',None)
            if key and n!=getattr(self,'a08_profile_label',None):
                key=None
            key=getattr(self,'a0863_library_key',None) or key or n
            d=load(PROFILES); d[key]=self.data(); save(PROFILES,d); self.reload_profiles(); self.status.setText('Perfil salvo. Nenhuma escrita RGB solicitada.')
        except Exception as e:self.status.setText(str(e))
    def fill(self,n,d):
        self.a0863_library_key=None
        self.edit_timer.stop(); self.pending.clear(); self.suppress=True
        try:
            self.a08_profile_key=n
            self.a08_profile_label=profile_label(n,profile_names())
            self.name.setText(self.a08_profile_label); self.hex.setText(d['hex']); self.bright.setValue(round(d['brightness'])); self.effect.setCurrentIndex(d['effect']); self.speed.setValue(d['speed']);
            for k,c in self.flags.items():c.setChecked(k in d['flags'])
        finally:self.suppress=False
        self.draft.setChecked(True); self.preview.draft=True; self.preview.update(); self.update_visual_label()
        self.nav.setCurrentRow(0); self.status.setText('Perfil carregado para edição. Nenhuma escrita RGB solicitada.')
    def edit_saved_profile(self,item):
        try:
            if item is None:
                return

            key=item.data(C.Qt.ItemDataRole.UserRole)
            profiles=load(PROFILES)

            if key not in profiles:
                raise ValueError('Perfil nao encontrado.')

            self.fill(key,profiles[key])
            self.draft.setChecked(True)
            self.status.setText(
                'Editando perfil salvo. '
                'Nenhuma escrita RGB solicitada.'
            )
        except Exception as e:
            self.status.setText(str(e))

    def load_selected(self):
        try:
            item=self.saved.currentItem();
            if item:
                key=item.data(C.Qt.ItemDataRole.UserRole)
                self.fill(key,load(PROFILES)[key]); self.draft.setChecked(False)
        except Exception as e:self.status.setText(str(e))
    @staticmethod
    def library_normalize(value):
        value=unicodedata.normalize('NFKD',str(value).casefold())
        return ''.join(
            char for char in value
            if not unicodedata.combining(char)
        )

    def set_library_filter(self,index):
        self.library_filter=index
        self.filter_library()

    @staticmethod
    def library_profile_info(profiles,appid,name,colors):
        key='steam:'+str(appid)

        profile=profiles.get(key)

        if profile is None:
            profile=profiles.get(name)

        if profile is not None:
            color=str(
                profile.get('hex','')
            ).upper().lstrip('#')

            if (
                'apply' in profile.get('flags',[])
                and re.fullmatch('[0-9A-F]{6}',color)
            ):
                return (
                    True,
                    'Perfil configurado — Usando cor personalizada',
                    color
                )

            return (
                True,
                'Perfil configurado — Cor preservada',
                None
            )

        color=colors[0] if colors else '00BFEF'

        return (
            False,
            'Sem perfil — Cor automática',
            color
        )

    @staticmethod
    def library_ambient_label(source):
        if source.startswith('Ambiente:'):
            return source

        if source.startswith('Ambiente estimado:'):
            return source

        if source in ('Temática local','Temática'):
            return (
                'Ambientação não identificada'
                ' · Paleta predefinida'
            )

        if source=='Capa local':
            return (
                'Ambientação não identificada'
                ' · Análise da capa'
            )

        return (
            'Ambientação não identificada'
            ' · Cor padrão'
        )

    def filter_library(self,*args):
        if not hasattr(self,'library_cards'):
            return

        if getattr(self,'library_busy',False):
            return

        if not getattr(self,'library_loaded',False):
            return

        tokens=self.library_normalize(
            self.library_search.text()
        ).split()

        visible=0

        for entry in self.library_cards:
            (
                card,indicator,search_key,
                appid,name,swatch,colors
            )=entry

            configured,status,color=self.library_profile_info(
                self.library_profiles,
                appid,name,colors
            )

            indicator.setText(status)

            if color:
                swatch.setStyleSheet(
                    'background-color:#'+color+
                    ';border:1px solid #777777;'
                    'border-radius:4px;'
                )
                swatch.setToolTip('#'+color)
                swatch.show()
            else:
                swatch.hide()

            matches=all(
                token in search_key
                for token in tokens
            )

            allowed=(
                self.library_filter==0
                or (
                    self.library_filter==1
                    and configured
                )
                or (
                    self.library_filter==2
                    and not configured
                )
            )

            show=matches and allowed
            card.setVisible(show)

            if show:
                visible+=1

        total=len(self.library_cards)

        self.library_count.setText(
            f'{visible} de {total} jogos'
            if visible else
            f'Nenhum resultado · {total} jogos na biblioteca'
        )
        self.reflow_library()

    def scan(self,*args,online=False):
        if self.paused or self.library_busy:return
        self.scan_cancel.clear()
        self.library_busy=True
        self.library_loaded=False
        self.library_cards.clear()
        self.library_grid=None
        self.library_grid_signature=None
        self.library_count.setText('Consultando biblioteca…')
        self.lib.setWidget(W.QLabel('Consultando biblioteca local…'))
        def work():
            result=[]
            catalog=games.scan()
            remaining=12
            network=True

            def cover_loader(cover):
                img=G.QImage(str(cover)).scaled(
                    48,48,
                    C.Qt.AspectRatioMode.KeepAspectRatio,
                    C.Qt.TransformationMode.SmoothTransformation
                )
                return games.ambience.rank_environment_pixels(
                    (img.pixelColor(x,y).red(),
                     img.pixelColor(x,y).green(),
                     img.pixelColor(x,y).blue())
                    for y in range(img.height())
                    for x in range(img.width())
                    if img.pixelColor(x,y).alpha()>=128
                )

            for g in catalog:
                if self.scan_cancel.is_set():
                    return None

                if online and network and remaining>0:
                    aid=str(g['id'])
                    meta=games.ambience.read_cache(aid)
                    now=__import__('time').time()

                    if (
                        aid.isdigit()
                        and meta.get('fetched_at',0)<now-90*86400
                        and meta.get('retry_after',0)<now
                    ):
                        # Verificacao pontual antes da requisicao.
                        import monitor
                        if monitor.Detector(catalog).sample():
                            network=False
                        else:
                            try:
                                remaining-=1
                                games.ambience.fetch_metadata(aid)
                            except Exception:
                                network=False

                            if self.scan_cancel.wait(0.75):
                                return None

                cols,source=games.ambient_palette(
                    g,cover_loader
                )
                result.append((g,cols,source))

            return result
        def done(result,err):
            self.library_busy=False
            if self.paused or result is None and not err:
                self.library_loaded=False
                if not self.paused and self.stack.currentIndex()==1:self.scan()
                return
            if err:
                self.library_count.setText('Falha ao consultar biblioteca')
                self.lib.setWidget(W.QLabel(err))
                return
            names=profile_names()
            for g,cols,source in result:
                names['steam:'+str(g['id'])]=g['name']
            try:
                save(PROFILE_NAMES,names)
                self.reload_profiles()
            except Exception as exc:
                self.status.setText(str(exc))
            panel=W.QWidget()
            outer=W.QVBoxLayout(panel)
            outer.setContentsMargins(4,4,4,4)
            l=W.QGridLayout()
            l.setSpacing(6)
            outer.addLayout(l)
            outer.addStretch(1)
            self.library_grid=l
            for g,cols,src in result:
                f=W.QFrame(panel); f.setObjectName('card'); fl=W.QVBoxLayout(f)
                fl.setContentsMargins(6,6,6,6); fl.setSpacing(4)
                art=W.QLabel(); art.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
                art.setPixmap(self.card_art(self.steam_art(g['id'],g.get('cover')),180,80))
                fl.addWidget(art)
                title=W.QLabel(g['name']); title.setWordWrap(True)
                title.setToolTip(g['name']+' · AppID '+str(g['id']))
                fl.addWidget(title)
                environment=W.QLabel(
                    self.library_ambient_label(src)
                )
                environment.setWordWrap(True)
                fl.addWidget(environment)
                indicator=W.QLabel()
                indicator.setObjectName('libraryProfileState')
                indicator.setWordWrap(True)

                state_row=W.QHBoxLayout()
                state_row.addWidget(indicator,1)

                swatch=W.QLabel()
                swatch.setFixedSize(16,16)
                state_row.addWidget(swatch)

                fl.addLayout(state_row)

                suggestion_label=W.QLabel(
                    'Sugestões ambientais'
                    if src.startswith('Ambiente')
                    else 'Cores sugeridas'
                )

                fl.addWidget(suggestion_label)
                row=W.QHBoxLayout()
                for col in cols:
                    b=self.button(row,'',lambda _,n=g,c=col:self.choose(n,c))
                    b.setToolTip('#'+col); b.setAccessibleName('Selecionar cor #'+col)
                    b.setMinimumSize(18,22); b.setMaximumHeight(24)
                    b.setStyleSheet('QPushButton {background-color:#'+col+';border:1px solid #777777;border-radius:4px;padding:0;} QPushButton:hover {border:2px solid #FFFFFF;}')
                fl.addLayout(row); self.button(fl,'Editar',lambda _,n=g:self.choose(n,None))
                appid=str(g['id'])
                search_key=self.library_normalize(
                    g['name']+' '+appid+' '+self.library_ambient_label(src)
                )
                self.library_cards.append(
                    (f,indicator,search_key,appid,g['name'],swatch,list(cols))
                )
            self.lib.setWidget(panel)
            self.library_loaded=True
            self.filter_library()
        self.task(work,done)
    def choose(self,n,col):
        try:
            profiles=load(PROFILES)
            game=n
            steam_key='steam:'+str(game['id'])
            name=game['name']

            # Prioridade ao AppID, seguida pelo perfil antigo.
            if steam_key in profiles:
                key=steam_key
            elif name in profiles:
                key=name
            else:
                key=steam_key

            existed=key in profiles

            names=profile_names()
            names[steam_key]=name
            save(PROFILE_NAMES,names)

            d=dict(profiles.get(key,{
                'hex':'00BFEF',
                'brightness':75,
                'effect':0,
                'speed':1000,
                'flags':['apply','brightness','breathing']
            }))

            # Selecionar uma cor salva imediatamente.
            if col is not None:
                if not re.fullmatch('[0-9A-Fa-f]{6}',col):
                    raise ValueError('Cor sugerida invalida')

                d['hex']=col.upper()

                flags=list(d['flags'])
                if 'apply' not in flags:
                    flags.append('apply')

                d['flags']=flags
                profiles[key]=d
                save(PROFILES,profiles)
                self.reload_profiles()

            # Editar conserva a chave do perfil original.
            self.fill(key,d)
            self.a0863_library_key=key

            if col is not None:
                action='Perfil atualizado: ' if existed else 'Perfil criado: '
                self.status.setText(
                    action+name+' · #'+d['hex']
                    +' · Nenhuma escrita RGB solicitada.'
                )
            elif existed:
                self.status.setText(
                    'Editando perfil existente: '+name
                )

        except Exception as e:
            self.status.setText(str(e))
    def quit_interface(self):
        self.closing=True
        self.close()
    def closeEvent(self,e):
        if not self.closing and self.tray is not None and self.tray.isVisible():
            e.ignore(); self.to_tray(); return
        self.closing=True; self.sync_activity(); self.live.set_enabled(False)
        if self.tray:self.tray.hide()
        if self.jobs:
            e.ignore(); self.hide()
        else:
            e.accept(); W.QApplication.instance().quit()
STYLE='''QWidget{color:#dce5ef;font-size:12px} QMainWindow,QWidget#root{background:#101722} QLabel,QCheckBox{background:transparent} QFrame#side,QFrame#card{background:#192434;border:1px solid #2a3b50;border-radius:10px} QLabel#brand{font-size:16px;font-weight:800;color:#5ed5ff} QLabel#section{font-size:15px;font-weight:700;color:#a6dcec} QLabel#title{font-size:21px;font-weight:700} QLabel#head{background:#192c3b;border-radius:8px;padding:7px;color:#8ee0ef} QPushButton{background:#24354a;border:1px solid #39546a;border-radius:6px;padding:5px} QPushButton:hover{background:#31516a} QPushButton:disabled{color:#718096} QLineEdit,QComboBox,QSpinBox,QPlainTextEdit,QListWidget{background:#141f2e;border:1px solid #30445b;border-radius:6px;padding:3px} QListWidget::item{padding:8px} QListWidget::item:selected{background:#19506a;color:#d9f7ff} QSlider::groove:horizontal{height:5px;background:#344a60;border-radius:2px} QSlider::handle:horizontal{background:#48c9ef;width:15px;margin:-5px 0;border-radius:7px}'''
def main():
    app=W.QApplication(sys.argv); app.setQuitOnLastWindowClosed(False); app.setApplicationName('Machenike Control'); app.setDesktopFileName('io.github.RotaryMaster.MachenikeControl'); app.setWindowIcon(G.QIcon(str(HERE/'machenike-control.svg'))); app.setStyle('Fusion'); app.setStyleSheet(STYLE); guard=WheelGuard(app); app.installEventFilter(guard); win=Window(); area=app.primaryScreen().availableGeometry(); win.resize(min(1280,max(320,area.width()-24)),min(680,max(240,area.height()-24))); win.show() if '--tray' not in sys.argv or win.tray is None else None; sys.exit(app.exec())
if __name__=='__main__':main()
