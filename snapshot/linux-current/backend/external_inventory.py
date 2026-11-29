import pathlib, os, sqlite3, json, re, unicodedata
H=pathlib.Path.home()
def norm(s):
    return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',str(s)).casefold().replace('™','').replace('®','')))
def compact(s):
    return ''.join(c for c in norm(s) if c.isalnum())
def setup_name(s):
    s=re.sub(r'-[0-9a-f]{10}$','',s,flags=re.I)
    return bool(re.search(r'(?i)(setup|installer|uninstall|unins[0-9]*)(?:[ _-][a-z]{2})?$',s))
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
        matches=sorted({str(g['id']) for g in steam if compact(g['name'])==compact(name) and compact(name)})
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
                if provider=='winezgui' and p.suffix.casefold() not in ('.sh','.desktop'):continue
                if provider=='winezgui' and setup_name(p.stem):continue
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
                    name=m.group(1).strip() if m else p.stem
                    if setup_name(name):continue
                    key=str(p.parent.resolve())+':'+compact(name)
                    add(provider,key,name,p,'aplicativo ou jogo; revisar')
            if count>=500:break
    return out,issues
def main():
    import games
    rows,issues=inventory(steam=games.scan())
    print('=== A08.7.5 - INVENTARIO EXTERNO FILTRADO ===')
    for r in rows:
        print(r['provider'], '|',r['name'],'|',r['kind'])
        print('  Origem:',r['origin'])
        print('  AppID verificado:',r['steam_appid'] or '-')
        print('  Nomes coincidentes (nao comprovados):',', '.join(r['name_matches']) or '-')
    for e in issues:print('AVISO:',e)
    print('Total de candidatos:',len(rows))
    print('Associacoes ou perfis alterados: NAO')
if __name__=='__main__':main()
