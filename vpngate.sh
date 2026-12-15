#!/usr/bin/env bash
# VPN Gate - maintained installer. MIT license and original attribution in the payload.
# This script does not need a remote installer or any pre-configured credentials.
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
umask 022
die(){ echo "停止：$*" >&2; exit 1; }
cmd=${1:-install}
wizard=no
if [[ "$cmd" == custom ]]; then
 [[ $# == 1 && -t 0 ]] || die '自定义安装需要交互终端。请在 VPS 的 SSH 窗口运行 bash vpngate.sh custom'
 wizard=yes
 cmd=install
fi
case "$cmd" in
 install|help|-h|--help|status)
   channel=https://www.youtube.com/@linghaoxieyi
   radar=https://vps.linghaolab.com/
   upstream=erick-hj010/vpngate-auto-sub
   author=零号协议
   if [[ -t 1 && ( -n "${WT_SESSION:-}" || "${TERM_PROGRAM:-}" =~ ^(iTerm.app|WezTerm|vscode)$ || "${TERM:-}" == xterm-kitty ) ]];then
     printf -v author '\033]8;;%s\033\\零号协议\033]8;;\033\\' "$channel"
   fi
   if [[ "$cmd" == install && -t 1 && -n "${TERM:-}" && "$TERM" != dumb && -z "${NO_COLOR:-}" ]];then
     reset=$'\033[0m'
     heading=$'\033[1;36m' name=$'\033[1;33m' link=$'\033[96m' line=$'\033[94m'
     video=$'\033[1;37;41m' code=$'\033[1;37;44m' scan=$'\033[30;46m'
     light=no
     case "${COLORFGBG:-}" in *';7'|*';15') light=yes ;; esac
     if [[ "$TERM" == *256color* || "${COLORTERM:-}" == truecolor ]];then
       video=$'\033[1;97;48;5;160m' code=$'\033[1;97;48;5;25m' scan=$'\033[1;97;48;5;30m'
       if [[ "$light" == yes ]];then
         heading=$'\033[1;38;5;24m' name=$'\033[1;38;5;17m' link=$'\033[38;5;25m' line=$'\033[38;5;67m'
       else
         heading=$'\033[1;38;5;159m' name=$'\033[1;38;5;222m' link=$'\033[38;5;117m' line=$'\033[38;5;75m'
       fi
     elif [[ "$light" == yes ]];then
       heading=$'\033[34m' name=$'\033[1m' link=$'\033[34m' line=$'\033[34m'
     fi
     # Keep each URL intact on narrow terminals.
     columns=${COLUMNS:-}
     if [[ ! "$columns" =~ ^[1-9][0-9]{0,3}$ ]];then
       columns=$(stty size 2>/dev/null </dev/tty) || columns=0
       columns=${columns##* }
     fi
     if [[ "$columns" =~ ^[1-9][0-9]{0,3}$ && "$columns" -lt 68 ]];then
       rule='' sep=$'\n  '
     else
       rule="  ${line}───────────────────────────────  ${reset}JP · KR"
       sep="${line}│${reset}  "
     fi
     printf ' %s▂%s▄%s▆  VPN Gate 日韩网关%s%s\n\n' "$line" "$link" "$heading" "$reset" "$rule"
     printf ' %s ▶ %s  %s%s%s      %s%s%s%s\n' "$video" "$reset" "$name" "$author" "$reset" "$sep" "$link" "$channel" "$reset"
     printf ' %s</>%s  %s项目出处%s      %s基于 %s%s%s 二次开发\n' "$code" "$reset" "$name" "$reset" "$sep" "$link" "$upstream" "$reset"
     printf ' %s ◎ %s  %sVPS 优惠雷达%s  %s%s%s%s\n\n' "$scan" "$reset" "$name" "$reset" "$sep" "$link" "$radar" "$reset"
   else
     echo 'VPN Gate 日韩网关'
     if [[ "$author" == 零号协议 ]];then
       printf '  零号协议 · YouTube  %s\n' "$channel"
     else
       printf '  %s · YouTube\n' "$author"
     fi
     printf '  基于 %s 二次开发\n  选机参考 · VPS 优惠雷达  %s\n\n' "$upstream" "$radar"
   fi
   ;;
esac
base=/opt/vpngate-gw
sub=/opt/vpngate-sub
state=/var/lib/vpngate-gw
health=/var/lib/vpngate-health/ports.json
unit=/etc/systemd/system
revision=f030e459ca263a90eaf7a7e1e6778c79a80c4473
hash=798912cbd19709af3851cfa774870c60750f6475d78dbf3379b56c68cd81ed6f
work=
cleanup(){ if [[ -n "$work" && "$work" == /var/tmp/vg-kit.?????????? && -d "$work" ]]; then rm -rf --one-file-system -- "$work"; fi; }
trap cleanup EXIT
trap 'echo "第 $LINENO 行执行失败。可用 status 查看服务，修复后重新运行。未打印任何密钥。" >&2' ERR
case "$cmd" in
 help|-h|--help)
   cat <<'HELP'
