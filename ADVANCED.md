# 进阶设置与日常维护

[返回安装教程](README.md)

已经能导入订阅的用户可以继续使用默认配置。下面的选项按需设置。除非另有说明，命令都在 VPS 上以 root 身份、在 `vpngate.sh` 所在目录运行。安装后可先执行 `cd /opt/vpngate-gw`。

- 首次安装前先确定 [端口](#端口怎么选) 和 [证书](#主机名和自动续签)。安装完成后重复运行不会更换它们。
- 日常使用可以查看 [客户端自动更新](#客户端自动更新)、[节点检测](#自维护行为) 和 [历史缓存](#历史缓存和恢复频率)。
- 需要监控或备用服务器时，按需开启 [故障通知](#可选故障通知) 或 [双 VPS 容灾](#可选双-vps-容灾)。
- 排查问题可直接查看 [日常运维](#日常运维) 和 [兼容性和开发](#兼容性和开发)。

## 快捷安装的其他用法

在 VPS 的 SSH 终端中使用。下面两条命令按需选一条。

```bash
# 只预检，不安装。需要已有 Python 3 和 iproute
curl -fsSL https://github.com/toddtuijk-maker/vpngate-maintained/releases/latest/download/install.sh | bash -s -- check

# 直接打开自定义向导。适合域名自签、端口受限或已知 80 被占用的情况
curl -fsSL https://github.com/toddtuijk-maker/vpngate-maintained/releases/latest/download/install.sh | bash -s -- custom
```

快捷命令会直接运行 GitHub 最新发布的 [启动脚本](install.sh)。它会在临时目录下载对应版本的 `vpngate.sh`，比对内置 SHA-256，成功后才运行安装文件。此校验依赖你对启动脚本的信任。如需先审阅或固定版本，请手动下载。脚本结束时会清理临时目录，安装成功后可从 `/opt/vpngate-gw` 管理。

新安装默认只问一次。输入 `c` 会重新进入自定义向导。若检测公网 IP 或端口时提前停止，可以直接用上面的自定义命令，或按下文指定公网 IP 和站点目录。系统缺少 Python 或 iproute 时，安装模式可能在端口预览前补齐基础依赖。

## 手动上传

1. 在电脑上从 [发布页](https://github.com/toddtuijk-maker/vpngate-maintained/releases) 下载 `VPNGate-deploy.zip` 并解压。
2. 用 FinalShell 等工具把同一包里的 `vpngate.sh` 和 `SHA256SUMS` 上传到服务器的空目录，保留 LF 换行。
3. 在终端进入这个目录，运行 `sha256sum -c SHA256SUMS`。校验成功并审阅脚本后，运行 `bash vpngate.sh` 快速安装，或用 `bash vpngate.sh custom` 自选域名、证书和端口。

## 让 AI 协助安装

将 [SKILL.md](skills/vpngate-maintained/SKILL.md) 发给能在目标 VPS 执行命令的助手即可。可选的 `npx skills add toddtuijk-maker/vpngate-maintained` 在运行助手的电脑上执行，需要 Node.js 和 npm，按工具提示选择助手和安装范围。安装技能后可说「用 vpngate-maintained 预检我指定的 VPS，确认后再安装」。

AI 使用 `VG_PLAN=preview` 预检，安装时传回同一标识。脚本内容、系统版本、地址、端口分配或证书方案发生变化时会中止。此标识用于核对计划，仍需单独确认安装和证书协议。已部署机器先检查现有状态。

## 端口怎么选

准备使用域名？先看 [主机名和自动续签](#主机名和自动续签)。如果已有网站占用 80，请看本节的 `VG_WEBROOT` 示例。

**能自行开放端口**时，使用自动模式并留空端口清单。脚本会先试下表的首选端口，冲突时换用其他空闲端口。请以屏幕上实际显示的号码为准。

**只能用指定端口**时，在「端口清单」填入允许的号码。例如 `8443,23001-23003` 在全部空闲时分配为订阅 8443、日韩自动 23001、日本 23002、韩国 23003。公信证书另需 TCP 80，不用把 80 填进清单。

**本机空闲不能证明外网能访问。** 检测只在本机尝试绑定端口，不会探测外部网络或替你猜云安全组。端口分配在首次安装时写入 `/opt/vpngate-gw/ports.json`，定时更新和再次运行不会重新选号。若使用 NAT，需要提供公网 IP 并按相同号码转发端口。

**公信模式需要公网 TCP 80 用于签发和续期。** 除 80 外，至少准备 2 个可用 TCP 端口，一个订阅端口（≥1024），一个日韩自动入口。想要日本和韩国各自独立入口，至少再提供 2 个端口。没有公网 80 时可以选用域名自签模式。若 80 已有网站，可设置 VG_WEBROOT 让 Certbot 把验证文件放入站点目录，前提是通过申请证书的 IP 或域名能访问该目录的 `.well-known/acme-challenge/` 路径。

| 用途 | 首选端口 | 说明 |
| --- | --- | --- |
| HTTPS 订阅 | 8443 | 三种客户端共用，按路径区分 |
| 日韩自动 | 443 | 可跨日韩切换 |
| 日本、韩国 | 2053、2054 | 限定对应国家 |
| 额外日本、韩国 | 21401–21407、21501–21507 | 有多少可用端口就分配多少，交替分给日韩 |
| 本机混合代理与 DNS | 7890、1053 | 不需要公网放行 |

没有指定清单时，冲突会依次改选 22000–31999 范围的空闲端口。手动模式可逐项输入，回车接受默认，非必选入口输入 0 跳过。手动指定的端口也会检查占用、重复、边界和允许清单。

### 常用示例

以下是互相独立的示例，任选一种。命令以 root 身份执行。只有检查命令不会部署服务。

```bash
# 只预览分配，需要 Python 3、iproute 和基础 GNU 工具
VG_PORTS=8443,23001-23003 bash vpngate.sh check auto

# 仅使用已放行的端口
VG_PORTS=8443,23001-23003 bash vpngate.sh install auto

# 每一个入口手动选择，额外入口可以跳过
bash vpngate.sh install manual

# 复用已有的 Web 站点，目录需要替换为实际路径
VG_WEBROOT=/var/www/html bash vpngate.sh install auto
```

NAT 环境使用 `bash vpngate.sh install auto 你的公网IPv4`。如果服务器有多个公网地址，请明确指定能够从外部访问的地址。安装脚本需要访问系统仓库、GitHub、PyPI、Let's Encrypt、VPN Gate、IP 信誉查询和 HTTPS 测试站点。应允许向志愿中继发起 TCP 连接。首次安装中断时，排除原因后重新运行原命令。已完成安装后，重复运行只查看现有状态，不进行自动升级或更换端口。

## 主机名和自动续签

| 安装选项 | 默认行为 | 入站要求 |
| --- | --- | --- |
| 回车使用公网 IPv4 | 自动申请短期公信 IP 证书 | TCP 80、订阅端口、代理端口 |
| 输入自有域名，证书选 1 | 自动申请 Let's Encrypt 域名证书 | 同上 |
| 输入自有域名，证书选 2 | 新建专用本地 CA，签发并轮换 90 天站点证书 | 不需要 80，仍需订阅及代理端口 |

首次安装输入域名时，只填主机名。先为专用子域名添加 A 记录，指向 VPS 的公网 IPv4。脚本要求该主机名只解析到这一个 IPv4，避免旧的 AAAA 记录、多个 A 记录或 CDN 代理让客户端连错机器。请关闭此记录的代理功能，使用纯 DNS 解析。域名将同时用于 HTTPS 订阅和 Shadowsocks 节点。

```bash
# 先验证 DNS 和可用端口。把 sub.example.com 换成自己的域名
VG_DOMAIN=sub.example.com bash vpngate.sh check auto

# 选择公信证书
VG_DOMAIN=sub.example.com bash vpngate.sh install auto

# 或者，在自己管理客户端信任的环境中选择本地 CA
VG_DOMAIN=sub.example.com VG_TLS=self bash vpngate.sh install auto
```

定时器每天检查两次。公信模式由 Certbot 处理续期，成功后重载订阅服务。自签模式在有效期剩余约 30 天时签发新站点证书，先校验域名、证书链和私钥匹配，再替换证书并重启订阅服务。根证书有效期 10 年，临近过期前需要人工轮换信任。不要为同一安装反复生成新根。

### 自签模式下如何信任证书

1. 在服务器运行 `bash vpngate.sh ca` 查看根证书指纹。通过自己信任的通道只复制 `/opt/vpngate-sub/self/root.crt`，核对指纹。不要复制或发送任何 .key 文件。
2. 只有在自己管理且信任此 CA 的设备上，才将其导入对应客户端或系统的受信任证书库。iPhone 手动安装证书描述文件后，还需按 [Apple 说明](https://support.apple.com/zh-cn/102390) 核对证书信任设置。部分客户端使用独立的证书库，可能不接受本地 CA。
3. 重新下载订阅验证。不能导入时优先采用公信证书，保持 TLS 校验开启。服务器端 verify 会指定本地 CA，不代表其他设备已经信任。初装之后本版保留已有主机和证书模式，不会自动迁移既有链接。

参考 [Let's Encrypt 的 HTTP-01 说明](https://letsencrypt.org/docs/challenge-types/) 和 [Certbot 续期文档](https://eff-certbot.readthedocs.io/en/stable/using.html#renewing-certificates)。

## 客户端自动更新

三条订阅链接共用一个令牌，任何一条泄露都可能暴露所有入口。请勿公开链接、二维码和运行数据。用手机或电脑从外网实际连接测试，v2rayN 可用 `Ctrl+R` 测真实延迟，`Ctrl+T` 测速。Clash 配置默认使用 MATCH 规则。

同一入口内的故障切换由 VPS 完成。客户端定时更新用于同步入口列表。不同版本的菜单位置会略有变化。

- **v2rayN**　进入「订阅分组 → 订阅分组设置」，编辑这条订阅，确认分组已启用，在「自动更新间隔（分钟）」填 60，保存。回到目标分组，执行一次「更新当前订阅（不通过代理）」。只有在客户端无法直接访问订阅时才选代理更新。保持程序运行，下一周期核对更新时间。[项目界面字段](https://github.com/2dust/v2rayN/blob/master/v2rayN/ServiceLib/Resx/ResUI.zh-Hans.resx)
- **Clash Verge Rev / Mihomo**　导入远程订阅后，右键该订阅卡片或打开更多菜单，进入「编辑信息」。勾选「允许自动更新」，按界面单位设置间隔，建议先用 2–6 小时。保存后手动更新一次，确认能看到 VPN Gate 分组。更新配置可能触发内核重新加载，不建议每几分钟刷新。其他使用 Mihomo 的客户端请在各自的远程配置页设置。[项目界面字段](https://github.com/clash-verge-rev/clash-verge-rev/blob/dev/src/locales/zh/profiles.json)
- **Shadowrocket 小火箭**　在首页以 Subscribe 添加并手动刷新一次。进入「设置 → 订阅」，开启「打开时更新」（Update On Open）。重新打开应用检查更新时间。此选项在打开应用时生效，iOS 锁屏期间不能保证固定周期刷新。[菜单参考](https://shdwhelp.com/zh-CN/blog/articles/subscription-refresh-and-failures.html)

更新失败时先保留已有分组。检查 URL 是否完整、系统时间和证书是否有效，再用不依赖故障节点的网络重试。

## 自维护行为

| 触发 | 处理 |
| --- | --- |
| 每组 24–40 秒，探测超时 5 秒 | Mihomo 主动检查。日本和韩国各有独立的 fallback 组，通常为一主两备，候选不足时至少需要一主一备。组内无 DIRECT。 |
| 上轮完成约 30–120 秒后 | 用真实 Shadowsocks 连接验证 HTTPS、出口 IP 和国家。最近最多 6 轮至少通过两次、通过率至少 65%、本轮通过且出口 IP 不重复才发布。 |
| 近 4 轮内至少两次失败或连续两轮重复 | 触发提前筛选。两次筛选启动至少间隔约 10 分钟。仍处于连续失败状态的入口会优先改用同国其他候选。 |
| 通常每 30 分钟 | 拉取 VPN Gate 名单，按近 12 次观测的成功情况、路径耗时等筛选。优先保留仍合格的主节点。某个国家的新候选不足时，尽可能保留它原来的池。 |
| 配置变更 | 先验证配置，再热加载并核对监听端口。监听异常时尝试恢复上次配置。配置相同则跳过加载。 |
| 进程异常退出或证书到期前 | systemd 按失败重启网关和订阅服务。每天两次检查是否需要续签，成功续签后重启订阅服务。 |
| 所有来源均不可用或健康数据超过 7 分钟 | 返回 HTTP 503，避免发布失效列表。 |

单个同国入口不会借用外国组。需要固定国家时请直接选择对应国家，**日韩自动允许跨国**。全部同国候选都失效时该入口可能暂时无法使用。正在传输的 TCP 连接无法迁移到其他出口，可能需要应用重连。上游志愿者、IP 地理识别、外部检测站点和整台 VPS 都可能影响结果。无法保证固定 IP、持续带宽或零中断。仅支持 TCP，公共中继请配合端到端加密应用使用。

## 历史缓存和恢复频率

历史记录按国家存放在服务器的私有状态目录。每国最多 24 条，保留 48 小时。候选需要至少 3 次观测、最近两次成功、近 12 次内成功比例至少 80%，还要通过最新的真实连接、出口国家和 IP 检查。官方列表获取失败或节点暂时缺失时，缓存只提供候选。缓存命中不会推迟到期时间，也不能绕过重测。失效或过期的候选不会直接发布。

调度器约每 30 秒判断是否需要启动本轮实测。全部健康时目标间隔 120 秒，少量缺失或重复时 60 秒，反复故障或大量缺失时 30 秒。实际间隔另含探测耗时和调度等待。近 4 轮失败至少两次或连续两轮重复的入口会请求提前筛选，两次筛选至少相隔约 10 分钟。若公开中继、测试站或官方接口发生大面积故障，可用数量会下降。

## 可选故障通知

默认关闭。运行 `bash vpngate.sh notify`，在终端隐藏输入管理员控制的公网 HTTPS Webhook 地址及数量阈值，确认启用。接收端需接受 JSON POST 并返回 2xx。旧版如果缺少通知服务文件，单独下载新脚本无法启用该功能。

- 默认低于 5 个可用入口连续两轮时通知。精简端口部署请按实际容量调整。全部不可用或本机检测记录过期时不等两轮。
- 同类告警最多每小时提醒一次，恢复会单独通知。投递失败约 2 分钟后可重试。消息只含 event、available、threshold、time 四个字段。事件值分别为 low、stale 和 recovered。不会发送节点密码、订阅令牌或出口 IP。
- 用 `bash vpngate.sh notify off` 关闭。检查日志可运行 `journalctl -u vpngate-notify -n 20 --no-pager`。单机断电后本机无法通知，要求覆盖整机故障时请配合独立监控。

## 可选双 VPS 容灾

默认关闭。主服务器的订阅用户也会获得备用服务器的节点凭据。请确保两台服务器由同一管理员维护，且面向同一批用户。请使用不同公网 IP，建议不同可用区，均使用受公信机构信任的 HTTPS 订阅，两台机器的端口号可以相同。

1. 在 A 和 B 上分别独立部署本版，均运行 `bash vpngate.sh verify`，从外网分别测试。两边各自运行筛选和证书续期。
2. 在 A 上执行 `bash vpngate.sh peer`，隐藏输入 B 的 v2ray 订阅地址，校验后确认。需要双向入口时，在 B 上输入 A 的地址重复一次。两台机器只读取对方本机的条目，避免重复嵌套。每 120 秒刷新，过期 7 分钟后不再发布失去更新的备用条目。检测订阅可达不代表替你验证了 B 的所有公网代理端口。
3. 趁两台均在线时先刷新客户端，确认有「备用」条目。保留第二台的独立订阅地址。若 A 宕机，A 自身的 URL 也会失效，已缓存的 B 节点仍可使用，更新时可改用 B 的独立订阅。
4. **Clash / Mihomo** 在 VPN Gate 组选择「双机 日本」「双机 韩国」或「双机 日韩自动」。组内按健康状态切换，地区组仍受国家限制。直接选择某个具体节点时不具备跨机切换。**v2rayN 和小火箭** 的普通 SS 订阅会列出备用节点，需手动选择或在客户端另设故障转移组。普通 SS 链接本身无法保证整机级自动切换。
5. `bash vpngate.sh peer off` 停止本机合并并清除本机对端 URL。若双向设置，请在两边分别关闭。已有客户端可能缓存口令，禁用不能撤销已发出的凭据。

## 日常运维

看到 HTTP 503 时，先保留客户端中的旧列表。检查可用入口数以及最近一次检测时间，确认网关服务和检测定时器都在运行。服务恢复后再更新订阅。

```bash
cd /opt/vpngate-gw
bash vpngate.sh status
bash vpngate.sh verify
systemctl list-timers 'vpngate-*'
journalctl -u vpngate-harvest -u vpngate-check -u vpngate-cert -n 30 --no-pager
```

- status 显示服务、端口和近期健康数量。verify 在本机验证 TLS 证书、订阅内容可解析、三份端口列表一致。
- `bash vpngate.sh refresh` 立即重新筛选并复核，避免频繁执行。若筛选失败，先检查外部网络、日志及两国是否都有足够候选。
- 需要临时屏蔽某些端口时，向 `/opt/vpngate-sub/excluded` 写入以空格分隔的实际代理端口，重启 `vpngate-sub.service`。这只影响新订阅的列表，客户端已有的口令仍然有效。
- 录像结束后再查看 links 和原始日志。不要公开 `/var/lib/vpngate-gw`、`/opt/vpngate-sub` 或证书目录。
- 依赖使用固定的 Mihomo v1.19.35 和 Certbot 5.11.0。自动维护覆盖节点、服务和证书，不自动替换二进制版本。发布新版本前请复核两个架构的下载地址和 SHA-256、证书客户端兼容性与上游 API。请遵守各服务的使用条款，默认 IP 信誉查询使用 ip-api 免费 HTTP 接口，实际出口国家另经 HTTPS 核验。

## 兼容性和开发

安装脚本需要 systemd，提供 x86_64 和 ARM64 分支。可识别 Debian 12/13、Ubuntu 22.04/24.04/26.04、Rocky Linux、AlmaLinux、CentOS、RHEL 和 Oracle Linux 的 9/10 系列，以及 Fedora 40–49 的版本号。版本识别通过后仍需确认系统仓库和依赖可用。测试分级见 [验证记录](TESTING.md)。不支持 Alpine、OpenRC、32 位、纯 IPv6 或没有 systemd 的普通应用容器。未在所有云厂商的安全策略或 SELinux 环境中实装。

```bash
python3 -B tests/sanity.py
python3 -B tests/subscriptions.py
python3 -B tests/resilience.py
python3 build.py
bash -n vpngate.sh
sha256sum -c SHA256SUMS
```

源码目录包含生成模板、服务单元与测试。单文件部署只需 vpngate.sh，上传后可在空目录用 `bash vpngate.sh extract` 检查内嵌运行源码。不同版本的 gzip 可能生成不同的压缩结果，请使用同一次构建的 SHA256SUMS。
