# VPN Gate 日韩网关

在自己的 Linux VPS 上安装一次，用 v2rayN、Clash 或小火箭订阅日韩线路。网关会定期检测、筛选线路，掉线时尝试切换备用。

基于 [erick-hj010/vpngate-auto-sub](https://github.com/erick-hj010/vpngate-auto-sub) 二次开发。[查看本版改进](#和原项目相比改了什么)

## 安装前准备

- 一台有公网 IPv4、运行 systemd 的 Linux VPS。推荐 Debian 13、2 GB 内存、1 GB 可用空间。选机可参考 [VPS 优惠雷达](https://vps.linghaolab.com/)。
- 用 FinalShell 等工具以 `root` 登录 VPS。默认无需域名，需开放 TCP 80 用于证书签发和续期。[已有网站或想用域名？](ADVANCED.md#端口怎么选)

## 1. 下载脚本

把下面整段复制到 VPS 终端运行。需要 `curl` 和 `sha256sum`。

```bash
repo=https://github.com/toddtuijk-maker/vpngate-maintained
url="$repo/releases/download/v2026.12.15.1"
sha=3ba52198b5e61ff4d8079f4724d3793cdbcdddf72da4e1ce228c1a634c538069
dir=$(mktemp -d) && cd "$dir" &&
curl -fL --retry 3 -o vpngate.sh "$url/vpngate.sh" &&
echo "$sha  vpngate.sh" | sha256sum -c -
```

看到 `vpngate.sh: OK` 或「成功」再继续。也可[下载部署包](https://github.com/toddtuijk-maker/vpngate-maintained/releases/download/v2026.12.15.1/VPNGate-deploy.zip)，[手动上传并校验](ADVANCED.md#手动上传)。

## 2. 跟着提示安装

确认脚本内容后，在同一个终端运行下面的命令。

```bash
bash vpngate.sh
```

| 提示 | 怎么选 |
| --- | --- |
| 订阅地址 | 确认公网 IP 正确后回车。也可输入已解析到本机的域名。 |
| 端口模式 | 回车自动避开占用。想逐个指定就输入 `2`。 |
| 端口清单 | 能自行开放端口就回车。只允许部分端口时，填写实际清单，如 `8443,23001-23003`。 |

**先别急着按确认。** 在云服务商的安全组和系统防火墙中，放行屏幕上「公网 TCP 端口」列出的号码。保留 SSH 规则，不要开放「仅本机使用」的端口。脚本不会替你修改防火墙。

阅读并同意 [Let’s Encrypt 协议](https://letsencrypt.org/repository/) 后输入 `y` 并回车。首次筛选需要几分钟，看到「安装完成」后继续。

## 3. 导入订阅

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

原项目已有日韩筛选、测速和自动换班。下面只比较 [Linux 网关方案](https://github.com/erick-hj010/vpngate-auto-sub/blob/f030e459ca263a90eaf7a7e1e6778c79a80c4473/SKILL.md)。

| 改进 | 使用时有什么不同 |
| --- | --- |
| 安装和端口 | 一个脚本装好依赖和定时任务。端口可自动选、限定范围或逐个填。 |
| 更多入口 | 从默认 3 个扩展到单台最多 17 个。日本、韩国各 8 个，另有 1 个日韩自动。 |
| 同国切换 | 原先固定入口绑定一个节点。现在日本只换日本，韩国只换韩国。IP 可能变，同国线路全断时暂停。 |
| 检测和恢复 | 实测网页访问，核对出口、去掉重复 IP。故障时加快检查，名单获取失败时重测近 48 小时的稳定候选。 |
| 订阅和证书 | 直接生成三种客户端链接。默认用 IP，也可用域名，自动续签站点证书。 |
| 故障提醒和备用机 | 可选入口不足提醒和第二台 VPS。Clash 双机组可自动切换，普通订阅需手动选备用。 |

## 连不上怎么办？

订阅下载失败先查 HTTPS 订阅端口。列表能更新但全部超时，查代理端口。个别入口显示 `-1`，先换一条，稍后更新再测。

```bash
bash /opt/vpngate-gw/vpngate.sh status
bash /opt/vpngate-gw/vpngate.sh verify
```

第一条查看可用数量，第二条检查三种订阅。网关只支持 Shadowsocks TCP。中继由志愿者提供，实际数量和速度会变化，请使用 HTTPS 等加密服务。

[进阶指南](ADVANCED.md) · [测试记录](TESTING.md) · [所有版本](https://github.com/toddtuijk-maker/vpngate-maintained/releases)

---

感谢原项目作者 erick-hj010 和 VPN Gate 志愿者。零号协议（`@linghaoxieyi`）在此基础上继续开发，保留原作者的版权声明与 [MIT 许可证](LICENSE)。
