
"""Lightweight semantic game ambience. Network only on explicit request."""

import re
import json
import time
import html
import pathlib
import os
import tempfile
import unicodedata
import urllib.request
import urllib.error
import urllib.parse
import colorsys

from html.parser import HTMLParser

VERSION=1
CACHE=(
    pathlib.Path.home()
    /'.local/state/machenike-control/ambience-v1'
)

# Cada categoria contem:
# nome, paleta, expressoes fortes, expressoes auxiliares.

RULES={
    'ice':(
        'Neve e gelo',
        ['DCEEFF','A5C7DF','658DAA','FFFFFF'],
        [
            'snow covered mountains','snowy mountains',
            'frozen wilderness','frozen wasteland',
            'frozen tundra','arctic wilderness',
            'siberia','antarctica','arctic',
            'montanhas nevadas','montanhas cobertas de neve',
            'sibéria','antártida','ártico',
            'deserto gelado','tundra congelada'
        ],
        [
            'snow','glacier','tundra','blizzard',
            'neve','geleira','nevasca','frio extremo'
        ]
    ),
    'desert':(
        'Deserto e areia',
        ['DCA34B','EBCB8B','C47732','E8B923'],
        [
            'ancient egypt','sahara desert',
            'vast desert','desert landscape',
            'sand dunes','arabian desert',
            'egito antigo','deserto do saara',
            'dunas de areia','paisagem desértica'
        ],
        [
            'desert','egypt','oasis','dunes',
            'deserto','egito','oásis','dunas'
        ]
    ),
    'forest':(
        'Floresta e selva',
        ['39964B','86B94B','225C37','B3C76B'],
        [
            'tropical rainforest','dense jungle',
            'lush forests','enchanted forest',
            'amazon rainforest','forest wilderness',
            'floresta tropical','selva densa',
            'floresta encantada','floresta amazônica'
        ],
        [
            'forest','jungle','rainforest','woodland',
            'floresta','selva','bosque','vegetação'
        ]
    ),
    'ocean':(
        'Oceano e profundezas',
        ['008BCC','00BFCF','1265B0','18C9A3'],
        [
            'underwater world','ocean depths',
            'underwater adventure','alien ocean',
            'deep sea','underwater survival',
            'mundo subaquático','fundo do mar',
            'profundezas do oceano','oceano alienígena'
        ],
        [
            'underwater','ocean','seabed','coral reef',
            'subaquático','oceano','recife de coral'
        ]
    ),
    'cyberpunk':(
        'Cyberpunk e neon',
        ['00E5FF','E000A8','783CFF','FCEE0A'],
        [
            'night city','cyberpunk',
            'neon lit streets','futuristic metropolis',
            'neon drenched city','dystopian metropolis',
            'cidade futurista','metrópole futurista',
            'cidade iluminada por neon'
        ],
        [
            'megacorporation','neon','cybernetic',
            'megacorporação','cibernético','metrópole'
        ]
    ),
    'space':(
        'Espaço e cosmos',
        ['654DFF','2366CE','94A7FF','D5E5FF'],
        [
            'outer space','deep space','space exploration',
            'across the galaxy','interstellar travel',
            'distant planets','space station',
            'espaço sideral','exploração espacial',
            'viagem interestelar','estação espacial'
        ],
        [
            'galaxy','interstellar','spaceship','starship',
            'galáxia','interestelar','nave espacial'
        ]
    ),
    'volcanic':(
        'Vulcões e inferno',
        ['FF4818','FF8822','C62613','FFBB44'],
        [
            'volcanic landscape','volcanic wasteland',
            'depths of hell','fiery underworld',
            'rivers of lava','hellish landscape',
            'paisagem vulcânica','profundezas do inferno',
            'rios de lava','mundo infernal'
        ],
        [
            'volcano','volcanic','magma','lava',
            'vulcão','vulcânico','magma'
        ]
    ),
    'wasteland':(
        'Pós-apocalíptico',
        ['9C884C','756D55','B89263','65735D'],
        [
            'post apocalyptic world','nuclear wasteland',
            'post apocalyptic wasteland','ruined civilization',
            'ravaged world','world after the apocalypse',
            'mundo pós apocalíptico','deserto nuclear',
            'civilização destruída','mundo devastado'
        ],
        [
            'wasteland','post apocalyptic','nuclear fallout',
            'pós apocalíptico','desolação','ruínas urbanas'
        ]
    ),
    'medieval':(
        'Fantasia e mundo medieval',
        ['527F46','849BA6','92754C','C5B18C'],
        [
            'medieval kingdom','medieval world',
            'fantasy kingdom','medieval europe',
            'dark fantasy world','ancient kingdom',
            'reino medieval','mundo medieval',
            'europa medieval','reino de fantasia'
        ],
        [
            'medieval','kingdom','castles',
            'reino','castelos'
        ]
    ),
    'horror':(
        'Terror e atmosfera sombria',
        ['723B80','712B38','374961','A05347'],
        [
            'haunted mansion','haunted house',
            'abandoned asylum','dark corridors',
            'gothic horror','supernatural horror',
            'mansão assombrada','casa assombrada',
            'hospital abandonado','corredores sombrios'
        ],
        [
            'haunted','nightmare','horror',
            'assombrado','pesadelo','terror'
        ]
    ),
    'military':(
        'Guerra e ambiente militar',
        ['788749','A49762','526348','85939B'],
        [
            'world war ii','world war 2','battlefield of',
            'military conflict','war torn europe',
            'segunda guerra mundial',
            'campo de batalha','europa devastada pela guerra'
        ],
        [
            'battlefield','military','warzone',
            'militar','trincheiras','trench warfare'
        ]
    ),
    'urban':(
        'Ambiente urbano',
        ['65849C','CBA56A','53647C','B77553'],
        [
            'open world city','urban landscape',
            'city streets','modern metropolis',
            'ruas da cidade','paisagem urbana',
            'metrópole moderna'
        ],
        [
            'urban','metropolis','downtown',
            'urbano','metrópole','centro da cidade'
        ]
    )
}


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

