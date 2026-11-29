#!/usr/bin/env bash
set -Eeuo pipefail
if command -v wl-copy >/dev/null; then exec > >(tee >(wl-copy)) 2>&1; fi
python3 -B -u - <<'PY'
import pathlib, tempfile, os, subprocess, shutil
H=pathlib.Path.home(); B=H/'.local/share/machenike-control-v011b'; S=H/'.local/state/machenike-control'; P=B/'external_inventory.py'; L=H/'.local/bin/machenike-game-discover'
assert (B/'external_identity.py').is_file(), 'A08.7.3 ausente'
assert not P.exists() and not L.exists(), 'Inventario ja instalado'
source=r'''import pathlib, os, sqlite3, json, re, unicodedata
H=pathlib.Path.home()
def norm(s):
    return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',str(s)).casefold().replace('™','').replace('®','')))
def rows_from_db(p):
    with sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True) as c:
        c.row_factory=sqlite3.Row
        columns={r[1] for r in c.execute('pragma table_info(games)')}
        if 'name' not in columns:return []
        fields=[x for x in ('id','name','slug','runner','directory','installed','steamid') if x in columns]
        return [dict(r) for r in c.execute('select '+','.join(fields)+' from games limit 2000')]
def inventory(home=H,steam=()):
    out=[]; issues=[]; seen=set()
    def add(provider,key,name,origin,kind='candidato',appid=None):
        identity=(provider,str(key))
        if identity in seen:return
        seen.add(identity)
        matches=[str(g['id']) for g in steam if norm(g['name'])==norm(name)]
        verified=str(appid) if appid and any(str(g['id'])==str(appid) for g in steam) else None
        out.append(dict(provider=provider,key=str(key),name=str(name),origin=str(origin),kind=kind,steam_appid=verified,name_matches=matches))
    for root in (home/'.local/share/lutris',home/'.var/app/net.lutris.Lutris/data/lutris'):
        p=root/'pga.db'
        if not p.is_file():continue
        try:
            for r in rows_from_db(p):
                if 'installed' in r and not r['installed']:continue
                runner=str(r.get('runner','')).casefold(); aid=r.get('steamid') if runner=='steam' else None
                add('lutris',str(p)+':'+str(r.get('id',r['name'])),r['name'],p,'jogo cadastrado',aid)
        except (OSError,sqlite3.Error) as e:issues.append(str(p)+': '+str(e))
    # Bottles and WineZGUI configuration may describe ordinary applications.
    # No execution, sourcing, shell expansion or automatic game promotion.
    roots=[('bottles',home/'.local/share/bottles/bottles'),('bottles',home/'.var/app/com.usebottles.bottles/data/bottles/bottles'),('winezgui',home/'.config/winezgui'),('winezgui',home/'.local/share/winezgui'),('winezgui',home/'.var/app/io.github.fastrizwaan.WineZGUI/data/winezgui'),('winezgui',home/'.var/app/io.github.fastrizwaan.WineZGUI/config/winezgui')]
    for provider,root in roots:
        if not root.is_dir():continue
        count=0
        for current,dirs,files in os.walk(root,followlinks=False):
            rel=pathlib.Path(current).relative_to(root)
            dirs[:]=[d for d in dirs if d.casefold() not in ('drive_c','dosdevices','cache','runners','dxvk','vkd3d','windows') and len(rel.parts)<4]
            for f in files:
                p=pathlib.Path(current)/f
                if p.is_symlink() or p.suffix.casefold() not in ('.sh','.desktop','.yml','.yaml','.json','.wzg'):continue
                if provider=='bottles' and f.casefold() not in ('bottle.yml','bottle.yaml','programs.yml','programs.json'):continue
                if count>=500:break
                count+=1
                try:
                    if p.stat().st_size>262144:continue
                    text=p.read_text(errors='replace')
                except OSError:continue
                if provider=='bottles':
                    # Report only explicit configuration, not inferred executable identity.
                    if not re.search(r'(?mi)^\s*(External_Programs|Programs|Installed_Programs)\s*:',text):continue
                    add(provider,str(p),p.parent.name,p,'configuracao de aplicativos; revisar')
                else:
                    if not re.search(r'(?i)\.exe\b',text):continue
                    m=re.search(r'(?m)^Name=([^\n]+)',text)
                    add(provider,str(p),m.group(1).strip() if m else p.stem,p,'aplicativo ou jogo; revisar')
            if count>=500:break
    return out,issues
def main():
    import games
    rows,issues=inventory(steam=games.scan())
    print('=== A08.7.4 - INVENTARIO EXTERNO LOCAL ===')
    for r in rows:
        print(r['provider'], '|',r['name'],'|',r['kind'])
        print('  Origem:',r['origin'])
        print('  AppID verificado:',r['steam_appid'] or '-')
        print('  Nomes coincidentes (nao comprovados):',', '.join(r['name_matches']) or '-')
    for e in issues:print('AVISO:',e)
    print('Total de candidatos:',len(rows))
    print('Associacoes ou perfis alterados: NAO')
if __name__=='__main__':main()
'''
compile(source,str(P),'exec'); ns={'__name__':'test'};exec(source,ns)
import sqlite3
with tempfile.TemporaryDirectory() as t:
    h=pathlib.Path(t); p=h/'.local/share/lutris/pga.db';p.parent.mkdir(parents=True)
    with sqlite3.connect(p) as c:
        c.execute('create table games(id integer,name text,runner text,installed integer,steamid text)');c.executemany('insert into games values(?,?,?,?,?)',[(1,'Game','steam',1,'42'),(2,'Game','wine',1,None),(3,'Hidden','wine',0,None)])
    w=h/'.config/winezgui';w.mkdir(parents=True);(w/'Editor.sh').write_text('wine editor.exe');(w/'Other.sh').write_text('echo hello')
    r,e=ns['inventory'](h,[dict(id='42',name='Game')]);assert not e and len(r)==3 and r[0]['steam_appid']=='42' and r[1]['steam_appid'] is None and r[2]['kind'].startswith('aplicativo')
print('[OK] Inventario sintetico, identidade Steam e candidatos nao promovidos')
launcher='#!/usr/bin/env bash\nexec /usr/bin/python3 -B "$HOME/.local/share/machenike-control-v011b/external_inventory.py" "$@"\n'
def put(p,text,mode):
    p.parent.mkdir(parents=True,exist_ok=True);fd,tmp=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:f.write(text)
        os.chmod(tmp,mode);os.link(tmp,p)
    finally:os.unlink(tmp)
created=[]
try:
    put(P,source,0o600);created.append(P);put(L,launcher,0o700);created.append(L)
    subprocess.run([str(L)],check=True)
except BaseException:
    for p in reversed(created):p.unlink(missing_ok=True)
    raise
print('[OK] Inventario instalado; GUI e backend nao reiniciados')
print('Rollback: remover somente',P,'e',L)
PY
