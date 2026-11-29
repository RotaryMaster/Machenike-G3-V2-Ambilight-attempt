#!/usr/bin/env bash
set -euo pipefail
if command -v wl-copy >/dev/null; then exec > >(tee >(wl-copy)) 2>&1; fi
python3 -B - <<'PY'
import os,re,time,pathlib,collections
P=pathlib.Path; home=P.home()
print('=== A09.3c - FONTES CONTEXTUAIS NOS JOGOS ===',flush=True)
print('OFFLINE / SOMENTE LEITURA / SEM RGB')
# Leitura de manifestos Steam, sem executar arquivos dos jogos.
roots=[home/'.local/share/Steam',home/'.steam/steam',home/'.var/app/com.valvesoftware.Steam/.local/share/Steam']
libs=set()
for root in roots:
    if not root.is_dir(): continue
    libs.add(root.resolve())
    try:
        for path in re.findall(r'"path"\s+"([^"\n]+)"',(root/'steamapps/libraryfolders.vdf').read_text(errors='replace')):
            libs.add(P(path).resolve())
    except OSError: pass
markers={
 'Discord RPC':(b'discord-rpc',b'discord_rpc',b'discord-ipc-',b'discord_updatepresence',b'discord_initialize'),
 'Discord Game SDK':(b'discord_game_sdk',b'discordcreate',b'discord::activitymanager'),
 'Steam Rich Presence':(b'setrichpresence',b'steam_display',b'getfriendrichpresence'),
 'Telemetria/API':(b'project cars 2',b'sharedmemory',b'udp telemetry',b'telemetry api'),
}
seen=set(); total=0
for lib in sorted(libs):
    for manifest in sorted((lib/'steamapps').glob('appmanifest_*.acf')):
        try:
            text=manifest.read_text(errors='replace')
            def field(k):
                m=re.search(r'"'+k+r'"\s+"([^"\n]*)"',text,re.I); return m.group(1) if m else ''
            aid,name,folder=field('appid'),field('name'),field('installdir')
            game=(lib/'steamapps/common'/folder).resolve()
            if not aid.isdigit() or aid in seen or not folder or not game.is_dir(): continue
            if not game.is_relative_to((lib/'steamapps/common').resolve()): continue
            if re.match(r'^(Proton|Steam Linux Runtime|Steamworks Common Redistributables|Steam Runtime|SteamVR)',name,re.I): continue
        except OSError: continue
        seen.add(aid); total+=1
        print(f'\n=== {name} | {aid} ===',flush=True)
        candidates=[]; hints=[]; visited=0; truncated=False
        for d,dirs,files in os.walk(game,followlinks=False):
            dirs[:]=sorted(x for x in dirs if x.casefold() not in {'movies','textures','audio','sound','sounds','video','localization','redist','_commonredist'})
            for f in sorted(files):
                visited+=1
                if visited>30000: truncated=True; break
                p=P(d)/f; low=f.casefold(); rel=str(p.relative_to(game))
                if p.is_symlink(): continue
                if any(x in low for x in ('discord','richpresence','rich_presence','telemetry','sharedmemory','skse','script extender')):
                    if len(hints)<40: hints.append(rel)
                if p.suffix.casefold() in {'.exe','.dll','.so'} or '.so.' in low:
                    try: size=p.stat().st_size
                    except OSError: continue
                    if size==0: continue
                    rank=0 if any(x in low for x in ('discord','steam_api','telemetry','game_sdk')) else 1 if p.suffix.casefold()=='.exe' else 2 if any(x in low for x in ('gameassembly','unityplayer','engine')) else 3
                    candidates.append((rank,rel,p,size))
            if truncated: break
        for h in hints: print('  NOME:',h)
        budget=96*1024*1024; used=0; scanned=0; matches=0
        for rank,rel,p,size in sorted(candidates)[:40]:
            if budget<=0: break
            # Janela inicial e final, sem carregar executaveis inteiros grandes.
            limit=min(size,8*1024*1024,budget)
            try:
                with p.open('rb') as f:
                    first=f.read((limit+1)//2 if size>limit else limit)
                    if size>limit and limit//2:
                        f.seek(size-limit//2); last=f.read(limit//2)
                    else: last=b''
            except OSError: continue
            used+=len(first)+len(last); budget-=len(first)+len(last); scanned+=1
            chunks=(first.lower(),last.lower())
            for label,terms in markers.items():
                hits=[t.decode() for t in terms if any(t in c or t.decode().encode('utf-16le') in c for c in chunks)]
                if hits:
                    matches+=1; print(f'  INDICIO {label}: {rel} | {", ".join(hits)}')
        print(f'  Arquivos enumerados: {visited}; binarios amostrados: {scanned}/{len(candidates)}; leitura: {used/1048576:.1f} MiB')
        if truncated: print('  LIMITE DE ENUMERACAO ATINGIDO')
        if not matches and not hints: print('  Nenhum indicio na amostra; ausencia de suporte NAO comprovada.')
        # Somente nomes e tamanhos de logs locais conhecidos; nao ler saves/credenciais.
        for rel in ('logs','Logs','Saved/Logs','Binaries/Win64','Data/SKSE/Plugins'):
            d=game/rel
            if d.is_dir() and not d.is_symlink():
                print('  DIRETORIO:',rel)
        print('  Nenhum jogo executado.')
print(f'\n=== CONCLUIDO | {total} JOGOS ===')
print('Nenhuma alteracao de arquivos, rede, RGB ou processos permanentes.')
print('Marcadores estaticos nao comprovam publicacao de eventos em tempo real.')
PY
