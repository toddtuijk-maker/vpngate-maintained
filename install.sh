#!/usr/bin/env bash
# Quick installer for a published release. Read the full block before running it.
{
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ $EUID == 0 ]] || fail '请以 root 登录 VPS 后重试。'
case "$*" in
  ''|custom|check) ;;
  *) fail '快捷安装支持默认安装、custom 自定义和 check 预检。' ;;
esac
if [[ "$*" != check ]]; then
  exec 3</dev/tty || fail '请在有交互终端的 SSH 窗口运行，或按 SKILL.md 预检。'
fi
for tool in curl mktemp sha256sum; do
  command -v "$tool" >/dev/null || fail "需要先安装 $tool。"
done
url=https://github.com/toddtuijk-maker/vpngate-maintained/releases/download/v2026.12.15.3
sha=756cf3d161c0c08dd50a389bf38bbcc40b57fb8f0a204d7bc7329b194b8f4508
dir=$(mktemp -d /var/tmp/vpngate-start.XXXXXXXXXX)
trap 'rm -f -- "$dir/vpngate.sh"; rmdir -- "$dir"' EXIT
printf '%s\n' '正在下载并校验 VPN Gate 日韩网关…'
curl -q --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 15 --max-time 120 \
  -o "$dir/vpngate.sh" "$url/vpngate.sh" || fail '下载失败。请检查到 GitHub 的连接，或手动上传部署包。'
printf '%s  %s\n' "$sha" "$dir/vpngate.sh" | sha256sum -c --status - || fail '脚本校验失败，已停止。'
if [[ "$*" == check ]]; then
  bash "$dir/vpngate.sh" check
else
  unset ACCEPT_LE_TOS ACCEPT_LOCAL_CA
  bash "$dir/vpngate.sh" "$@" <&3 3<&-
fi
}
