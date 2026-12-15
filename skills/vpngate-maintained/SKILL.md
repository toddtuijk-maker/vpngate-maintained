---
name: vpngate-maintained
description: 在用户指定并授权管理的 Linux VPS 上预检、安装或核验 toddtuijk-maker/vpngate-maintained 日韩网关。适用于自动端口、域名证书及 v2rayN、Clash、小火箭订阅。仅安装技能不会部署服务。
---

# 安装 VPN Gate 日韩网关

## 确认目标

只在用户指定的 VPS 上操作。优先使用已有 SSH 会话或已配置的主机别名。没有可用连接时请用户先建立连接，不索取密码、私钥或订阅令牌。不要在运行 AI 的电脑上误装。

在目标机上核对主机、管理员权限、systemd、系统版本、公网 IPv4 和剩余空间。若已有 `/opt/vpngate-gw/vpngate.sh`，先核实来源，使用下方验收命令检查已有部署。遇到未完成的安装、其他项目的同名文件或冲突服务时先说明情况，不覆盖、不自动重装。

## 预检

以 root 身份在目标 VPS 上运行以下命令，保留临时目录路径。下载或校验失败就停止，禁止运行校验失败的文件。预检需要 Python 3、iproute 和基础 GNU 工具。若缺少依赖，先说明需要安装哪些包。

```bash
url=https://github.com/toddtuijk-maker/vpngate-maintained/releases/download/v2026.12.15.3
sha=756cf3d161c0c08dd50a389bf38bbcc40b57fb8f0a204d7bc7329b194b8f4508
dir=$(mktemp -d /var/tmp/vpngate-ai.XXXXXXXXXX) &&
cd "$dir" && pwd &&
curl -qfsSL --proto '=https' --proto-redir '=https' --retry 3 -o vpngate.sh "$url/vpngate.sh" &&
echo "$sha  vpngate.sh" | sha256sum -c - &&
VG_PLAN=preview bash vpngate.sh check auto
```

默认公网 IPv4、自动端口和公信证书。若只允许部分端口，在预检和安装两次命令中都指定同一个 `VG_PORTS` 清单。已有网站占用 80 时不要停站。域名、自签、复用站点或 NAT 场景，按[同版进阶指南](https://github.com/toddtuijk-maker/vpngate-maintained/blob/v2026.12.15.3/ADVANCED.md)选参数。只要求预检时到此为止。

## 确认后安装

向用户列出目标主机、实际公网 TCP 端口和证书方式。告知安装会下载依赖、创建服务并启用定时任务。公信证书需保留公网 TCP 80 并同意 [Let's Encrypt 订户协议](https://letsencrypt.org/repository/)。请用户确认端口已放行、同意协议并授权安装。保留 SSH 规则，不对外开放标为仅本机的端口。未经授权不改防火墙或云安全组。

记下预检输出的 `VG_PLAN=` 后面 64 位标识。它绑定本版脚本、系统版本、地址、证书方式和实际端口。没有标识或预检未通过时停止。只要求预检时不要安装。

用户明确确认后，在同一台 VPS 的同一临时目录再次校验脚本，把 `plan` 设为刚才的标识。下例适用于用户已明确同意协议的默认公信证书方案，可在非交互 SSH 中运行。若换了终端，重新设置上面的 `sha`。保留预检时指定的端口、域名等参数。

```bash
echo "$sha  vpngate.sh" | sha256sum -c - &&
VG_PLAN="${plan:?需要预检标识}" ACCEPT_LE_TOS=yes bash vpngate.sh install auto
```

仅对本次命令传入同意选项，不要写入配置文件。若方案变化则重新预检，说明差异并再次确认，不要移除 `VG_PLAN` 强行安装。选择自签模式时，须先确认用户愿意在设备上信任本地根证书，再将示例中的 `ACCEPT_LE_TOS=yes` 替换为 `ACCEPT_LOCAL_CA=yes`，不能关闭 TLS 校验。

## 验收

```bash
bash /opt/vpngate-gw/vpngate.sh status
bash /opt/vpngate-gw/vpngate.sh verify
```

报告服务状态、实际可用入口数和三种订阅检查结果。区分本机检查和外网实测，失败时只摘录脱敏错误，不反复申请证书。提示用户停止录屏后自行在私密终端执行 `bash /opt/vpngate-gw/vpngate.sh links`，按客户端名称导入。不要将链接、密钥、原始日志贴到聊天或公开仓库。