第一次安装
  bash vpngate.sh          自动识别公网 IPv4 和空闲端口，确认后安装
  bash vpngate.sh custom   自选域名、证书和端口
  bash vpngate.sh check    只预检系统和端口，不安装服务

安装后，在脚本所在目录运行
  bash vpngate.sh status   查看服务、端口和可用入口数
  bash vpngate.sh verify   在本机检查三种订阅
  bash vpngate.sh links    查看私密订阅链接，请先停止录屏
  bash vpngate.sh refresh  立即重新筛选节点

其他用法
  bash vpngate.sh install [auto|manual] [公网IPv4]
  bash vpngate.sh check [auto|manual] [公网IPv4]
  bash vpngate.sh notify [off]   设置或关闭故障通知
  bash vpngate.sh peer [off]     添加或停用备用 VPS
  bash vpngate.sh ca             核对本地根证书指纹
  bash vpngate.sh extract        解包查看源码
  VG_PORTS 限定端口，VG_WEBROOT 指定网站目录，VG_DOMAIN 指定域名。
  VG_TLS=public 使用公信证书，VG_TLS=self 需域名并手动信任本地根证书。
HELP
   exit 0;;
 install|check|status|links|refresh|verify|notify|peer|ca|extract) ;;
 *) die '未知选项。运行 bash vpngate.sh help';;
esac
unpack(){
 work=$(mktemp -d /var/tmp/vg-kit.XXXXXXXXXX)
 sed '1,/^# BEGIN_PAYLOAD$/d' "$0" | base64 -d >"$work/payload.tar.gz"
 echo "bb5795c6f95b7c51d577ea1149624db923af7d0a54d34ac1deff6d88b5b2c80e  $work/payload.tar.gz" | sha256sum -c --status - || die '安装文件损坏，请重新上传'
 mkdir "$work/src"
 tar --no-same-owner -xzf "$work/payload.tar.gz" -C "$work/src"
}
if [[ "$cmd" == extract ]]; then
 unpack
 [[ ! -e ./vpngate-source ]] || die 'vpngate-source 已存在'
 cp -r "$work/src" ./vpngate-source
 echo "已解包到 ./vpngate-source"
 exit 0
fi
[[ $(id -u) = 0 ]] || die '需要管理员权限。请以 root 登录，或在命令前加 sudo。'
[[ "$cmd" == check || -d /run/systemd/system ]] || die '需要 systemd'
arch=amd64-compatible
case "$(uname -m)" in
 x86_64) ;;
 aarch64|arm64) arch=arm64;hash=c905e5b269be631c0b0335ea23e26693d168f01ffc6bedcd818f6e7fa86fcf94;;
 *) die '需要 x86_64 或 ARM64';;
esac
source /etc/os-release
family=apt
py=/usr/bin/python3
case "$ID:$VERSION_ID" in
  debian:12|debian:13|ubuntu:22.04|ubuntu:24.04|ubuntu:26.04) ;;
  rocky:9*|almalinux:9*|centos:9*|rhel:9*|ol:9*) family=dnf;py=/usr/bin/python3.11;;
  rocky:10*|almalinux:10*|centos:10*|rhel:10*|ol:10*|fedora:4[0-9]) family=dnf;;
  *) die '系统不在兼容列表，请查看 README';;
