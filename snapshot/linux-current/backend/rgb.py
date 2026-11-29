import errno
import time, contextlib, hashlib, importlib.util, json, os, pathlib, socket, tempfile, fcntl


def frame(codec, lamp, counter=1, nonce=0):
    if len(lamp)!=6 or not 0<=counter<=7: raise ValueError('Formato inválido')
    # Family framing: single fragment, independent write counter; experimental on G3V2 BLE.
    serial=((counter&1)<<7)|counter
    p=bytes([0x37,(counter<<5)|12,serial,nonce,6])+lamp
    p+=bytes([codec.crc8(p)])
    wire=codec.encode(p)
    if codec.decode(wire)!=p: raise RuntimeError('Codec inconsistente')
    return wire,serial

class ConnectError(RuntimeError): pass

# A05a: only transport failures before a lighting write are retryable.
@contextlib.contextmanager
def prewrite_transport(stage):
    try:
        yield
    except OSError as exc:
        transient = (errno.EAGAIN, errno.EINTR, errno.ETIMEDOUT,
                     errno.ENOTCONN, errno.ECONNRESET, errno.ECONNABORTED,
                     errno.ECONNREFUSED, errno.EHOSTDOWN, errno.EHOSTUNREACH,
                     errno.ENETDOWN, errno.ENETUNREACH, errno.EPIPE)
        if isinstance(exc, TimeoutError) or exc.errno in transient:
            raise ConnectError(f'{stage}: transporte BLE indisponível antes de 0x37: {exc}') from exc
        raise

@contextlib.contextmanager
def session(tools,mac):
    spec=importlib.util.spec_from_file_location('ble_verified',tools/'g3v2-le-android-identity-b7.py')
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    if not m.MAC_RE.fullmatch(mac): raise ValueError('MAC inválido')
    m.android.selftest()
    with socket.socket(socket.AF_BLUETOOTH,socket.SOCK_SEQPACKET,socket.BTPROTO_L2CAP) as s:
        started=time.monotonic()
        s.settimeout(1.5); s.bind((socket.BDADDR_ANY,0,4,socket.BDADDR_LE_PUBLIC))
        try: s.connect((mac.upper(),0,4,socket.BDADDR_LE_PUBLIC))
        except OSError as e: raise ConnectError(f"{type(e).__name__}: errno={e.errno}; {e}; duração={time.monotonic()-started:.3f}s") from e
        print(f'Conexão BLE: {time.monotonic()-started:.3f}s',flush=True); started=time.monotonic(); s.settimeout(5)
        with prewrite_transport("GATT/identidade"):
            matches=[(lo,hi) for lo,hi,u in m.base.gatt.discover_services(s) if u==m.base.KEYLINKER_SVC]
            if len(matches)!=1: raise RuntimeError('Serviço não confirmado')
            chars=m.base.gatt.discover_chars(s,*matches[0]); tx=[c for c in chars if c[3]==m.base.KEYLINKER_WRITE and c[2]&8]; rx=[c for c in chars if c[3]==m.base.KEYLINKER_NOTIFY and c[2]&16]
            if len(tx)!=1 or len(rx)!=1: raise RuntimeError('GATT divergente')
            t,n=tx[0][1],rx[0][1]; end=min([c[0]-1 for c in chars if c[0]>rx[0][0]] or [matches[0][1]])
            c=m.base.find_cccd(s,n+1,end)
            if m.base.read_cccd(s,c) not in (b'\x01',b'\x01\x00'): raise RuntimeError('CCCD divergente')
            m.write_request(s,c,b'\x01\x00',[])
            print(f'GATT + assinatura: {time.monotonic()-started:.3f}s',flush=True)
            seq=m.android.AndroidSerial()
            def query(op,payload): return m.parse_one_frame_reply(m.query(s,t,n,op,seq.next(),payload,5))
            ident=query(0x91,b'')
            if len(ident)!=7 or ident[:6]!=bytes.fromhex('100620110148'): raise RuntimeError('Identidade/firmware divergente')
        def read():
            b=query(0xB7,b'\x00')
            if len(b)!=6: raise RuntimeError('B7 divergente')
            return b
        def write(b):
            wire,serial=frame(m.android,b,1,m.android.nonce())
            print('0x37: uma única tentativa experimental',flush=True)
            s.settimeout(5); early=[]; m.write_request(s,t,wire,early)
            # ACK ATT alone is not proof; require subsequent B7 readback.
            try: m.await_matching_notify(s,n,serial,early,2)
            except (TimeoutError,socket.timeout): print('Sem resposta de aplicação; verificando B7',flush=True)
        yield read,write