def normalize(text):
    text=unicodedata.normalize('NFKD',str(text).casefold())
    text=''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[a-z0-9]+',text))

class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.skip=0

    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):
            self.skip+=1
        self.parts.append(' ')

    def handle_endtag(self,tag):
        if tag in ('script','style'):
            self.skip=max(0,self.skip-1)
        self.parts.append(' ')

    def handle_data(self,data):
        if not self.skip:
            self.parts.append(data)

def plain(text):
    parser=PlainText()
    parser.feed(str(text or '')[:200000])
    return html.unescape(' '.join(parser.parts))

def _lexical_classify(short='',description='',name='',genres=''):
    fields={
        'short':normalize(short),
        'description':normalize(description),
        'name':normalize(name),
        'genres':normalize(genres)
    }

    scores={}
    evidence={}

    for key,(label,palette,strong,weak) in RULES.items():
        hits={}
        for terms,weight in ((strong,10),(weak,3)):
            for raw in terms:
                term=normalize(raw)
                pattern=r'\b'+re.escape(term)+r'\b'
                best=0

                for field,text in fields.items():
                    for match in re.finditer(pattern,text):
                        before=text[max(0,match.start()-35):match.start()]
                        after=text[match.end():match.end()+35]

                        # Nao confundir efeitos e equipamentos
                        # com a ambientacao do mundo.
                        if re.search(
                            r'\b(weapon|spell|sword|arma|magia|espada)\s*$',
                            before
                        ):
                            continue

                        if re.match(
                            r'^\s+(weapon|spell|sword|gun|arma|magia|espada)\b',
                            after
                        ):
                            continue

                        factor={
                            'short':1.35,
                            'description':1.0,
                            'name':0.7,
                            'genres':0.35
                        }[field]

                        best=max(best,weight*factor)

                if best:
                    hits[term]=max(hits.get(term,0),best)

        # Expressao longa absorve termos menores repetidos.
        filtered={
            term:value for term,value in hits.items()
            if not any(
                other!=term
                and (' '+term+' ') in (' '+other+' ')
                and hits[other]>=value
                for other in hits
            )
        }

        scores[key]=round(sum(filtered.values()),2)
        evidence[key]=sorted(filtered)

    ranked=sorted(scores,key=scores.get,reverse=True)

    winner=ranked[0]
    first=scores[winner]
    second=scores[ranked[1]]

    # Uma palavra auxiliar isolada nao basta.
    # Empates e ambientes muito proximos sao incertos.
    if first<7 or (second and first<second*1.18):
        return {
            'environment':None,
            'colors':[],
            'scores':scores,
            'evidence':evidence.get(winner,[])
        }

    return {
        'environment':winner,
        'label':RULES[winner][0],
        'colors':RULES[winner][1][:],
        'scores':scores,
        'evidence':evidence[winner]
    }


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

