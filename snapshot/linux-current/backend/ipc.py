import os,socket,json,pathlib
SOCK=pathlib.Path(os.environ.get('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}'))/'machenike-control-v011b.sock'
def request(mode,**kwargs):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(40); s.connect(str(SOCK)); s.sendall(json.dumps(dict(mode=mode,**kwargs)).encode()+b'\n'); r=json.loads(s.makefile('rb').readline(65537))
    if not r['ok']: raise RuntimeError(r['detail'])
    return r
def transact(mode,values):
    r=request(mode,values={k:v.hex() if isinstance(v,bytes) else v for k,v in values.items()}); return bytes.fromhex(r['value']) if r['value'] else None,r['detail']
