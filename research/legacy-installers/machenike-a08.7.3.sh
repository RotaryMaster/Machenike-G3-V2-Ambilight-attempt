#!/usr/bin/env bash
set -Eeuo pipefail
if command -v wl-copy >/dev/null; then exec > >(tee >(wl-copy)) 2>&1; fi
python3 -B -u - <<'PY'
import os,sys,pathlib,subprocess,tempfile,shutil,time,ast
H=pathlib.Path.home(); B=H/'.local/share/machenike-control-v011b'; S=H/'.local/state/machenike-control'; M=B/'monitor.py'; E=B/'external_identity.py'; CLI=H/'.local/bin/machenike-game-link'; U='machenike-control.service'
print('=== A08.7.3 - ASSOCIACOES EXTERNAS SEGURAS ===')
def run(*a): return subprocess.run(a,check=True)
def atomic(p,s,mode=0o600):
    p.parent.mkdir(parents=True,exist_ok=True); fd,t=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f: f.write(s); f.flush(); os.fsync(f.fileno())
        os.chmod(t,mode); os.replace(t,p)
    finally:
        if os.path.exists(t): os.unlink(t)
old=M.read_text(); assert not E.exists() and not CLI.exists(), 'Integracao ja existe'
assert 'def reflow_library' in (H/'.local/share/machenike-control-v012a32/qt_app.py').read_text()
assert 'def automatic_profile' in (B/'games.py').read_text()
sys.path.insert(0,str(B)); import games,monitor
run('systemctl','--user','is-active','--quiet',U)
assert not monitor.Detector(games.scan()).sample(), 'Feche os jogos'
assert not list(S.glob('*.auto.json')), 'Restauracao RGB pendente'
module=r'''import os, pathlib, json, tempfile
DB=pathlib.Path.home()/'.local/state/machenike-control/external-links-v1.json'
def read():
    try:
        if DB.stat().st_size>131072:return []
        rows=json.loads(DB.read_text())
        if not isinstance(rows,list):return []
        return [r for r in rows[:256] if isinstance(r,dict) and isinstance(r.get('appid'),str) and r['appid'].isdigit() and isinstance(r.get('exe'),str) and isinstance(r.get('prefix'),str)]
    except (OSError,ValueError,TypeError):return []
def match(proc,raw,links):
    if not links:return None
    env=dict(x.split(b'=',1) for x in raw.split(b'\0') if b'=' in x)
    try:
        actual=os.path.realpath(os.readlink(proc/'exe'))
        prefix=os.fsdecode(env.get(b'WINEPREFIX',b''))
        if prefix:prefix=os.path.realpath(prefix)
        matches=set()
        for r in links:
            if not r['prefix']:
                if actual==r['exe']:matches.add(r['appid'])
                continue
            if prefix!=r['prefix']:continue
            # Wine executable must appear as an exact absolute argv token.
            # Do not accept arbitrary launcher arguments or basename matches.
            if not pathlib.Path(actual).name.startswith(('wine','wine64')):continue
            argv=(proc/'cmdline').read_bytes().split(b'\0')
            if argv and os.path.isabs(os.fsdecode(argv[0])) and os.path.realpath(os.fsdecode(argv[0]))==r['exe']:matches.add(r['appid'])
        return next(iter(matches)) if len(matches)==1 else None
    except (OSError,ValueError):return None

def cli():
    import argparse, games, fcntl
    p=argparse.ArgumentParser(description='Associar executavel externo a AppID Steam instalado')
    sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('list'); sub.add_parser('steam')
    a=sub.add_parser('add'); a.add_argument('appid'); a.add_argument('exe'); a.add_argument('--prefix',default='')
    a=sub.add_parser('remove'); a.add_argument('appid')
    args=p.parse_args(); catalog={str(g['id']):g['name'] for g in games.scan()}
    if args.cmd=='steam':
        for k,v in catalog.items():print(k,v)
        return
    if args.cmd=='list':
        for r in read():print(r['appid'],catalog.get(r['appid'],'Nao instalado'),r['exe'],r['prefix'])
        return
    DB.parent.mkdir(parents=True,exist_ok=True)
    with open(DB.with_suffix('.lock'),'a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX); rows=read()
        if args.cmd=='add':
            if args.appid not in catalog:p.error('AppID nao consta na biblioteca instalada')
            exe=pathlib.Path(args.exe).expanduser().resolve(strict=True)
            if not exe.is_file():p.error('Executavel invalido')
            prefix=str(pathlib.Path(args.prefix).expanduser().resolve(strict=True)) if args.prefix else ''
            if prefix and not pathlib.Path(prefix).is_dir():p.error('Prefixo invalido')
            if exe.suffix.casefold()=='.exe' and not prefix:p.error('Informe --prefix para Wine')
            if not prefix and (not os.access(exe,os.X_OK) or exe.name in ('wine','wine64','bash','python','python3','sh','steam','wineserver')):p.error('Use executavel real do jogo, nao launcher')
            row=dict(appid=args.appid,exe=str(exe),prefix=prefix)
            if any(r['exe']==row['exe'] and r['prefix']==prefix and r['appid']!=args.appid for r in rows):p.error('Associacao conflitante')
            if row not in rows:rows.append(row)
            if len(rows)>256:p.error('Limite de associacoes')
        else:rows=[r for r in rows if r['appid']!=args.appid]
        fd,t=tempfile.mkstemp(dir=DB.parent)
        try:
            with os.fdopen(fd,'w') as f:json.dump(rows,f,indent=2);f.flush();os.fsync(f.fileno())
            os.replace(t,DB)
        finally:
            if os.path.exists(t):os.unlink(t)
    print('Associacoes salvas. Detector atualiza no ciclo existente de ate 60 segundos.')
if __name__=='__main__':cli()
'''
def patch(s,a,b):
    assert s.count(a)==1, 'Ancora inesperada: '+a
    return s.replace(a,b,1)