def target_for(current, mode, value):
    if len(current)!=6: raise ValueError('B7 inválido')
    if mode=='apply':
        if not isinstance(value,bytes) or len(value)!=3: raise ValueError('RGB inválido')
        return value+current[3:]
    if mode=='brightness':
        if type(value) is not int or not 0<=value<=255: raise ValueError('Brilho inválido')
        return current[:5]+bytes([value])
    if mode=='breathing':
        if type(value) is not bool: raise ValueError('Modo inválido')
        return current[:4]+bytes([(current[4]&127)|(128 if value else 0)])+current[5:]
    if mode=='speed':
        if type(value) is not int or not 0<=value<=32767: raise ValueError('Velocidade inválida')
        return current[:3]+(value|((current[4]&128)<<8)).to_bytes(2,'little')+current[5:]
    raise ValueError('Modo inválido')

def combined(current, values):
    for mode, value in values.items():
        current=target_for(current,mode,value)
    return current

def gaming_target(current):
    return combined(current, {'apply':bytes.fromhex('0055ff'),'brightness':140,'breathing':True,'speed':3000})

def operate(tools,mac,mode,rgb=None):
    if mode not in ('apply','restore','brightness','breathing','speed','combined','read','auto_apply','auto_restore','policy_off','policy_on','policy_gaming','reconnect_verify'): raise ValueError('Modo inválido')
    if mode in ('combined','auto_apply'): combined(bytes(6),rgb)
    elif mode not in ('restore','read','auto_restore','policy_off','policy_on','policy_gaming','reconnect_verify'): target_for(bytes(6),mode,rgb)
    folder=pathlib.Path.home()/'.local/state/machenike-control'; folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    key=hashlib.sha256(mac.upper().encode()).hexdigest(); path=folder/(key+'.json')
    with open(folder/'operation.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with session(tools,mac) as (read,write):
            with prewrite_transport('B7 inicial'):
                current=read()
            print('B7 inicial:',current.hex(' '),flush=True)
            if mode=='read': return current,'Leitura confirmada; zero escritas.'
            apath=folder/(key+'.auto.json')
            ppath=folder/(key+'.policy.json')
            if mode=='reconnect_verify':
                # Only restore a previously confirmed temporary target, on the same controller.
                if not isinstance(rgb,bytes) or len(rgb)!=6: raise RuntimeError('Alvo de reconexão inválido.')
                files=list(folder.glob('*.auto.json'))+list(folder.glob('*.policy.json'))
                if len(files)!=1 or files[0] not in (apath,ppath): raise RuntimeError('Backup de reconexão ausente ou divergente.')
                data=json.loads(files[0].read_text()); original=bytes.fromhex(data['original']); target=bytes.fromhex(data['target'])
                if len(original)!=6 or target!=rgb: raise RuntimeError('Alvo de reconexão divergente.')
                if current==target: return current,'Reconexão: B7 já correto; zero escritas.'
                if current!=original: raise RuntimeError('Reconexão: B7 inesperado; backup preservado.')
                write(target); after=read()
                if after!=target: raise RuntimeError('Reconexão: B7 não confirmou; sem reenvio.')
                return after,'Reconexão: perfil reaplicado e confirmado.'
            policies=list(folder.glob('*.policy.json'))
            if policies and policies!=[ppath]: raise RuntimeError('Backup de política pertence a outro controle.')
            if mode in ('policy_off','policy_on','policy_gaming'):
                if list(folder.glob('*.auto.json')): raise RuntimeError('Perfil de jogo pendente; política não aplicada.')
                if ppath.exists():
                    data=json.loads(ppath.read_text()); original=bytes.fromhex(data['original']); off=bytes.fromhex(data['target'])
                    if len(original)!=6 or off not in (original[:5]+b'\x00',gaming_target(original)): raise RuntimeError('Backup de política inválido.')
                    if current not in (original,off): raise RuntimeError('B7 divergente do backup de política; preservado.')
                    if mode in ('policy_off','policy_gaming'):
                        desired=gaming_target(original) if mode=='policy_gaming' else original[:5]+b'\x00'
                        if off!=desired: raise RuntimeError('Política diferente; restaure primeiro.')
                        if current==off: return current,'RGB apagado já confirmado.'
                        raise RuntimeError('Política interrompida antes da confirmação; use Recuperar sessão automática.')
                    target=original
                elif mode=='policy_on': return current,'Sem backup de política; zero escritas.'
                else:
                    target=gaming_target(current) if mode=='policy_gaming' else current[:5]+b'\x00'
                    if target==current: return current,'RGB já está com brilho zero; zero escritas.'
                    fd,tmp=tempfile.mkstemp(dir=folder)
                    try:
                        with os.fdopen(fd,'w') as f:
                            json.dump({'original':current.hex(),'target':target.hex()},f); f.flush(); os.fsync(f.fileno())
                        os.replace(tmp,ppath)
                    finally:
                        if os.path.exists(tmp): os.unlink(tmp)
                    fd=os.open(folder,os.O_DIRECTORY); os.fsync(fd); os.close(fd)
                if target!=current:
                    write(target); current=read()
                    if current!=target: raise RuntimeError('B7 não confirmou política; backup preservado; sem reenvio.')
                if mode=='policy_on':
                    ppath.unlink(); fd=os.open(folder,os.O_DIRECTORY); os.fsync(fd); os.close(fd)
                return current,'B7 confirmado (política RGB).'
            if policies: raise RuntimeError('RGB suspenso pela política; restaure antes de alterar.')
            if mode in ('auto_apply','auto_restore'):
                if mode=='auto_apply':
                    if apath.exists(): raise RuntimeError('Sessão automática pendente; recupere antes de continuar.')
                    target=combined(current,rgb)
                    # Preserve the manual backup independently. Do not change it.
                    if target==current: return current,'Perfil já aplicado; zero escritas.'
                    fd,tmp=tempfile.mkstemp(dir=folder)
                    try:
                        with os.fdopen(fd,'w') as f:
                            json.dump({'original':current.hex(),'target':target.hex()},f); f.flush(); os.fsync(f.fileno())
                        os.replace(tmp,apath)
                    finally:
                        if os.path.exists(tmp): os.unlink(tmp)
                    fd=os.open(folder,os.O_DIRECTORY); os.fsync(fd); os.close(fd)
                else:
                    if not apath.exists(): return current,'Nenhuma sessão automática pendente; zero escritas.'
                    data=json.loads(apath.read_text()); target=bytes.fromhex(data['original']); expected=bytes.fromhex(data['target'])
                    if len(target)!=6 or len(expected)!=6: raise RuntimeError('Backup automático inválido.')
                    if current==target: apath.unlink(); return current,'Estado anterior já presente.'
                    if current!=expected: raise RuntimeError('Estado divergente; restauração bloqueada.')
                write(target); after=read()
                if after!=target: raise RuntimeError('B7 não confirmou; backup preservado; sem reenvio.')
                if mode=='auto_restore': apath.unlink()
                return after,'B7 confirmado (automação).'
            if apath.exists(): raise RuntimeError('Sessão automática pendente; use Recuperar sessão automática.')

            if mode!='restore':
                target=combined(current,rgb) if mode=='combined' else target_for(current,mode,rgb)
                if current==target: return current,'Configuração já aplicada; zero escritas.'
                original=current
                if path.exists():
                    data=json.loads(path.read_text()); original=bytes.fromhex(data['original']); expected=bytes.fromhex(data['target'])
                    if len(original)!=6 or len(expected)!=6 or current not in (original,expected) and current.hex()!=data.get('previous'): raise RuntimeError('Backup divergente; nenhuma escrita.')
                fd,tmp=tempfile.mkstemp(dir=folder)
                try:
                    with os.fdopen(fd,'w') as f:
                        json.dump({'original':original.hex(),'target':target.hex(),'previous':current.hex()},f); f.flush(); os.fsync(f.fileno())
                    os.replace(tmp,path)
                finally:
                    if os.path.exists(tmp): os.unlink(tmp)
                fd=os.open(folder,os.O_DIRECTORY); os.fsync(fd); os.close(fd)
            else:
                if not path.exists(): raise RuntimeError('Nenhum backup para este controle.')
                data=json.loads(path.read_text()); target=bytes.fromhex(data['original']); expected=bytes.fromhex(data['target'])
                if len(target)!=6 or len(expected)!=6: raise RuntimeError('Backup inválido')
                if current==target: path.unlink(); return current,'Configuração original já presente; zero escritas.'
                if current!=expected and current.hex()!=data.get('previous'): raise RuntimeError('Estado divergente do backup; restauração automática bloqueada.')
            write(target); after=read(); print('B7 final:',after.hex(' '),flush=True)
            if after!=target: raise RuntimeError('B7 não confirmou alteração. Backup preservado; sem reenvio.')
            if mode=='restore': path.unlink()
            return after,'B7 confirmado. Confira visualmente os LEDs.'
