#!/usr/bin/env python3
import rgb
import ipc
import games
import monitor
import traceback
import argparse, pathlib, subprocess, sys, re, os, json, threading, queue, time, importlib.util
ROOT=next((p for p in [pathlib.Path(os.environ.get('MACHENIKE_REPO','/nonexistent')),pathlib.Path.home()/'Projetos/machenike-control',pathlib.Path.home()/'.local/share/machenike-control-v01/research'] if (p/'tools/g3v2-le-android-identity-b7.py').is_file()),pathlib.Path('/nonexistent'))
TOOLS=ROOT/'tools'

def audit_event(event, **data):
    if os.environ.get('MACHENIKE_AUDIT')=='1':
        print('AUDIT '+json.dumps({'event':event,'pid':os.getpid(),'t':time.monotonic(),**data},ensure_ascii=False),flush=True)

def inventory():
    rows=[]
    for p in sorted(pathlib.Path('/sys/class/hidraw').glob('hidraw*')):
        try:
            u=dict(x.split('=',1) for x in (p/'device/uevent').read_text().splitlines() if '=' in x)
            real=str((p/'device').resolve()); ident=u.get('HID_ID',''); name=u.get('HID_NAME','')
            rows.append(dict(node='/dev/'+p.name,id=ident,name=name,path=real,known='0000413D:00002131' in ident.upper() and ':1.1/' in real))
        except OSError: pass
    return rows

def tool(name,*args):
    p=TOOLS/name
    if not p.is_file(): raise RuntimeError('Arquivo de suporte ausente: '+str(p))
    r=subprocess.run([sys.executable,str(p),*args],capture_output=True,text=True,timeout=90)
    out=r.stdout+r.stderr
    if r.returncode: raise RuntimeError(out or f'Falha {r.returncode}')
    return out

def ble(mac):
    if not re.fullmatch(r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}',mac): raise ValueError('MAC inválido')
    out=tool('g3v2-le-android-identity-b7.py','--address',mac)
    if not re.search(r'ID lógico 1006:2011, firmware 1\.48\b',out): raise RuntimeError('Identidade não confirmada:\n'+out)
    m=re.search(r'B7 lógico: ((?:[0-9A-F]{2} ){5}[0-9A-F]{2})\b',out)
    if not m: raise RuntimeError('B7 não confirmado:\n'+out)
    return bytes.fromhex(m[1]),out

def hid():
    if len([r for r in inventory() if r['known']])!=1: raise RuntimeError('Interface 413D:2131 MI_01 não encontrada univocamente. Nenhum pacote enviado.')
    out=tool('g3v2-light-state-readonly.py')
    if 'ZXPC_APP: OK' not in out: raise RuntimeError('Identidade não confirmada')
    m=re.search(r'raw\[6\]: ((?:[0-9A-F]{2} ){5}[0-9A-F]{2})\b',out)
    if not m: raise RuntimeError('B7 não confirmado:\n'+out)
    return bytes.fromhex(m[1]),out

def summary(b):
    return f'RGB #{b[:3].hex().upper()} | brilho bruto {b[5]} | breathing flag {b[4]>>7} | velocidade bruta {int.from_bytes(b[3:5],"little")&32767}'

def receiver():
    result=[]
    for p in pathlib.Path('/sys/bus/usb/devices').glob('*'):
        try:
            def read(n): return (p/n).read_text().strip()
            if (read('idVendor'),read('idProduct'))==('045e','028e') and read('manufacturer').lower()=='zhixu':
                result.append(str(p.name))
        except OSError: pass
    return result

STATE=pathlib.Path.home()/'.local/state/machenike-control'
CACHE=STATE/'ble-address-v06.json'
PROFILES=STATE/'profiles-v06.json'
MAC=re.compile(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}')

def save_json(path,data):
    import tempfile
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f: json.dump(data,f); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def load_json(path,default):
    try: return json.loads(path.read_text())
    except FileNotFoundError: return default

def known_addresses():
    r=subprocess.run(['bluetoothctl','devices'],capture_output=True,text=True,timeout=5,check=True)
    clean=re.sub(r'\x1b\[[0-9;]*m','',r.stdout)
    return {x.upper() for x in re.findall(r'^Device ((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}) G3V2 APP\s*$',clean,re.M)}

