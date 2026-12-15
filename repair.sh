#!/bin/sh
set -eu
# This hook only requests the preinstalled unit. Health data never becomes shell code.
if systemctl is-active --quiet vpngate-harvest.service;then exit 0;fi
if python3 -I - <<'PY'
from pathlib import Path
import json,time
p=Path('/var/lib/vpngate-health/ports.json')
if not p.is_file() or p.stat().st_size>8192:raise SystemExit(1)
d=json.loads(p.read_text())
if abs(time.time()-d['time'])>300 or not d.get('degraded'):raise SystemExit(1)
excluded=set(map(int,Path('/opt/vpngate-sub/excluded').read_text().split()))
if not set(d['degraded'])-excluded:raise SystemExit(1)
PY
then
   # One early refresh at most per ten minutes, including after a failed run.
   last=$(systemctl show vpngate-harvest.service -p ExecMainStartTimestampMonotonic --value)
   now=$(cut -d. -f1 /proc/uptime)
   if [ "$last" = 0 ] || [ $(( now - last / 1000000 )) -ge 600 ];then
     echo 'Repeated proxy failures, scheduling early replenishment'
     systemctl start --no-block vpngate-harvest.service
   fi
fi
