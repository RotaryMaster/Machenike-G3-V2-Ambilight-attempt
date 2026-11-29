#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/.local/share/machenike-control-v011b"
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import app, json, socket, struct, fcntl, importlib.util, re
print('=== A06c — GATT FF12 / SOMENTE LEITURA ===',flush=True)
mac=json.loads(app.CACHE.read_text()).get('mac','')
if not re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',mac):
    raise SystemExit('Sem endereço BLE validado em cache. Abra a interface normalmente primeiro.')
p=app.TOOLS/'g3v2-le-gatt-discover-readonly.py'
spec=importlib.util.spec_from_file_location('gatt_readonly',p)
g=importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
def uuid(u):
    u=str(u).lower().removeprefix('0x')
    if u.endswith('-0000-1000-8000-00805f9b34fb') and u.startswith('0000'): return u[4:8]
    return u
with open(app.STATE/'operation.lock','a') as lock:
    try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: raise SystemExit('Backend ocupado; execute novamente quando estiver ocioso.')
    try:
        with socket.socket(socket.AF_BLUETOOTH,socket.SOCK_SEQPACKET,socket.BTPROTO_L2CAP) as s:
            s.settimeout(3); s.bind((socket.BDADDR_ANY,0,4,socket.BDADDR_LE_PUBLIC)); s.connect((mac.upper(),0,4,socket.BDADDR_LE_PUBLIC))
            services=g.discover_services(s)
            ff=[]
            for lo,hi,u in services:
                print(f'SERVICE {lo:04x}-{hi:04x} {u}')
                if uuid(u)=='ff12': ff.append((lo,hi))
            if not ff: print('FF12 AUSENTE na descoberta de serviços primários.')
            if len(ff)>1: raise SystemExit('FF12 ambíguo; leitura cancelada.')
            for lo,hi in ff:
                for decl,h,props,u in g.discover_chars(s,lo,hi):
                    print(f'CHAR {h:04x} {u} properties={props:02x}')
                    if not lo <= decl < h <= hi: raise RuntimeError('Handle fora da faixa FF12')
                    if not props&2:
                        print('  Sem propriedade READ; ignorada.')
                        continue
                    req=b'\x0a'+struct.pack('<H',h)
                    s.sendall(req)
                    r=s.recv(512)
                    if r[:1]!=b'\x0b': print('READ não confirmado:',r.hex()); continue
                    value=r[1:]; print('READ',u,value.hex(' '))
                    print('  Valor bruto; significado não determinado.')
    except OSError as e:
        print(f'BLE indisponível: {type(e).__name__}, errno={e.errno}. Resultado inconclusivo.')
        raise SystemExit(1)
print('=== CONCLUIDO: nenhuma escrita ATT, RGB ou configuração ===')
PY