def scan_addresses():
    # Observe fresh scan events, not stale entries in BlueZ's device cache.
    import selectors
    pattern=re.compile(r'Device ((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}) (?:Name: |Alias: )?G3V2 APP(?:\s|$)')
    known=known_addresses()
    if len(known)>1: raise RuntimeError('Mais de um G3V2 APP conhecido; busca ambígua.')
    started=time.monotonic(); found=set(); buf=b''
    with subprocess.Popen(['bluetoothctl','--timeout','4','scan','on'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as proc:
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout,selectors.EVENT_READ)
                deadline=started+4.5
                while time.monotonic()<deadline:
                    if not sel.select(max(0,deadline-time.monotonic())): break
                    chunk=os.read(proc.stdout.fileno(),4096)
                    if not chunk: break
                    buf+=chunk
                    lines=buf.split(b'\n'); buf=lines.pop()
                    for line in lines:
                        clean=re.sub(r'\x1b\[[0-9;]*[A-Za-z]','',line.decode(errors='replace'))
                        match=pattern.search(clean)
                        if match: found.add(match[1].upper())
                    if len(found)>1 or found and known and found!=known: raise RuntimeError('Descoberta ambígua; nenhuma escrita.')
                    if found: break
        finally:
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
    matches=known_addresses() | found
    if len(matches)!=1: raise RuntimeError('G3V2 APP não encontrado de forma única. Ligue o controle e tente novamente.')
    print(f'Descoberta: {time.monotonic()-started:.3f}s (evento novo: {bool(found)})',flush=True)
    return next(iter(matches))

def discover_address(force=False):
    if not force:
        cached=load_json(CACHE,{}).get('mac','')
        if MAC.fullmatch(cached):
            print('BLE: endereço validado em cache',flush=True); return cached
        matches=known_addresses()
        if len(matches)==1:
            print('BLE: candidato conhecido pelo BlueZ',flush=True); return next(iter(matches))
        if len(matches)>1: raise RuntimeError('Mais de um G3V2 APP conhecido.')
    return scan_addresses()

def transact(mode,values):
    started=time.monotonic(); mac=discover_address()
    operation=lambda address: rgb.operate(TOOLS,address,mode,values)
    try: value,detail=operation(mac)
    except rgb.ConnectError as exc:
        print(f'BLE: conexão direta falhou após {time.monotonic()-started:.3f}s: {exc!r}',flush=True)
        try:
            print('BLE: segunda tentativa direta (antes de qualquer comando)',flush=True)
            value,detail=operation(mac)
        except rgb.ConnectError as exc:
            print(f'BLE: segunda conexão falhou após {time.monotonic()-started:.3f}s: {exc!r}',flush=True)
            mac=discover_address(force=True); value,detail=operation(mac)
    save_json(CACHE,{'mac':mac})
    total=time.monotonic()-started
    print(f'TEMPO TOTAL: {total:.3f}s',flush=True)
    return value,f'{detail} Total: {total:.2f}s'

def gui():
    import gi
    gi.require_version('Gtk','4.0'); gi.require_version('Adw','1')
    from gi.repository import Gtk, Adw, GLib
    app=Adw.Application(application_id='io.github.rotarymaster.MachenikeControlV011B')
    def activate(app):
        win=Adw.ApplicationWindow(application=app,title='Machenike Control 0.11B',default_width=660,default_height=580)
        box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12); win.set_content(box); box.append(Adw.HeaderBar())
        body=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12,margin_start=20,margin_end=20,margin_bottom=20); box.append(body)
        title=Gtk.Label(label='Iluminação · Machenike G3 V2',xalign=0); title.add_css_class('title-1'); body.append(title)
        status=Gtk.Label(label='Dongle detectado · BLE sob demanda' if receiver() else 'BLE sob demanda',xalign=0,wrap=True); body.append(status)
        hexentry=Gtk.Entry(placeholder_text='HEX (ex. 00FF00)',max_length=7); picker=Gtk.ColorButton(); picker.set_use_alpha(False)
        edit=Gtk.Box(spacing=8); edit.append(hexentry); edit.append(picker)
        def picked(*_):
            c=picker.get_rgba(); hexentry.set_text(''.join(f'{round(v*255):02X}' for v in (c.red,c.green,c.blue))); flags['apply'].set_active(True)
        picker.connect('color-set',picked)
        brightness=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,100,1); brightness.set_hexpand(True); brightness.set_draw_value(True); brightness.set_value(50)
        effect=Gtk.DropDown.new_from_strings(['Sólido','Breathing']); speed=Gtk.SpinButton.new_with_range(0,32767,1); speed.set_value(1000)
        flags={}
        for key,label,widget in [('apply','Cor RGB',edit),('brightness','Brilho (%)',brightness),('breathing','Modo (experimental)',effect),('speed','Velocidade bruta (experimental)',speed)]:
            row=Gtk.Box(spacing=8); check=Gtk.CheckButton(label=label); flags[key]=check; row.append(check); row.append(widget); body.append(row)
        body.append(Gtk.Label(label='Marque apenas os parâmetros que deseja alterar. A velocidade ainda não tem unidade validada.',wrap=True,xalign=0))
        profiles=load_json(PROFILES,{})
        profilebar=Gtk.Box(spacing=8); body.append(profilebar)
        name=Gtk.Entry(placeholder_text='Nome do perfil'); profilebar.append(name)
        saved=Gtk.DropDown.new_from_strings(sorted(profiles)); profilebar.append(saved)
        def save_profile(*_):
            n=name.get_text().strip()
            if not n: status.set_text('Informe nome do perfil.'); return
            h=hexentry.get_text().strip().lstrip('#')
            if flags['apply'].get_active() and not re.fullmatch(r'[0-9a-fA-F]{6}',h): status.set_text('HEX inválido'); return
            profiles[n]={'hex':h,'brightness':brightness.get_value(),'effect':effect.get_selected(),'speed':speed.get_value_as_int(),'flags':[k for k,v in flags.items() if v.get_active()]}
            save_json(PROFILES,profiles); saved.set_model(Gtk.StringList.new(sorted(profiles))); status.set_text('Perfil salvo localmente.')
        def load_profile(*_):
            item=saved.get_selected_item()
            if item is None: return
            n=item.get_string(); d=profiles[n]; name.set_text(n); hexentry.set_text(d['hex']); brightness.set_value(d['brightness']); effect.set_selected(d['effect']); speed.set_value(d['speed'])
            for k,v in flags.items(): v.set_active(k in d['flags'])
            status.set_text('Perfil carregado. Clique Aplicar para enviar.')
        for label,cb in [('Salvar perfil',save_profile),('Carregar',load_profile)]:
            btn=Gtk.Button(label=label); btn.connect('clicked',cb); profilebar.append(btn)
        def open_games(*_):
            w=Adw.Window(transient_for=win,title='Biblioteca Steam · sugestões locais',default_width=760,default_height=580)
            outer=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8); w.set_content(outer); outer.append(Adw.HeaderBar())
            info=Gtk.Label(label='Buscando jogos instalados…',wrap=True); outer.append(info)
            sc=Gtk.ScrolledWindow(vexpand=True); outer.append(sc); rows=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8,margin_start=16,margin_end=16); sc.set_child(rows)
            def populate(items,error):
                info.set_text(error or f'{len(items)} jogos Steam encontrados. Carregar sugestão não envia comandos.')
                from gi.repository import Gdk
                for game,colors,source in items:
                    line=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=5); rows.append(line)
                    label=Gtk.Label(label=game['name']+' · '+(source if colors else 'Sem paleta local'),xalign=0,wrap=True); line.append(label)
                    choices=Gtk.Box(spacing=6); line.append(choices)
                    def choose(_,g=game,c=None):
                        existing=profiles.get(g['name'])
                        name.set_text(g['name'])
                        if existing:
                            hexentry.set_text(existing['hex']); brightness.set_value(existing['brightness']); effect.set_selected(existing['effect']); speed.set_value(existing['speed'])
                            for k,v in flags.items(): v.set_active(k in existing['flags'])
                        else:
                            hexentry.set_text(''); brightness.set_value(75); effect.set_selected(0)
                            for k,v in flags.items(): v.set_active(k in ('brightness','breathing'))
                        if c:
                            hexentry.set_text(c); flags['apply'].set_active(True)
                        status.set_text('Perfil carregado para edição. Nenhum comando enviado.'); w.close()
                    for color in colors:
                        button=Gtk.Button(); content=Gtk.Box(spacing=5)
                        swatch=Gtk.DrawingArea(content_width=22,content_height=22)
                        def draw(area,cr,width,height,c=color):
                            cr.set_source_rgb(*(int(c[i:i+2],16)/255 for i in (0,2,4))); cr.rectangle(1,1,width-2,height-2); cr.fill()
                        swatch.set_draw_func(draw); content.append(swatch); content.append(Gtk.Label(label='#'+color)); button.set_child(content)
                        button.connect('clicked',lambda b,g=game,c=color:choose(b,g,c)); choices.append(button)
                    custom=Gtk.Button(label='Editar perfil' if game['name'] in profiles else 'Personalizar')
                    custom.connect('clicked',lambda b,g=game:choose(b,g)); choices.append(custom)
                    rows.append(Gtk.Separator())
                return False
            def work():
                try:
                    cachepath=STATE/'palettes-v08.json'
                    try: cache=load_json(cachepath,{})
                    except (ValueError,OSError): cache={}
                    items=[]; fresh={}
                    for g in games.scan():
                        cover=g['cover']; stamp=None
                        if cover:
                            try: stamp=[str(cover),cover.stat().st_mtime_ns,cover.stat().st_size]
                            except OSError: pass
                        old=cache.get(g['id'],{})
                        if old.get('stamp')==stamp and old.get('name')==g['name'] and 'colors' in old:
                            colors,source=old['colors'],old['source']
                        else: colors,source=games.suggestions(g)
                        fresh[g['id']]={'stamp':stamp,'name':g['name'],'colors':colors,'source':source}
                        items.append((g,colors,source))
                    if fresh!=cache: save_json(cachepath,fresh)
                    GLib.idle_add(populate,items,None)
                except Exception: GLib.idle_add(populate,[],traceback.format_exc())
            w.present(); threading.Thread(target=work,daemon=True).start()
        gamebtn=Gtk.Button(label='Biblioteca de jogos Steam'); gamebtn.connect('clicked',open_games); body.append(gamebtn)
        auto=Gtk.CheckButton(label='Perfis automáticos (preferência permanente)'); body.append(auto)
        auto.set_sensitive(False)
        service_status=Gtk.Label(label='Consultando serviço…',wrap=True,xalign=0); body.append(service_status)
        bar=Gtk.Box(spacing=8); body.append(bar); buttons=[]; busy=[False]; updating=[False]; querying=[False]
        exp=Gtk.Expander(label='Diagnóstico'); body.append(exp); scroll=Gtk.ScrolledWindow(min_content_height=130); log=Gtk.TextView(editable=False,monospace=True,wrap_mode=Gtk.WrapMode.WORD_CHAR); scroll.set_child(log); exp.set_child(scroll)
        def finish(value,detail):
            busy[0]=False
            for b in buttons:b.set_sensitive(True)
            status.set_text(summary(value)+' — '+detail if value else detail); log.get_buffer().set_text(detail)
            return False
        def update_service(r,error):
            querying[0]=False
            if error: service_status.set_text(error); auto.set_sensitive(False); return False
            updating[0]=True; auto.set_active(r['enabled']); updating[0]=False; auto.set_sensitive(not busy[0]);
            service_status.set_text(('Automação ativa' if r['enabled'] else 'Automação desativada')+' · '+(', '.join(v[0] for v in r['sessions'].values()) or 'Nenhum jogo')+' · '+r['detail']+(' · recuperação pendente' if r['blocked'] else ''))
            return False
        def refresh():
            if not querying[0] and not busy[0]:
                querying[0]=True
                def work():
                    try: GLib.idle_add(update_service,ipc.request('status')['status'],None)
                    except Exception as e: GLib.idle_add(update_service,None,str(e))
                threading.Thread(target=work,daemon=True).start()
            return True
        def control(mode,**kw):
            if busy[0]: return
            busy[0]=True; auto.set_sensitive(False)
            for b in buttons:b.set_sensitive(False)
            def work():
                try:
                    r=ipc.request(mode,**kw); GLib.idle_add(finish,None,r.get('detail','Preferência salva.'))
                except Exception as e: GLib.idle_add(finish,None,str(e))
            threading.Thread(target=work,daemon=True).start()
        def toggle(*_):
            if not updating[0]: control('enable',enabled=auto.get_active())
        auto.connect('toggled',toggle)
        recovery=Gtk.Button(label='Recuperar sessão automática'); recovery.connect('clicked',lambda *_:control('recover')); body.append(recovery); buttons.append(recovery)
        GLib.timeout_add_seconds(3,refresh); refresh()
        def run(mode):
            if busy[0]: return
            values={}
            if mode=='combined':
                try:
                    if flags['apply'].get_active():
                        h=hexentry.get_text().strip().lstrip('#')
                        if not re.fullmatch(r'[0-9a-fA-F]{6}',h): raise ValueError('HEX inválido')
                        values['apply']=bytes.fromhex(h)
                    if flags['brightness'].get_active(): values['brightness']=round(brightness.get_value()*255/100)
                    if flags['breathing'].get_active(): values['breathing']=effect.get_selected()==1
                    if flags['speed'].get_active(): values['speed']=speed.get_value_as_int()
                    if not values: raise ValueError('Marque um parâmetro para alterar.')
                except ValueError as e: status.set_text(str(e)); return
            busy[0]=True
            for b in buttons:b.set_sensitive(False)
            status.set_text('Localizando e consultando controle…')
            def worker():
                try:
                    value,detail=ipc.transact(mode,values)
                    GLib.idle_add(finish,value,detail)
                except Exception:
                    detail=traceback.format_exc(); print(detail,flush=True); GLib.idle_add(finish,None,detail)
            threading.Thread(target=worker,daemon=True).start()
        for label,mode in [('Aplicar','combined'),('Restaurar original','restore'),('Ler estado','read')]:
            b=Gtk.Button(label=label); b.connect('clicked',lambda _,m=mode:run(m)); bar.append(b); buttons.append(b)
            if mode=='combined': b.add_css_class('suggested-action')
        win.present()
    app.connect('activate',activate); app.run([])

