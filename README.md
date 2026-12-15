# VPN Gate 日韩网关 · 增强版

一台 Linux VPS，给 v2rayN、Clash 和小火箭提供**最多 17 个日韩入口**。网关逐个实测，过滤失效线路和重复的出口 IP。

选了「日本 JP 01」后，线路断了怎么办？网关会尝试换到另一条日本线路。**入口名称不变，无需重新导入订阅。** 出口 IP 可能变化，断开的连接需要重连。

由 [零号协议](https://www.youtube.com/@linghaoxieyi) 基于 [erick-hj010/vpngate-auto-sub](https://github.com/erick-hj010/vpngate-auto-sub) 二次开发。[查看本版改进](#和原项目相比改了什么) · [查看实测记录](TESTING.md#增强版验证)

## 安装方式二选一

- **安装条件**　Linux（x86_64 或 ARM64）、systemd、root 权限、公网 IPv4，`/opt` 所在分区至少空余 300 MiB。默认无需域名，公信证书需开放 TCP 80。
- **低配试用**　建议从 1 核、1 GB 内存起步。测试进程限用 512 MiB 时通过了预检和本机连通测试，未验证 512 MiB 整机长期运行。
- **推荐配置**　1 核、2 GB 内存、至少 1 GB 可用空间，给节点筛选和系统更新留出余量。选机可参考 [VPS 优惠雷达](https://vps.linghaolab.com/)。

**已部署运行**　Debian 13（x86_64，推荐）。<br>
**容器预检**　Debian 12、Ubuntu 22.04 / 24.04 / 26.04、Rocky Linux 9、AlmaLinux 9、Fedora 43。其他发行版与 ARM64 见[兼容性记录](TESTING.md#兼容性范围)。

### 方式一　自己装，复制一条命令

用 FinalShell 等工具以 `root` 登录 VPS。确认信任本项目后，在 SSH 终端运行这条命令（需要 `curl`）。

```bash
curl -fsSL https://github.com/toddtuijk-maker/vpngate-maintained/releases/latest/download/install.sh | bash
```

脚本会下载并校验安装文件，自动识别 IP、选择空闲端口。**默认只需确认一次。**

1. 在云安全组和系统防火墙放行列出的「公网 TCP 端口」。保留 SSH 规则，不开放「仅本机使用」的端口。脚本不会修改防火墙。
2. 核对 IP 和端口，阅读并同意 [Let’s Encrypt 协议](https://letsencrypt.org/repository/) 后输入 `y` 并回车。需要域名或指定端口就输入 `c`，直接回车取消。

[已有网站或 80 被占用](ADVANCED.md#端口怎么选) · [手动上传安装包](ADVANCED.md#手动上传)

### 方式二　让 AI 装，复制一句话

让能操作目标 VPS 的 AI 助手执行下面这句话。无需先安装技能，也不要把密码或私钥发到聊天里。

> 请按 https://github.com/toddtuijk-maker/vpngate-maintained/blob/main/skills/vpngate-maintained/SKILL.md 的步骤，在我指定的 VPS 上安装日韩网关。先预检并列出要放行的端口，等我确认后安装，再检查三种订阅。不要在聊天里显示私密链接。

经常使用时，也可以在运行 AI 的电脑上用 `npx` 添加[这项技能](skills/vpngate-maintained/SKILL.md)，再让助手部署。此命令只添加技能。

```bash
npx skills add toddtuijk-maker/vpngate-maintained
```

## 导入订阅

**先停止录屏和屏幕共享。** 运行下面的命令，只复制自己客户端名称下的完整链接。链接含访问凭据，请勿分享。

```bash
bash /opt/vpngate-gw/vpngate.sh links
```

| 客户端 | 导入方法 |
| --- | --- |
| v2rayN | 「订阅分组 → 订阅分组设置」中添加分组，粘贴地址并保存，更新当前订阅。 |
| Clash Verge Rev / Mihomo | 在「订阅」粘贴地址，导入并启用配置，再到 VPN Gate 组选择入口。 |
| Shadowrocket（小火箭） | 首页点「+」，类型选 Subscribe，粘贴到 URL，保存并更新。 |

先选 **日韩自动**，开启代理试着打开网页。只想用一个国家就选 **日本 JP** 或 **韩国 KR**。网关切换备用无需刷新，新增或下线的入口可通过[客户端自动更新](ADVANCED.md#客户端自动更新)同步。

## 和原项目相比改了什么

[原项目的 Linux 网关](https://github.com/erick-hj010/vpngate-auto-sub/blob/f030e459ca263a90eaf7a7e1e6778c79a80c4473/SKILL.md) 已能筛选、测速和更换失效节点，默认提供 3 个入口。本版**单台最多提供 17 个入口**（日本 8、韩国 8、日韩自动 1）。端口或合格线路不足时，列表会更短。

### 日常使用

| 遇到的情况 | 网关怎么处理 |
| --- | --- |
| 想固定出口国家 | 原版固定入口绑定一个节点。本版为每个地区入口预留 **1–2 条同国备用**。同国全断时暂停，只有「日韩自动」允许跨国。 |
| 测延迟常出现 `-1` | 通过每个入口访问 HTTPS 网站，核对出口国家并去重。只有本轮测通且[近期成功率达标](ADVANCED.md#自维护行为)的入口才会发布。 |
| 线路反复掉线 | [检测目标间隔](ADVANCED.md#历史缓存和恢复频率)从正常的 120 秒缩短到 60 或 30 秒，反复失败时提前筛选。 |
| 上游名单下载失败 | 每国最多缓存 24 条稳定候选，保留 **48 小时**。旧线路重新测通后才能启用。 |
| 手机和电脑用不同软件 | 三种订阅共用同一份可用列表，按客户端复制即可，无需第三方转换。 |

### 安装和长期维护

| 遇到的情况 | 这版能帮你做什么 |
| --- | --- |
| 可用端口有限 | 自动避开占用，也可[限定范围或逐个指定](ADVANCED.md#端口怎么选)。AI 安装时若端口与预检不符，脚本会停止。 |
| 没有域名 | 公网 IP 就能用 HTTPS 订阅。也支持[域名和自签证书](ADVANCED.md#主机名和自动续签)，站点证书自动续签。 |
| 担心更新中断服务 | 配置不变就跳过重载。更新后逐个检查端口，异常时尝试恢复上一版配置。 |
| 没时间每天检查 | 可开启[故障通知](ADVANCED.md#可选故障通知)。入口过少、全部失效或检测过期时提醒，恢复后再通知。 |
| 整台 VPS 离线 | 提前[同步备用 VPS](ADVANCED.md#可选双-vps-容灾) 后，Clash 双机组可自动切换，v2rayN 和小火箭普通订阅需手动选备用。 |

**实测记录**　2026 年 12 月 15 日，v2rayN 内核连续三轮测通 **16/17、17/17、17/17**。[查看测试条件](TESTING.md#增强版验证) · [查看同国切换演练](TESTING.md#早期版本实际运行与故障演练)

## 连不上怎么办？

订阅下载失败先查 HTTPS 订阅端口。列表能更新但全部超时，查代理端口。个别入口显示 `-1`，先换一条，稍后更新再测。

```bash
bash /opt/vpngate-gw/vpngate.sh status
bash /opt/vpngate-gw/vpngate.sh verify
```

第一条查看可用数量，第二条检查三种订阅。网关只支持 Shadowsocks TCP。中继由志愿者提供，实际数量和速度会变化，请使用 HTTPS 等加密服务。

[进阶指南](ADVANCED.md) · [测试记录](TESTING.md) · [所有版本](https://github.com/toddtuijk-maker/vpngate-maintained/releases)

---

感谢原项目作者 erick-hj010 和 VPN Gate 志愿者。本版保留原作者的版权声明与 [MIT 许可证](LICENSE)。
