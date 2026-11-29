#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/.local/share/machenike-control-v011b"
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import app, json, socket, struct, fcntl, importlib.util, re
print('=== A06b — GATT BAS / SOMENTE LEITURA ===',flush=True)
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
            bas=[]
            for lo,hi,u in services:
                print(f'SERVICE {lo:04x}-{hi:04x} {u}')
                if uuid(u)=='180f': bas.append((lo,hi))
            if not bas: print('BAS 180F AUSENTE na descoberta de serviços primários.')
            for lo,hi in bas:
                for decl,h,props,u in g.discover_chars(s,lo,hi):
                    print(f'CHAR {h:04x} {u} properties={props:02x}')
                    if uuid(u) not in ('2a19','2bed') or not props&2: continue
                    req=b'\x0a'+struct.pack('<H',h)
                    s.sendall(req)
                    r=s.recv(512)
                    if r[:1]!=b'\x0b': print('READ não confirmado:',r.hex()); continue
                    value=r[1:]; print('READ',u,value.hex(' '))
                    if uuid(u)=='2a19' and len(value)==1 and value[0]<=100: print(f'BATERIA BAS: {value[0]}%')
    except OSError as e:
        print(f'BLE indisponível: {type(e).__name__}, errno={e.errno}. Resultado inconclusivo.')
        raise SystemExit(1)
print('=== CONCLUIDO: nenhuma escrita ATT, RGB ou configuração ===')
PY