def main():
    p=argparse.ArgumentParser(); p.add_argument('--selftest',action='store_true'); a=p.parse_args()
    if a.selftest:
        assert summary(bytes.fromhex('00 FF FF 00 00 FF')).startswith('RGB #00FFFF'); assert isinstance(receiver(),list)
        try: ble('invalid')
        except ValueError: pass
        else: raise AssertionError('MAC guard')
        spec=importlib.util.spec_from_file_location('codec',TOOLS/'g3v2-android-keylinker-codec.py'); codec=importlib.util.module_from_spec(spec); spec.loader.exec_module(codec); codec.selftest()
        wire,serial=rgb.frame(codec,bytes.fromhex('00FF000000FF')); plain=codec.decode(wire)
        assert plain[:5]==bytes.fromhex('372C810006') and plain[5:-1]==bytes.fromhex('00FF000000FF') and codec.crc8(plain[:-1])==plain[-1]
        original=bytes.fromhex('FFFFFF3412FF')
        assert rgb.target_for(original,'brightness',128)==bytes.fromhex('FFFFFF341280')
        assert rgb.target_for(original,'breathing',True)==bytes.fromhex('FFFFFF3492FF')
        assert rgb.target_for(bytes.fromhex('FFFFFF3492FF'),'speed',1000)==bytes.fromhex('FFFFFFE883FF')
        assert rgb.target_for(original,'apply',bytes.fromhex('00FF00'))==bytes.fromhex('00FF003412FF')
        assert rgb.combined(original,{'brightness':64,'apply':bytes.fromhex('00FF00')})==bytes.fromhex('00FF00341240')
        games.selftest()
        monitor.selftest()
        print('Autoteste offline OK')
    else: gui()
if __name__=='__main__': main()