esac
if [[ "$cmd" == install ]];then
 command -v flock >/dev/null || die "需要 util-linux 提供的 flock 命令"
 mkdir -p /run/lock
 exec 9>/run/lock/vpngate-install.lock
 flock -n 9 || die '已有安装任务正在执行'
fi
prereqs(){
 if [[ "$family" == apt ]];then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends ca-certificates curl iproute2 python3 python3-venv openssl logrotate tar gzip util-linux diffutils passwd procps
 else
  local pkgs=(ca-certificates iproute openssl logrotate procps-ng tar gzip util-linux diffutils shadow-utils python3)
  if [[ "$py" == /usr/bin/python3.11 ]];then pkgs+=(python3.11 python3.11-pip);else pkgs+=(python3-pip);fi
  command -v curl >/dev/null || pkgs+=(curl)
  dnf -y install "${pkgs[@]}"
 fi
}
if [[ -n "${VG_PLAN:-}" ]];then
 if [[ "$cmd" == check ]];then
   [[ "$VG_PLAN" == preview ]] || die '预检请设置 VG_PLAN=preview'
 else
   [[ "$cmd" == install && "$VG_PLAN" =~ ^[0-9a-f]{64}$ ]] || die '安装前请先获取有效的预检标识'
 fi
fi
if ! command -v python3 >/dev/null || ! command -v ip >/dev/null;then
 [[ -z "${VG_PLAN:-}" ]] || die '预检需要 Python 3 及 iproute，请先确认依赖'
 [[ "$cmd" == install ]] || die '检查需要 Python 3 及 iproute，请先安装系统依赖'
 echo '先安装 Python 和基础网络工具'
 prereqs
