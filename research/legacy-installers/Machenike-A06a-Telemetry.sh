#!/usr/bin/env bash
set -euo pipefail
python3 - <<'PY'
from pathlib import Path
import json, subprocess, re

def read(p):
    try:return p.read_text().strip()
    except OSError:return None

def fields(p, names):
    return {n:v for n in names if (v:=read(p/n)) is not None}

def snapshot():
    print('\n=== POWER SUPPLY ===')
    for p in sorted(Path('/sys/class/power_supply').glob('*')):
        d=fields(p,['type','scope','present','capacity','capacity_level','status','model_name','manufacturer','online'])
        print(json.dumps({'name':p.name,'path':str(p.resolve()),**d},ensure_ascii=False))
    print('\n=== INPUT / HID ===')
    for p in sorted(Path('/sys/class/input').glob('input*')):
        d=fields(p,['name','id/bustype','id/vendor','id/product'])
        if ('machenike' in d.get('name','').lower() or 'zhixu' in d.get('name','').lower() or (d.get('id/vendor'),d.get('id/product')) in [('413d','2131'),('045e','028e')]):
            print(json.dumps({'input':p.name,'path':str(p.resolve()),**d},ensure_ascii=False))
    print('\n=== USB ===')
    for p in sorted(Path('/sys/bus/usb/devices').glob('*')):
        d=fields(p,['idVendor','idProduct','manufacturer','product'])
        if (d.get('idVendor'),d.get('idProduct')) in [('413d','2131'),('045e','028e')]:print(json.dumps({'usb':p.name,**d},ensure_ascii=False))
    print('\n=== UPOWER (CACHE DO SISTEMA) ===')
    try:
        r=subprocess.run(['upower','-d'],capture_output=True,text=True,timeout=5)
        for block in re.split(r'\n(?=Device:)',r.stdout):
            if re.search(r'machenike|zhixu|gamepad|gaming.input|joystick|controller',block,re.I):
                for line in block.splitlines():
                    if re.search(r'^(Device:|\s*(native-path|model|vendor|power supply|present|state|percentage|battery-level|gaming-input):)',line):print(line)
    except (OSError,subprocess.TimeoutExpired):print('UPower indisponivel')
    print('=== FIM DA AMOSTRA ===',flush=True)
print('A06a — TELEMETRIA NATIVA / SOMENTE LEITURA')
for label in ['Controle ligado pelo dongle, fora da base','Controle ainda ligado, colocado na base','Controle desligado']:
    print('\n>>> '+label,flush=True)
    try:
        with open('/dev/tty') as tty:
            print('Pressione ENTER quando pronto.',flush=True); tty.readline()
    except OSError: print('Terminal indisponivel');break
    snapshot()
print('\nNenhum arquivo, comando RGB ou configuracao alterado.')
PY
