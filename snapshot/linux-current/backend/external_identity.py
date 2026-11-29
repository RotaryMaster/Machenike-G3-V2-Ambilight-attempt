import os, pathlib, json, tempfile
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