fi
mode=${VG_MODE:-auto}
if [[ "${2:-}" == auto || "${2:-}" == manual ]];then mode=$2;shift;fi
[[ "$mode" == auto || "$mode" == manual ]] || die '可选 auto 或 manual'
subport=8443
for f in "$base" "$state" "$sub"; do [[ ! -L "$f" ]] || die "拒绝写入软链接 $f"; done
managed=no
if [[ -f "$base/REVISION" && "$(cat "$base/REVISION")" == "$revision" && -f "$unit/vpngate-gw.service" ]]; then managed=yes; fi
if [[ "$managed" == yes && -f "$base/scripts/ports.py" ]];then subport=$(python3 -B "$base/scripts/ports.py" sub);fi
ip=${2:-}
if [[ "$cmd" == peer || "$cmd" == notify || "$cmd" == ca ]];then ip=;fi
if [[ -z "$ip" && -f "$base/public.ip" ]];then ip=$(cat "$base/public.ip");fi
if [[ -z "$ip" && -f "$unit/vpngate-harvest.service" ]];then ip=$(sed -nE 's/^ExecStart=.*--public-host ([0-9.]+).*/\1/p' "$unit/vpngate-harvest.service");fi
if [[ -z "$ip" ]]; then ip=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1);exit}}');fi
[[ "$ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || die '未识别公网 IPv4，请在 install 后指定'
if [[ -s "$base/public.ip" && "$ip" != "$(cat "$base/public.ip")" ]];then die '该安装已绑定其他 IP，拒绝覆盖';fi
host="$ip"
tls=public
if [[ -s "$base/hostname" ]];then host=$(cat "$base/hostname");fi
if [[ -s "$base/tls-mode" ]];then tls=$(cat "$base/tls-mode");fi
if [[ "$cmd" == ca ]];then
 [[ "$tls" == self ]] || die '当前使用公信证书，无需导入本地根证书'
 echo '只导出 root.crt，绝不分享私钥。文件在 /opt/vpngate-sub/self/root.crt'
 openssl x509 -in "$sub/self/root.crt" -noout -fingerprint -sha256 -enddate
 exit 0
fi
if [[ "$cmd" == peer || "$cmd" == notify ]];then
 [[ -f "$sub/peer.py" ]] || die '请先完成增强版安装'
 [[ "$#" == 1 || ( "$#" == 2 && "$2" == off ) ]] || die '请使用 peer 或 notify，关闭时追加 off，勿将秘密写入命令行'
 "$py" -B "$sub/peer.py" "$cmd" "${2:-on}" "$host"
 if [[ "$cmd" == peer ]];then systemctl restart vpngate-sub.service;fi
 exit 0
fi
if [[ "$cmd" == links ]]; then
 [[ -s "$sub/token" ]] || die '未安装订阅服务'
 echo "只复制与你的客户端对应的一行 https 链接。请勿分享或截图。"
 token=$(cat "$sub/token")
 [[ "$token" =~ ^[0-9a-f]{48}$ ]] || die '令牌格式错误'
 printf 'v2rayN / v2rayNG\nhttps://%s:%s/s/%s\nClash / Mihomo\nhttps://%s:%s/clash/%s\nShadowrocket\nhttps://%s:%s/rocket/%s\n' "$host" "$subport" "$token" "$host" "$subport" "$token" "$host" "$subport" "$token"
 exit 0
fi
status(){
 echo "订阅地址主机 $host   证书模式 $tls"
 if [[ -s "$base/scripts/monitor.py" ]];then "$py" -I -B "$base/scripts/monitor.py" status;fi
 if [[ -f "$base/scripts/ports.py" ]];then python3 -B "$base/scripts/ports.py" show;fi
 for svc in vpngate-gw vpngate-sub vpngate-harvest.timer vpngate-check.timer vpngate-cert.timer;do
   echo "$svc  $(systemctl is-active "$svc" || true)"
 done
 if [[ -f "$health" ]];then
   python3 - "$health" "$sub/excluded" <<'PY'
from pathlib import Path
import sys,json,time
d=json.loads(Path(sys.argv[1]).read_text())
if abs(time.time()-d['time'])>420:raise SystemExit('检测结果已过期，订阅暂停，请查看 vpngate-check 日志')
active=set(d['ports'])-set(map(int,Path(sys.argv[2]).read_text().split()))
print('上次检查距今 %d 秒，健康且未排除的入口 %d 个'%(time.time()-d['time'],len(active)))
PY
 fi
}
verify(){
 python3 - "$host" "$subport" "$tls" <<'PY'
import sys,base64,urllib.request,ssl,re,pathlib,http.client
token=pathlib.Path('/opt/vpngate-sub/token').read_text().strip()
ctx=ssl.create_default_context(cafile="/opt/vpngate-sub/self/root.crt" if sys.argv[3]=="self" else None)
sets=[]
for mode in ['s','rocket','clash']:
 c=http.client.HTTPSConnection('127.0.0.1',int(sys.argv[2]),timeout=10,context=ssl.create_default_context())
 c._tunnel_host=None
 try:
  import socket
  sock=socket.create_connection(('127.0.0.1',int(sys.argv[2])),10)
  c.sock=ctx.wrap_socket(sock,server_hostname=sys.argv[1])
  c.request('GET','/'+mode+'/'+token)
  r=c.getresponse(); b=r.read()
  if r.status!=200:raise ValueError()
  if mode=='clash': ports=re.findall(rb'^    server: ([a-z0-9.-]+)\n    port: (\d+)$',b,re.M)
  else:ports=re.findall(rb'@([a-z0-9.-]+):(\d+)#',base64.b64decode(b,validate=True))
  assert len(ports)>0 and len(ports)==len(set(ports))
  sets.append(set(ports));print(mode,'HTTPS OK',len(ports))
 except Exception:raise SystemExit('订阅检查未通过，请检查证书、健康检测和订阅服务')
 finally:c.close()
assert sets[0]==sets[1]==sets[2]
PY
}
case "$cmd" in
 status) status;exit 0;;
 verify) verify;exit 0;;
 refresh) systemctl start vpngate-harvest.service; systemctl start vpngate-check.service; verify; exit 0;;