new=patch(old,'import os, pathlib, time','import os, pathlib, time\nimport external_identity')
new=patch(new,'self.round = 0','self.round = 0\n        self.external_links = [r for r in external_identity.read() if r[\'appid\'] in self.installed]')
new=patch(new,'aid=next(iter(ids)) if len(ids)==1 else None','aid=next(iter(ids)) if len(ids)==1 else None\n                    if not ids and self.external_links:\n                        aid=external_identity.match(p,raw,self.external_links)')
compile(new,str(M),'exec');compile(module,str(E),'exec')
# Test actual detector candidate with synthetic /proc and empty configuration.
import types
x=types.ModuleType('external_identity');exec(module,x.__dict__);sys.modules['external_identity']=x
n=types.ModuleType('candidate');exec(new,n.__dict__);x.read=lambda:[];n.selftest()
with tempfile.TemporaryDirectory() as t:
    root=pathlib.Path(t); p=root/'123';p.mkdir(); exe=root/'game';exe.touch(); (p/'exe').symlink_to(exe); (p/'stat').write_text('123 (game) S '+' '.join(['0']*18+['1'])); (p/'environ').write_bytes(b''); x.read=lambda:[dict(appid='42',exe=str(exe),prefix='')];d=n.Detector([{'id':'42','name':'Game'}],root);assert d.sample()=={'42':('Game',1)}; (p/'environ').write_bytes(b'SteamAppId=99\0');d.cache.clear();assert d.sample()=={}; (p/'environ').write_bytes(b'SteamAppId=42\0SteamGameId=99\0');d.cache.clear();assert d.sample()=={}
print('[OK] Steam original, associacao nativa e prioridade Steam testadas')
backup=pathlib.Path(tempfile.mkdtemp(prefix='A08.7.3-',dir=S/'backups'));shutil.copy2(M,backup/'monitor.py');mode=M.stat().st_mode & 0o777
launcher='#!/usr/bin/env bash\nexec /usr/bin/python3 -B "$HOME/.local/share/machenike-control-v011b/external_identity.py" "$@"\n'
# GUI imports monitor at startup; keep it running, since no GUI source changes.
changed=False
try:
    run('systemctl','--user','stop',U);assert M.read_text()==old;changed=True
    atomic(E,module);atomic(M,new,mode);atomic(CLI,launcher,0o700)
    run('systemctl','--user','start',U);time.sleep(3);run('systemctl','--user','is-active','--quiet',U)
except BaseException:
    run('systemctl','--user','stop',U)
    if changed:shutil.copy2(backup/'monitor.py',M);E.unlink(missing_ok=True);CLI.unlink(missing_ok=True)
    run('systemctl','--user','start',U);print('[OK] Rollback');raise
print('Backup:',backup);print('=== A08.7.3 INSTALADA ===');print('Nenhuma associacao criada automaticamente. Nenhum perfil alterado.');print('Novos servicos/timers: 0');run(str(CLI),'steam')
PY