def read_cache(aid,suffix='meta'):
    if not str(aid).isdigit():
        return {}
    try:
        p=CACHE/(str(aid)+'-'+suffix+'.json')
        if p.stat().st_size>262144:
            return {}
        data=json.loads(p.read_text())
        if not isinstance(data,dict):
            return {}
        if data.get('version')!=VERSION:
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
        return data
    except (OSError,ValueError,TypeError):
        return {}

def write_cache(aid,data,suffix='meta'):
    if not str(aid).isdigit():
        return
    CACHE.mkdir(parents=True,exist_ok=True,mode=0o700)

    data=dict(data,version=VERSION)
    fd,tmp=tempfile.mkstemp(dir=CACHE)

    try:
        with os.fdopen(fd,'w') as f:
            json.dump(data,f,ensure_ascii=False)
        os.replace(
            tmp,CACHE/(str(aid)+'-'+suffix+'.json')
        )
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def fetch_metadata(aid):
    aid=str(aid)
    if not aid.isdigit():
        return {}

    previous=read_cache(aid)
    now=time.time()

    # Cache valido por 90 dias.
    if previous.get('fetched_at',0)>now-90*86400:
        return previous

    # Falhas comuns nao causam repeticoes constantes.
    if previous.get('retry_after',0)>now:
        return previous

    url=(
        'https://store.steampowered.com/api/appdetails?'
        +urllib.parse.urlencode({
            'appids':aid,
            'l':'english'
        })
    )

    try:
        req=urllib.request.Request(url,headers={
            'User-Agent':'Machenike-Control/1.0',
            'Accept':'application/json'
        })

        with urllib.request.urlopen(req,timeout=5) as response:
            raw=response.read(2*1024*1024+1)

        if len(raw)>2*1024*1024:
            raise ValueError('Resposta excessiva')

        entry=json.loads(raw)[aid]

        if not entry.get('success'):
            raise ValueError('Jogo indisponivel na loja')

        data=entry['data']

        if str(data.get('steam_appid'))!=aid:
            raise ValueError('AppID divergente')

        short=plain(data.get('short_description'))
        detailed=plain(data.get('detailed_description'))
        about=plain(data.get('about_the_game'))

        genres=' '.join(
            str(x.get('description',''))
            for x in data.get('genres',[])
            if isinstance(x,dict)
        )

        categories=' '.join(
            str(x.get('description',''))
            for x in data.get('categories',[])
            if isinstance(x,dict)
        )

        result=classify(
            short[:12000],
            (detailed+' '+about)[:48000],
            data.get('name',''),
            genres
        )

        if not result.get('environment') and previous.get('environment') in RULES and valid(previous.get('colors')):
            for key in ('environment','secondary','label','colors','evidence'):
                if key in previous: result[key]=previous[key]
            result['confidence']='provável'
            result['retained_previous']=True
        result.update({
            'name':data.get('name',''),
            'genres':genres,
            'categories':categories,
            'fetched_at':now,
            'source':'Steam Store',
            'classifier_revision':CLASSIFIER_REVISION,
            'text':{'short':short[:12000], 'description':(detailed+' '+about)[:48000]}
        })

        # Armazena classificacao, nao a pagina completa.
        write_cache(aid,result)
        return result

    except Exception as exc:
        previous['retry_after']=now+3600
        previous['error']=type(exc).__name__

        try:
            write_cache(aid,previous)
        except OSError:
            pass

        # Interrompe o lote em caso de limitacao da loja.
        if isinstance(exc,urllib.error.HTTPError) and exc.code==429:
            raise

        return previous

