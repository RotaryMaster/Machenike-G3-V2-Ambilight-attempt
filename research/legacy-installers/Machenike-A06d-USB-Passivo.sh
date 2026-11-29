#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' '=== A06d — USBMON PASSIVO / SEM COMANDOS AO CONTROLE ==='
read -r -p 'Controle ligado pelo dongle, fora da base, sem jogos. ENTER: ' _
mapfile -t DEVICES < <(python3 - <<'PY'
from pathlib import Path
for p in Path('/sys/bus/usb/devices').iterdir():
    try:
        if [(p/x).read_text().strip().lower() for x in ('idVendor','idProduct','manufacturer','product')]==['045e','028e','zhixu','controller']:
            print(p)
    except OSError: pass
PY
)
if (( ${#DEVICES[@]} != 1 )); then echo 'ERRO: esperado exatamente um USB ZhiXu 045e:028e Controller.'; exit 1; fi
DEV=${DEVICES[0]}
BUS=$(cat "$DEV/busnum"); ADDR=$(cat "$DEV/devnum")
MON="/sys/kernel/debug/usb/usbmon/${BUS}u"
printf 'Alvo: %s | bus=%s dev=%s\n' "$DEV" "$BUS" "$ADDR"
if ! sudo -v; then echo 'Sem acesso administrativo temporario.'; exit 1; fi
if ! sudo test -r "$MON"; then
    echo 'usbmon indisponivel. Nenhum modulo sera carregado sem autorizacao.'
    echo 'Para habilitar temporariamente apenas o monitor passivo, se desejar:'
    echo 'sudo modprobe usbmon'
    echo 'Depois execute este script novamente. Se ainda falhar, envie o resultado.'
    exit 2
fi
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/parse.py" <<'PY'
import sys,collections
bus,dev=map(int,sys.argv[1:]); counts=collections.Counter(); samples=collections.defaultdict(collections.Counter); varying={}; total=0
for line in sys.stdin:
    p=line.split()
    if len(p)<6: continue
    try:
        typ,b,d,ep=p[3].split(':'); b,d,ep=map(int,(b,d,ep))
        if b!=bus or d!=dev: continue
        if not (p[2]=='C' and typ.endswith('i')): continue
        status=p[4]; n=int(p[5]); key=(typ,ep,status,n); counts[key]+=1; total+=1
        if len(p)>6 and p[6]=='=':
            data=bytes.fromhex(''.join(p[7:])); group=(typ,ep,n,len(data),data[:2].hex()); c=samples[group]
            if data in c or len(c)<64: c[data]+=1
            v=varying.setdefault(group,[set() for _ in data]);
            for i,x in enumerate(data): v[i].add(x)
    except (ValueError,IndexError): continue
print('Total de completions IN do alvo:',total)
for k,n in sorted(counts.items()): print('COUNT',k,n)
for g,c in sorted(samples.items()):
    print('GROUP',g,'variantes armazenadas:',len(c))
    for data,n in c.most_common(8): print(' DATA',n,data.hex(' '))
    print(' BYTES VARIAVEIS (offset zero):', ' '.join(f'{i}:'+','.join(f'{x:02x}' for x in sorted(v)[:12])+('...' if len(v)>12 else '') for i,v in enumerate(varying[g]) if len(v)>1) or 'nenhum')
if not total: print('SEM PACOTES: resultado inconclusivo; nao prova ausencia de telemetria.')
PY
capture(){
    local name=$1 duration=$2 current_bus current_addr
    if [[ ! -r "$DEV/devnum" ]]; then echo 'Dispositivo ausente; captura cancelada.'; return 1; fi
    current_bus=$(cat "$DEV/busnum"); current_addr=$(cat "$DEV/devnum")
    if [[ $(cat "$DEV/manufacturer") != ZhiXu || $(cat "$DEV/idVendor") != 045e || $(cat "$DEV/idProduct") != 028e ]]; then echo 'Identidade mudou; cancelado.'; return 1; fi
    echo "=== $name (${duration}s) bus=$current_bus dev=$current_addr ==="
    set +e
    sudo -n timeout "$duration" cat "/sys/kernel/debug/usb/usbmon/${current_bus}u" | python3 "$TMP/parse.py" "$current_bus" "$current_addr"
    local -a codes=("${PIPESTATUS[@]}")
    set -e
    if [[ ${codes[0]} != 0 && ${codes[0]} != 124 ]] || [[ ${codes[1]} != 0 ]]; then echo "Falha captura: ${codes[*]}"; return 1; fi
    if [[ ! -r "$DEV/devnum" ]] || [[ $(cat "$DEV/devnum") != "$current_addr" ]]; then echo 'ATENCAO: dispositivo mudou/desconectou durante a captura; amostra parcial.'; fi
}
capture 'FORA DA BASE - repouso sem tocar nos botoes' 8
read -r -p 'ENTER para iniciar captura; coloque o controle ligado na base imediatamente depois, sem tocar nos botoes: ' _
capture 'TRANSICAO PARA BASE' 15
read -r -p 'Controle ligado na base, sem tocar nos botoes. ENTER: ' _
capture 'NA BASE - repouso' 8
read -r -p 'ENTER para iniciar captura; retire o controle ligado da base imediatamente depois: ' _
capture 'TRANSICAO PARA FORA DA BASE' 15
printf '%s\n' '=== CONCLUIDO: nenhum comando USB enviado pelo script, nenhum driver alterado ==='
