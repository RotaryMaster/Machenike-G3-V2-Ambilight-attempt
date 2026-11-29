#!/usr/bin/env bash
set -Eeuo pipefail
exec > >(tee >(wl-copy)) 2>&1
python3 -B -u - <<'PY'
import ast, pathlib, os, sys, json, time, tempfile, shutil, subprocess, signal, re, textwrap, hashlib
H=pathlib.Path.home(); BASE=H/'.local/share/machenike-control-v011b'; GUI=H/'.local/share/machenike-control-v012a32'; STATE=H/'.local/state/machenike-control'; FILE=BASE/'ambience.py'; Q=GUI/'qt_app.py'; LAUNCHER=H/'.local/bin/machenike-control-compact'; UNIT='machenike-control.service'; CACHE=STATE/'ambience-v1'
print('=== A08.6.6 - ENVIRONMENT CLASSIFIER V2 ===')
def run(*args): return subprocess.run(args,check=True)
def atomic(p,s):
    fd,t=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f: f.write(s); f.flush(); os.fsync(f.fileno())
        if p.exists(): shutil.copymode(p,t)
        os.replace(t,p)
    finally:
        if os.path.exists(t): os.unlink(t)
def replace(s,a,b):
    if s.count(a)!=1: raise RuntimeError('Ancora inesperada: '+a[:120])
    return s.replace(a,b,1)
old=FILE.read_text(); q=Q.read_text(); assert '_load_shared_game_module' in q and 'def library_profile_info' in q
assert 'VERSION=1' in old and 'def classify(' in old and 'def fetch_metadata(' in old
run('systemctl','--user','is-active','--quiet',UNIT)
sys.path.insert(0,str(BASE)); import games,monitor
if monitor.Detector(games.scan()).sample(): raise SystemExit('Feche os jogos antes de atualizar.')
if any(p.is_file() and 'backups' not in p.relative_to(STATE).parts for p in STATE.rglob('*.auto.json')): raise SystemExit('Sessao RGB pendente.')
print('[OK] Versao e estado inicial')
# Keep the existing classifier as the lexical scoring engine, enrich its rules.
addition=r'''
CLASSIFIER_REVISION=2
RULES.update({
    'mediterranean': ('Mediterrâneo e Antiguidade', ['278BBF','27C6C2','E5CE9C','F1E8D5'],
        ['ancient greece','ancient greek','greek world','greek islands','aegean sea','peloponnesian war','classical greece','grecia antiga','mundo grego','ilhas gregas','mar egeu','guerra do peloponeso'],
        ['greece','greek','mediterranean','aegean','athens','sparta','grecia','mediterraneo','atenas','esparta']),
    'racing': ('Automobilismo e circuitos', ['E43C31','EDEDED','557C9A','E7AA35'],
        ['racing simulation','racing simulator','sim racing','motor racing','motorsport','motor sport','race tracks','race track','racing circuits','racing circuit','racing cars','race cars','driving simulation','driving simulator','simulador de corrida','simulacao de corrida','automobilismo','circuitos de corrida'],
        ['racing','racetrack','racecar','motorsports','corrida','corridas','autodromo','autodromos']),
    'nordic': ('Fantasia nórdica e montanhas', ['9AB7C8','DCEEFF','416D48','84939C'],
        ['norse mythology','nordic mythology','norse world','nordic wilderness','nordic mountains','viking world','frozen mountains','snowy peaks','mitologia nordica','mundo nordico','montanhas nordicas'],
        ['nordic','norse','viking','vikings','nordico','nordica']),
    'enchanted': ('Floresta e fantasia', ['39D353','8FCB66','39BDA4','B9DE91'],
        ['enchanted forest','magical forest','fairy tale world','fairytale world','storybook world','storybook adventure','magical woodland','fantasy woodland','floresta encantada','floresta magica','mundo de conto de fadas'],
        ['fairy tale','fairytale','storybook','woodland','enchanted','conto de fadas','encantado','encantada']),
    'fantasy': ('Fantasia e exploração', ['527F46','849BA6','92754C','C5B18C'],
        ['fantasy world','epic fantasy','fantasy adventure','fantasy role playing','world of fantasy','magical world','fantasy realm','mundo de fantasia','fantasia epica','aventura de fantasia','mundo magico'],
        ['fantasy','dragons','dragon','magic','fantasia','dragoes','dragao','magia']),
    'ruins': ('Ruínas e exploração arqueológica', ['B79A65','827557','7C9463','C9B998'],
        ['ancient ruins','ancient temples','lost civilization','archaeological expedition','forgotten temples','ruinas antigas','templos antigos','civilizacao perdida','expedicao arqueologica'],
        ['archaeology','archaeological','ruins','temples','arqueologia','ruinas','templos'])
})
# Strong phrases and plural forms, shared with the original classes.
for k,extra in {
    'ice':['snowy wilderness','snow covered landscape','icy mountains','snow capped mountains','snow capped peaks','frozen landscapes','glaciers','geleiras','montanhas geladas'],
    'forest':['forests','jungles','woodlands','lush forest','florestas','selvas','bosques'],
    'military':['second world war','wwii','ww2','world war two'],
    'ocean':['underwater environments','underwater landscapes','oceans','coral reefs'],
    'medieval':['medieval fantasy','medieval setting']
}.items():
    RULES[k][2].extend(extra)
'''
s=replace(old,'def normalize(text):',addition+'\ndef normalize(text):')
s=replace(s,"def classify(short='',description='',name='',genres=''):","def _lexical_classify(short='',description='',name='',genres=''):")
# Add wrapper, preserve existing confidence threshold and add complementary contexts.
wrapper=r'''
def classify(short='',description='',name='',genres=''):
    r=_lexical_classify(short,description,name,genres)
    scores=r['scores']; ranked=sorted(scores,key=scores.get,reverse=True)
    # Racing is a specific store genre; unlike RPG it is useful evidence.
    if re.search(r'\b(racing|corrida|corridas)\b',normalize(genres)):
        scores['racing']=max(scores['racing'],9.0)
        if scores['racing']>=max(v for k,v in scores.items() if k!='racing'):
            r.update(environment='racing',label=RULES['racing'][0],colors=RULES['racing'][1][:],evidence=['gênero Steam: Racing']+ (r.get('evidence',[]) if r.get('environment')=='racing' else []),confidence='provável')
            return r
    ranked=sorted(scores,key=scores.get,reverse=True)
    top,second=ranked[:2]; a,b=scores[top],scores[second]
    if r.get('environment'):
        r['confidence']='alta' if a>=10 else 'provável'
        return r
    # Two substantial competing signals: retain both, never arbitrarily
    # label a weak match as an identified environment.
    if a>=7 and b>=7:
        first=RULES[top]; other=RULES[second]
        r.update(environment=top,secondary=second,label=first[0]+' / '+other[0],colors=list(dict.fromkeys([first[1][0],other[1][0],first[1][1],other[1][1]])),confidence='mista')
    return r

'''
s=replace(s,"def read_cache(aid,suffix='meta'):",wrapper+"def read_cache(aid,suffix='meta'):")
# Cache raw bounded text; version independent from classification revision.
s=replace(s,"return data if data.get('version')==VERSION else {}",'''if data.get('version')!=VERSION:
            return {}
        if suffix=='meta' and data.get('classifier_revision')!=CLASSIFIER_REVISION:
            raw=data.get('text')
            if isinstance(raw,dict):
                updated=classify(raw.get('short',''),raw.get('description',''),data.get('name',''),data.get('genres',''))
                for k in ('environment','secondary','label','colors','scores','evidence','confidence'):
                    data.pop(k,None)
                data.update(updated,classifier_revision=CLASSIFIER_REVISION)
            else:
                # Legacy cache: keep its result as offline fallback, but make
                # it eligible for a single fresh query to recover the synopsis.
                data['fetched_at']=0
        return data''')
