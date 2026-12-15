#!/bin/sh
set -eu
cd /var/lib/vpngate-gw
ports=$(python3 -B /opt/vpngate-gw/scripts/ports.py list)
unit=vpngate-gw.service
check() {
  if systemctl is-active --quiet "$unit";then
    systemctl reload "$unit" || return 1
  else
    systemctl start "$unit" || return 1
  fi
  sleep 4
  pid=$(systemctl show "$unit" -p MainPID --value)
  test "$pid" -gt 1 || return 1
  for port in $ports;do
    ss -Hltpn "sport = :$port" | grep -q "pid=$pid," || return 1
  done
}
if systemctl is-active --quiet "$unit" && runuser -u vpngate -- cmp -s config.yaml config.yaml.bak;then
  echo "Unchanged, skipped reload"
  exit 0
fi
if check;then
  echo "Applied, all gateway ports verified"
  systemctl --no-block start vpngate-check.service
  exit 0
fi
echo "Failed to verify listeners, rolling back" >&2
runuser -u vpngate -- /usr/bin/python3 -I - <<'PY'
import os
os.replace("config.yaml.bak","config.yaml")
PY
check || systemctl restart "$unit"
exit 1