def rank_environment_pixels(pixels):
    bins={}

    for r,g,b in pixels:
        h,s,v=colorsys.rgb_to_hsv(
            r/255,g/255,b/255
        )

        # Preto puro nao representa iluminacao utilizavel.
        if v<0.14:
            continue

        if s<0.18:
            key=('neutral',min(3,int(v*4)))
        else:
            key=('color',int(h*12)%12)

        a=bins.setdefault(key,[0,0,0,0])

        # Area ocupada domina a pontuacao.
        a[0]+=1
        a[1]+=r
        a[2]+=g
        a[3]+=b

    result=[]

    for a in sorted(
        bins.values(),
        key=lambda x:x[0],
        reverse=True
    )[:4]:
        result.append(
            ''.join(f'{round(x/a[0]):02X}' for x in a[1:])
        )

    return result

def cover_pixels(cover):
    if not cover:
        return []

    try:
        import gi
        gi.require_version('GdkPixbuf','2.0')
        from gi.repository import GdkPixbuf

        p=GdkPixbuf.Pixbuf.new_from_file_at_scale(
            str(cover),48,48,True
        )

        data=p.get_pixels()
        stride=p.get_rowstride()
        n=p.get_n_channels()

        return rank_environment_pixels(
            tuple(data[i:i+3])
            for y in range(p.get_height())
            for x in range(p.get_width())
            for i in [y*stride+x*n]
            if n!=4 or data[i+3]>=128
        )

    except Exception:
        return []

def valid(colors):
    return [
        c.upper() for c in colors
        if isinstance(c,str)
        and re.fullmatch(r'[0-9A-Fa-f]{6}',c)
    ] if isinstance(colors,(tuple,list)) else []

def palette(game,themes,cover_loader=None):
    aid=str(game.get('id',''))
    name=game.get('name','')
    meta=read_cache(aid)
    colors=valid(meta.get('colors',[]))

    # Metadados ambientais confiaveis superam a capa.
    if colors and meta.get('environment') in RULES:
        return colors,('Ambiente: ' if meta.get('confidence') not in ('provável','mista') else 'Ambiente estimado: ')+meta.get('label',RULES[meta['environment']][0])

    # Temas existentes permanecem como fallback.
    key=' '.join(
        name.replace('™','').replace('®','')
        .replace('’',"'").casefold().split()
    )

    if key in themes:
        colors=valid(themes[key])
        if colors:
            return colors,'Temática local'

    # Nome do jogo sozinho: somente sinais fortes.
    guessed=classify(name=name)
    colors=valid(guessed.get('colors',[]))

    if colors:
        return colors,'Ambiente estimado: '+guessed['label']

    cover=game.get('cover')
    if cover:
        try:
            cover=pathlib.Path(cover)
            st=cover.stat()
            stamp=[str(cover),st.st_mtime_ns,st.st_size]

            cached=read_cache(aid,'cover')

            if cached.get('stamp')==stamp:
                return valid(cached.get('colors',[])),'Capa local'

            loader=cover_loader or cover_pixels
            colors=valid(loader(cover))

            if colors:
                try:
                    write_cache(aid,{
                        'stamp':stamp,
                        'colors':colors
                    },'cover')
                except OSError:
                    pass

                return colors,'Capa local'

        except OSError:
            pass

    return ['00BFEF'],'Padrão'