s=replace(s,"        result.update({\n            'name':data.get('name',''),", """        if not result.get('environment') and previous.get('environment') in RULES and valid(previous.get('colors')):
            for key in ('environment','secondary','label','colors','evidence'):
                if key in previous: result[key]=previous[key]
            result['confidence']='provável'
            result['retained_previous']=True
        result.update({
            'name':data.get('name',''),""")
s=replace(s,"'source':'Steam Store'", "'source':'Steam Store',\n            'classifier_revision':CLASSIFIER_REVISION,\n            'text':{'short':short[:12000], 'description':(detailed+' '+about)[:48000]}")
s=replace(s,"return colors,'Ambiente: '+RULES[meta['environment']][0]", "return colors,('Ambiente: ' if meta.get('confidence') not in ('provável','mista') else 'Ambiente estimado: ')+meta.get('label',RULES[meta['environment']][0])")
# Use bounded stored text for both initial and offline reclassification.
s=replace(s,"            short,\n            detailed+' '+about,", "            short[:12000],\n            (detailed+' '+about)[:48000],")
compile(s,str(FILE),'exec')
ns={'__name__':'a0866_test'};exec(compile(s,str(FILE),'exec'),ns)
for text,genre,want in [
 ('Explore ancient Greece and the Greek islands.','Action','mediterranean'),
 ('Drive authentic cars on race tracks.','Racing Simulation','racing'),
 ('Complete challenges.','Racing Simulation','racing'),
 ('Explore a magical forest in a storybook world.','','enchanted'),
 ('An epic fantasy world full of dragons.','','fantasy'),
 ('Explore Siberia and ancient ruins.','','ice'),
 ('Explore ancient Egypt and deserts.','','desert'),
 ('Fight in World War II across war torn Europe.','','military'),
 ('Complete missions and earn rewards.','','None')]:
    result=ns['classify'](short=text,genres=genre); actual=result['environment']; assert actual==(None if want=='None' else want),(text,actual,want); print('[OK] Regra:',actual)