esac
echo "[1/5] 检查系统、端口、安装包与可用空间"
unpack
printf '系统 %s  公网 IPv4 %s\n' "$PRETTY_NAME" "$ip"
[[ $(df -Pm /opt | awk 'END {print $4}') -ge 300 ]] || die '至少预留 300 MiB 空间'
if [[ "$managed" == no ]];then
 if [[ ! -f "$base/.installing" ]];then
   for f in "$base" "$state" "$sub" "$unit"/vpngate-*.service "$unit"/vpngate-*.timer /etc/letsencrypt/live/vpngate-sub;do [[ ! -e "$f" ]] || die "已存在 $f，未覆盖"; done
   ! getent passwd vpngate >/dev/null || die '账户 vpngate 已存在，请核对用途'
 fi
fi
if [[ "$managed" == no && ! -s "$base/hostname" ]];then
 domain=${VG_DOMAIN:-}
 tls=${VG_TLS:-public}
 if [[ "$wizard" == yes && -z "${VG_DOMAIN:-}" ]];then
   echo '没有域名也能用。若使用域名，请先将它解析到上面的 IP。'
   read -r -p "订阅地址 [回车使用 $ip，或输入域名] " domain
 fi
 if [[ -n "$domain" ]];then
   host=$(python3 -B "$work/src/scripts/tls_local.py" validate "$domain" "$ip")
   if [[ "$wizard" == yes && -z "${VG_TLS:-}" ]];then
     echo '1  自动申请公信证书，需开放 TCP 80（推荐）'
     echo '2  使用自签证书，需在每台设备上信任本地根证书'
     read -r -p '证书类型 [回车选 1] ' certopt
     case "$certopt" in 2) tls=self;; 1|'') tls=public;; *) die '请选择 1 或 2';; esac
   fi
 fi
else
 if [[ -n "${VG_DOMAIN:-}" && "$VG_DOMAIN" != "$host" ]];then die '已有安装，不能直接替换域名';fi
 if [[ -n "${VG_TLS:-}" && "$VG_TLS" != "$tls" ]];then die '已有安装，不能直接替换证书模式';fi
