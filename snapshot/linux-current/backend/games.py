"""Read-only Steam inventory; optional local cover analysis via GdkPixbuf."""
import pathlib, re, colorsys
import ambience

def vdf(text):
    tokens=re.findall(r'"(?:\\.|[^"\\])*"|[{}]',text)
    def parse(i=0):
        out={}
        while i<len(tokens):
            if tokens[i]=='}': return out,i+1
            k=tokens[i][1:-1]; i+=1
            if i>=len(tokens): raise ValueError('VDF incompleto')
            if tokens[i]=='{': val,i=parse(i+1)
            else: val=tokens[i][1:-1].replace('\\\\','\\'); i+=1
            out[k]=val
        return out,i
    return parse()[0]

def scan(home=None):
    home=pathlib.Path(home or pathlib.Path.home()); roots=[home/'.local/share/Steam',home/'.steam/steam',home/'.var/app/com.valvesoftware.Steam/.local/share/Steam']; libs=set(); covers=set(); rows={}
    for root in roots:
        if not root.is_dir(): continue
        libs.add(root.resolve()); covers.add(root/'appcache/librarycache')
        try:
            data=vdf((root/'steamapps/libraryfolders.vdf').read_text())['libraryfolders']
            for k,v in data.items():
                if k.isdigit(): libs.add(pathlib.Path(v['path'] if isinstance(v,dict) else v).resolve())
        except (OSError,KeyError,ValueError,TypeError): pass
    for lib in sorted(libs):
        for p in (lib/'steamapps').glob('appmanifest_*.acf'):
            try:
                d=vdf(p.read_text())['AppState']; aid=d['appid']; name=d['name']; folder=lib/'steamapps/common'/d['installdir']
                if not aid.isdigit() or not folder.is_dir() or not int(d.get('StateFlags','0'))&4: continue
                if aid=='250820' or name.casefold()=='steamvr': continue
                if re.match(r'^(Proton|Steam Linux Runtime|Steamworks Common Redistributables|Steam Runtime)',name,re.I): continue
                cover=None
                for c in sorted(covers):
                    candidates=[c/f'{aid}_library_600x900.jpg',c/f'{aid}_header.jpg',c/aid/'library_600x900.jpg',c/aid/'header.jpg']
                    cover=next((x for x in candidates if x.is_file()),None)
                    if not cover and (c/aid).is_dir():
                        cover=next(iter(sorted((c/aid).glob('*/library_600x900.jpg'))),None)
                    if cover: break
                rows[aid]={'id':aid,'name':name,'cover':cover}
            except (OSError,KeyError,ValueError,TypeError): continue
    return sorted(rows.values(),key=lambda x:x['name'].casefold())

def palette(cover):
    if not cover: return None
    try:
        import gi
        gi.require_version('GdkPixbuf','2.0')
        from gi.repository import GdkPixbuf
        p=GdkPixbuf.Pixbuf.new_from_file_at_scale(str(cover),48,48,True)
        data=p.get_pixels(); stride=p.get_rowstride(); n=p.get_n_channels(); bins={}
        for y in range(p.get_height()):
            for x in range(p.get_width()):
                i=y*stride+x*n; r,g,b=data[i:i+3]
                if max(r,g,b)<55 or max(r,g,b)-min(r,g,b)<35 or (n==4 and data[i+3]<128): continue
                k=(r//32,g//32,b//32); a=bins.setdefault(k,[0,0,0,0]); a[0]+=1; a[1]+=r; a[2]+=g; a[3]+=b
        if not bins:return None
        a=max(bins.values(),key=lambda a:a[0]); return ''.join(f'{round(v/a[0]):02X}' for v in a[1:])
    except Exception: return None

THEMES = {
    "assassin's creed odyssey": ['0088DD','E6B84A','00BFA5','FFFFFF'],
    "assassin's creed origins": ['FFAA22','D4AF37','1646D8','00BFA5'],
    'assetto corsa evo': ['FF1828','FFFFFF','FF7900','0066FF'],
    'automobilista 2': ['FF6600','FFDD00','00CC55','0088FF'],
    'medal of honor: above and beyond': ['7B9638','C4A45E','B0C4DE','FF4400'],
    'moss vr': ['39D353','00C9A7','A77BFF','FFC857'],
    'moss': ['39D353','00C9A7','A77BFF','FFC857'],
    'rise of the tomb raider': ['65CFFF','DDF6FF','FF7722','B51C35'],
    'the elder scrolls v: skyrim vr': ['A8D8FF','FFFFFF','7955FF','FF5500'],
}

def suggestions(game):
    key=' '.join(game['name'].replace('™','').replace('®','').replace('’',"'").casefold().split())
    if key in THEMES: return THEMES[key][:], 'Temática'
    return ranked_palette(game.get('cover')), 'Capa local'

def rank_pixels(pixels):
    bins={}
    for r,g,b in pixels:
        h,s,v=colorsys.rgb_to_hsv(r/255,g/255,b/255)
        if s<.30 or v<.30: continue
        k=int(h*12)%12
        a=bins.setdefault(k,[0.,0.,0.,0.,0.]); w=s*s*v
        a[0]+=w; a[1]+=w*r; a[2]+=w*g; a[3]+=w*b
    result=[]
    for a in sorted(bins.values(),key=lambda a:a[0],reverse=True)[:4]:
        result.append(''.join(f'{round(x/a[0]):02X}' for x in a[1:4]))
    return result

def ranked_palette(cover):
    if not cover: return []
    try:
        import gi
        gi.require_version('GdkPixbuf','2.0')
        from gi.repository import GdkPixbuf
        p=GdkPixbuf.Pixbuf.new_from_file_at_scale(str(cover),48,48,True)
        data=p.get_pixels(); stride=p.get_rowstride(); n=p.get_n_channels()
        return rank_pixels(tuple(data[i:i+3]) for y in range(p.get_height()) for x in range(p.get_width()) for i in [y*stride+x*n] if n!=4 or data[i+3]>=128)
    except Exception: return []

def ambient_palette(game,cover_loader=None):
    return ambience.palette(game,THEMES,cover_loader)


def automatic_profile(game,cache=None):
    colors,source=ambient_palette(game)

    return dict(
        hex=colors[0] if colors else '00BFEF',
        brightness=75,
        effect=0,
        speed=1000,
        flags=['apply','brightness','breathing']
    ),source


def selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        h=pathlib.Path(tmp); s=h/'.local/share/Steam/steamapps'; (s/'common/Test').mkdir(parents=True); (s/'appmanifest_123.acf').write_text('"AppState" { "appid" "123" "name" "Test" "installdir" "Test" "StateFlags" "4" }')
        assert scan(h)[0]['id']=='123'
        (s/'appmanifest_456.acf').write_text('"AppState" { "appid" "456" "name" "Proton Test" "installdir" "Test" "StateFlags" "4" }')
        assert len(scan(h))==1
        assert palette(None) is None
        (s/'appmanifest_250820.acf').write_text('"AppState" { "appid" "250820" "name" "SteamVR" "installdir" "Test" "StateFlags" "4" }')
        assert len(scan(h))==1
        assert suggestions({'name':'Medal of Honor™: Above and Beyond','cover':None})[0][0]=='7B9638'
        assert suggestions({'name':'Moss VR','cover':None})[0][0]=='39D353'
        assert rank_pixels([(100,100,100)]*100+[(255,0,0),(0,255,0)])==['FF0000','00FF00']
if __name__=='__main__': selftest(); print('Inventário: autoteste OK')
