#!/usr/bin/env bash
set -euo pipefail
N=${1:-30}; [[ "$N" =~ ^[0-9]+$ ]] && ((N>=5 && N<=300)) || exit 1
U=machenike-control.service
python3 - "$N" <<'PY'
import subprocess,time,sys,os
u='machenike-control.service'
def snap():
    a=subprocess.check_output(['systemctl','--user','show',u,'-p','MainPID','-p','CPUUsageNSec','-p','MemoryCurrent','-p','TasksCurrent','-p','ActiveState'],text=True)
    return dict(x.split('=',1) for x in a.splitlines())
a=snap(); t=time.monotonic(); print('Medindo serviço e subprocessos por',sys.argv[1],'s',flush=True); time.sleep(int(sys.argv[1])); b=snap(); dt=time.monotonic()-t
if a['MainPID']!=b['MainPID'] or b['ActiveState']!='active': raise SystemExit('Serviço mudou; amostra inválida')
cpu=(int(b['CPUUsageNSec'])-int(a['CPUUsageNSec']))/1e9/dt*100
print(f'CPU de um núcleo: {cpu:.4f}% | total: {cpu/(os.cpu_count() or 1):.4f}%')
print(f'Memória cgroup: {int(b["MemoryCurrent"])/1048576:.2f} MiB | tarefas: {b["TasksCurrent"]}')
print('Não inclui BlueZ, compositor ou GUI separada.')
sys.path.insert(0,os.path.expanduser('~/.local/share/machenike-control-v011b')); import ipc
print(ipc.request('status'))
PY
journalctl --user -u "$U" -n 30 --no-pager