with tempfile.TemporaryDirectory() as t:
    ns['CACHE']=pathlib.Path(t)
    ns['write_cache']('42',{'fetched_at':time.time(),'environment':'ice','colors':['DCEEFF']})
    d=ns['read_cache']('42'); assert d['fetched_at']==0 and d['environment']=='ice'
    ns['write_cache']('43',{'fetched_at':time.time(),'text':{'short':'Explore ancient Greece','description':''},'genres':'Action'})
    d=ns['read_cache']('43'); assert d['environment']=='mediterranean' and d['fetched_at']>0
print('[OK] Cache legado e reclassificacao offline')
# No new installation; only the original module and a rollback snapshot.
(STATE/'backups').mkdir(parents=True,exist_ok=True); backup=pathlib.Path(tempfile.mkdtemp(prefix='A08.6.6-',dir=STATE/'backups')); shutil.copy2(FILE,backup/'ambience.py')
if CACHE.exists(): shutil.copytree(CACHE,backup/'ambience-cache')
print('Backup:',backup)
def pids():
    result=[]
    for p in pathlib.Path('/proc').iterdir():
        if not p.name.isdigit() or int(p.name)==os.getpid():continue
        try:
            if p.stat().st_uid!=os.getuid():continue
            a=(p/'cmdline').read_bytes().split(b'\0')
            if len(a)>1 and pathlib.Path(os.fsdecode(a[0])).name.startswith('python') and pathlib.Path(os.fsdecode(a[1])).resolve()==Q.resolve():result.append(int(p.name))
        except (OSError,ValueError):pass
    return result
def close():
    for pid in pids():
        try: os.kill(pid,signal.SIGTERM)
        except ProcessLookupError: pass
    for _ in range(80):
        if not pids(): return
        time.sleep(.1)
    raise RuntimeError('GUI nao encerrou')
def launch():
    with (backup/'gui.log').open('ab') as log: subprocess.Popen([str(LAUNCHER)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    time.sleep(5)
    if not pids(): raise RuntimeError('GUI nao iniciou: '+(backup/'gui.log').read_text()[-2000:])
changed=False
try:
    close();run('systemctl','--user','stop',UNIT)
    if FILE.read_text()!=old:raise RuntimeError('Codigo alterado durante preparacao')
    atomic(FILE,s);changed=True
    run(sys.executable,'-B',str(BASE/'games.py'))
    run(sys.executable,'-B',str(BASE/'monitor.py'))
    run('systemctl','--user','start',UNIT);time.sleep(3);run('systemctl','--user','is-active','--quiet',UNIT)
    launch();atomic(STATE/'rollback-a08.6.6',str(backup)+'\n')
except BaseException:
    close();run('systemctl','--user','stop',UNIT)
    if changed: shutil.copy2(backup/'ambience.py',FILE)
    run('systemctl','--user','start',UNIT);launch();print('[OK] Rollback');raise
print('[OK] A08.6.6 instalada; backend e GUI ativos')
# One-shot refresh, after installation. Failure does not roll back working code.
refresh=r'''
import sys,time
sys.path.insert(0,sys.argv[1]);import ambience,games,monitor
catalog=games.scan(); total=0
for g in catalog:
    aid=str(g['id']); m=ambience.read_cache(aid); now=time.time()
    if m.get('fetched_at',0)<now-90*86400 and m.get('retry_after',0)<=now and total<12:
        if monitor.Detector(catalog).sample(): print('Jogo ativo: interrompendo consultas');break
        try:
            total+=1; ambience.fetch_metadata(aid)
        except Exception as e: print('Lote interrompido:',type(e).__name__);break
        time.sleep(0.8)
print('\n=== RESULTADOS REAIS ===')
for g in catalog:
    m=ambience.read_cache(g['id']);print(g['name'],'|',m.get('label') or 'Indeterminado','|',m.get('confidence','-'),'|',m.get('error','-'),'|',m.get('evidence',[]))
print('Consultas efetuadas:',total)
'''
print('\n=== ATUALIZACAO PONTUAL STEAM ===')
try: run(sys.executable,'-B','-u','-c',refresh,str(BASE))
except Exception as e: print('Atualizacao online incompleta:',e)
print('=== CONCLUIDO ===');print('Backup:',backup);print('Perfis personalizados alterados: NAO');print('Novos servicos/timers/dependencias: 0');print('Reabra a secao Biblioteca ou clique Atualizar biblioteca para refletir o cache.')
PY