fi
[[ "$tls" == public || ( "$tls" == self && "$host" != "$ip" ) ]] || die '自签模式需要域名。VG_TLS 可选 public 或 self'
echo "订阅主机 $host    证书模式 $tls"
acme=(--standalone)
acme_mode=standalone
if [[ -z "${VG_WEBROOT:-}" && -s "$base/webroot" ]];then VG_WEBROOT=$(cat "$base/webroot");fi
if [[ -n "${VG_WEBROOT:-}" ]];then
 [[ "$VG_WEBROOT" == /* && -d "$VG_WEBROOT" ]] || die 'VG_WEBROOT 必须为已有站点的绝对目录'
 acme=(--webroot -w "$VG_WEBROOT")
 acme_mode=webroot
fi
if [[ "$tls" == self ]];then
 [[ "$acme_mode" != webroot ]] || die '自签不需要 VG_WEBROOT'
 acme_mode=self
fi
if [[ "$managed" == yes || -s "$base/ports.json" ]];then
 echo '发现现有网关，保留原入口和密钥'
 if [[ -f "$base/scripts/ports.py" ]];then python3 -B "$base/scripts/ports.py" show;fi
else
 if [[ "$wizard" == yes && -z "${VG_MODE:-}" ]];then
   read -r -p '端口模式 [回车或 1 自动分配，2 逐个指定] ' choice
   case "$choice" in 1|'') mode=auto;;2) mode=manual;;*) die '无效选项';;esac
   if [[ -z "${VG_PORTS:-}" ]];then
     echo '能自行开放端口就直接回车。若只能用指定端口，请填写清单。'
     read -r -p '端口清单 [回车不限，例如 8443,23001-23003] ' VG_PORTS
   fi
 fi
 if [[ "$mode" == manual ]];then
   echo '订阅和日韩自动必填。其他入口输入 0 可跳过，回车采用默认值。'
 fi
 python3 -B "$work/src/scripts/ports.py" "$mode" "$work/ports.json" "${VG_PORTS:-}" "$acme_mode"
 subport=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["8443"])' "$work/ports.json")
 echo '请在云安全组和系统防火墙中放行上面的公网 TCP 端口。'
 echo '脚本只检查本机占用情况，不修改防火墙。请保留 SSH 规则。'
fi
if command -v python3 >/dev/null;then
 python3 - "$ip" <<'PY'
import ipaddress,sys
a=ipaddress.IPv4Address(sys.argv[1])
if not a.is_global or a.is_multicast:raise SystemExit('需要公网 IPv4。如使用 NAT，请显式指定公网 IP 并转发所需端口')
PY
fi
if [[ -n "${VG_PLAN:-}" ]];then
 [[ -s "$work/ports.json" && ! -e "$base/.installing" ]] || die '已有网关或未完成的安装，请先检查现有状态'
 plan=$({
   printf '%s\0' "$ip" "$host" "$tls" "$acme_mode" "${VG_WEBROOT:-}" "$arch" "$ID" "$VERSION_ID"
   cat "$work/ports.json" "$0"
 } | sha256sum | cut -d ' ' -f 1)
 if [[ "$cmd" == check ]];then
   printf 'VG_PLAN=%s\n' "$plan"
 else
   [[ "$VG_PLAN" == "$plan" ]] || die '安装方案已变化，请重新预检并确认地址、证书和端口'
 fi
fi
if [[ "$cmd" = check ]];then echo '本机检查通过。外部防火墙及网络连通性仍需实测。'; exit 0;fi
if [[ "$managed" == yes && ! -e "$base/.installing" ]];then
 echo '已部署。重复运行仅检查状态，不覆盖配置。'
 status; verify; exit 0
fi
if [[ "$tls" == public ]];then
 echo '安装会申请并自动续签 Let’s Encrypt 证书。请阅读 https://letsencrypt.org/repository/'
 if [[ "${ACCEPT_LE_TOS:-}" != yes ]];then
  if [[ $# == 0 && -t 0 && "$managed" == no && ! -e "$base/.installing" ]];then
   read -r -p '端口已放行并同意协议？[y 安装，c 自定义，回车取消] ' ok || exit 1
   if [[ "$ok" == c || "$ok" == C ]];then
     cleanup
     work=
     exec 9>&-
     exec bash "$0" custom
   fi
  else
   read -r -p '端口已放行并同意协议？[输入 y 安装，回车取消] ' ok || exit 1
  fi
  [[ "$ok" == y || "$ok" == Y ]] || { echo '已取消。准备好后可重新运行脚本。'; exit 1; }
 fi
else
 echo '自签模式会自动续签站点证书。部分客户端不信任本地根证书，请勿关闭证书校验。'
 if [[ "${ACCEPT_LOCAL_CA:-}" != yes ]];then
   read -r -p '确认使用本地根证书？[输入 y 安装，回车取消] ' ok || exit 1
   [[ "$ok" == y || "$ok" == Y ]] || { echo '已取消。准备好后可重新运行脚本。'; exit 1; }
 fi
fi
echo '[2/5] 安装运行依赖和已校验的 Mihomo'
prereqs
"$py" -c 'import sys; assert sys.version_info >= (3,10)' || die "运行时需要 Python 3.10 或更新版本"
install -d -m 755 "$base" "$base/scripts" "$sub"
touch "$base/.installing"
if [[ "$acme_mode" == webroot ]]; then printf '%s\n' "$VG_WEBROOT" >"$base/webroot";fi
if [[ -s "$work/ports.json" ]];then install -m644 "$work/ports.json" "$base/ports.json";fi
echo "$ip" >"$base/public.ip"
echo "$host" >"$base/hostname"
echo "$tls" >"$base/tls-mode"
getent passwd vpngate >/dev/null || useradd -r -d "$state" -s /usr/sbin/nologin -U vpngate
install -d -m 700 -o vpngate -g vpngate "$state"
curl -fLsS --retry 3 --max-time 180 -o "$work/core.gz" https://github.com/MetaCubeX/mihomo/releases/download/v1.19.35/mihomo-linux-$arch-v1.19.35.gz
echo "$hash  $work/core.gz" | sha256sum -c --status - || die '内核校验不通过'
gzip -dc "$work/core.gz" > "$work/core"
install -m 755 "$work/core" "$base/mihomo"
src="$work/src"
install -m 644 "$src"/scripts/{ports,monitor,history_cache,harvest,build_clash,regional,check,entries}.py "$base/scripts/"
install -m 644 "$src"/scripts/{ports,entries,serve,peer,monitor,tls_local}.py "$sub/"
install -m 644 "$src"/{REVISION,LICENSE} "$base/"
install -m 755 "$src"/{apply,repair}.sh "$base/"
install -d -m755 /etc/logrotate.d
install -m 644 "$src/units/vpngate-gw" /etc/logrotate.d/vpngate-gw
for f in "$src"/units/vpngate-*.{service,timer};do sed "s/@PUBLIC_IP@/$ip/g;s/@SUB_HOST@/$host/g;s|/usr/bin/python3 |$py |g" "$f" > "$unit/$(basename "$f")";done
install -d -m 755 "$unit/vpngate-harvest.service.d"
install -m 644 "$src/units/apply.conf" "$unit/vpngate-harvest.service.d/"
if [[ ! -s "$sub/token" ]];then (umask 077; openssl rand -hex 24 > "$sub/token");fi
touch "$sub/excluded"
(umask 077; touch "$sub/peer" "$sub/webhook.json")
python3 - <<'PY'
import os,json,grp,secrets,pathlib
p=pathlib.Path('/var/lib/vpngate-gw/extra.json')
if not p.exists():
 os.umask(0o077)
 p.write_text(json.dumps([dict(cc=cc,i=i,port=base+i,password=secrets.token_urlsafe(24)) for base,cc in [(21400,'JP'),(21500,'KR')] for i in range(1,8)]))
 os.chown(p,0,grp.getgrnam('vpngate').gr_gid)
 os.chmod(p,0o640)
PY
if [[ "$tls" == self ]];then
 echo '[3/5] 创建本地根及域名证书，启动续签管理'
 "$py" -B "$sub/tls_local.py" init
 sed -i "s|/etc/letsencrypt/live/vpngate-sub/|$sub/self/|g" "$unit/vpngate-sub.service"
 sed -i "s|^ExecStart=.*|ExecStart=$py -B $sub/tls_local.py renew|" "$unit/vpngate-cert.service"
 echo '请使用 bash vpngate.sh ca 查看根证书指纹，先核对再信任'
else
 subject=(--preferred-profile shortlived --ip-address "$ip")
 if [[ "$host" != "$ip" ]];then subject=(-d "$host");fi
echo '[3/5] 签发 HTTPS 证书。请确保公网可访问 TCP 80'
"$py" -m venv "$sub/acme"
"$sub/acme/bin/python" -m pip install --disable-pip-version-check -q --only-binary=:all: --no-cache-dir 'certbot==5.11.0'
"$sub/acme/bin/certbot" certonly "${acme[@]}" --non-interactive --register-unsafely-without-email --agree-tos "${subject[@]}" --cert-name vpngate-sub --keep-until-expiring --key-type ecdsa
fi
if [[ ! "$0" -ef "$base/vpngate.sh" ]];then install -m755 "$0" "$base/vpngate.sh";fi
systemctl daemon-reload
if command -v systemd-analyze >/dev/null;then systemd-analyze verify "$unit"/vpngate-*.{service,timer};fi
echo '[4/5] 筛选日本、韩国节点并核验出口，通常需要数分钟'
systemctl start vpngate-harvest.service || die "筛选失败。检查 VPN Gate 网络和日志，稍后重跑即可"
systemctl enable --now vpngate-gw.service
systemctl start vpngate-check.service
echo '[5/5] 启动订阅、自动刷新及证书续期，验证三种订阅'
systemctl enable --now vpngate-sub.service vpngate-harvest.timer vpngate-cert.timer vpngate-check.timer
sleep 2
verify
rm -f -- "$base/.installing"
status
echo '安装完成，三种订阅已通过本机检查。'
echo '停止录屏和共享屏幕后，运行以下命令查看私密链接'
echo '  bash /opt/vpngate-gw/vpngate.sh links'
echo '在客户端导入对应链接并更新，先试用「日韩自动」。'
exit 0
# BEGIN_PAYLOAD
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
