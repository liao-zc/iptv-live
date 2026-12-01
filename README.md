# IPTV 直播源

## 更新说明

本仓库 M3U 文件最近更新时间（北京时间）：**2026-12-01 17:23:54**。

`reports/latest.json` 会记录本次验证节点。当前已关闭本机 self-hosted runner 的直播源验证，所有自动更新统一使用 GitHub 托管 runner（`github-hosted-overseas`）。这样可以避免把本机 WiFi/代理出口的验证结果误认为大陆手机流量可播放的结果。自动更新每 24 小时运行一次；`update-local.ps1` 仅用于本机手动更新，但它同样走本机出口，不代表手机流量。

`IPTV_ALL.m3u` 会保留本轮收集到的全部候选源，但会排除“地方频道”和“成人频道”，包括这两类的注释候选。通常每个频道启用一个当前最优源；针对境外探测无法验证的大陆运营商地址，会额外保留最多两条 Xisohi 上海、江苏单播源。其余未选中、探测失败或速度较慢的源会以 `#DISABLED-EXTINF` / `#DISABLED-URL` 注释保留。完全相同的“频道 + URL”会在收集阶段去重；同一 URL 被不同频道引用时，各频道记录都会保留，只会在一个频道中启用。注释内容不会被播放器加载；下一轮会继续复测，恢复可用或速度更优时会自动重新启用。成人频道只保留在单独的 `IPTV_ADULT.m3u` 中。

M3U 条目按频道顺序排列，同一频道的启用源和注释候选连续放置；CCTV1、CCTV2 等相邻频道也按台号排列，方便逐频道维护。

### 验证节点

自动更新不再触发 `runner-probe.yml`，也不再使用本机 self-hosted runner 验证直播源；统一在 `ubuntu-latest` 上探测、生成并发布 M3U。`reports/latest.json` 的 `node` 固定为 `github-hosted-overseas`。

本机 runner 可以继续用于其他任务，但不再参与直播源 M3U 的校验。若需要针对手机流量生成专用列表，应使用上海移动网络出口单独验证，而不是使用本机 WiFi。

### 本机手动更新

用于本机手动更新。注意：脚本走本机当前出口；如果本机 WiFi 带代理/VPN，生成结果不代表手机流量。在仓库根目录运行：

```powershell
.\update-local.ps1
```

如果系统禁止运行 PowerShell 脚本，可改用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\update-local.ps1
```

脚本会先检查出口 IP；如果不是中国大陆（或无法确认），会直接终止，避免用海外节点验证。检查通过后，依次执行单元测试、同步 Guovin 候选源、探测并解码验证、生成 M3U、更新 README 时间戳，最后提交并推送。默认提交信息带 `[skip ci]`，避免 push 后立刻触发默认的海外节点任务，覆盖你刚生成的大陆验证结果。

常用参数：

- `-CheckOnly`：只检查 Python、ffmpeg、ffprobe 和出口 IP，不执行更新。
- `-NoPush`：只生成文件，不提交、不推送。
- `-RunCi`：提交后允许 GitHub Actions 触发（当前固定使用 `ubuntu-latest` 重新验证，可能覆盖本机刚生成的结果）。
- `-Node mainland-shanghai`：指定 `reports/latest.json` 中记录的探测节点名称，默认 `mainland-local`。
- `-AllowNonMainland`：出口 IP 不是/无法确认中国大陆时仍继续（不推荐）。
- `-Python`、`-Ffprobe`、`-Ffmpeg`：手动指定工具路径；不指定时脚本会自动查找。

需要 Python 3.10+、ffmpeg、ffprobe、git。脚本会自动把 ffprobe/ffmpeg 所在目录加入当前会话的 PATH。

GitHub Actions 的手动入口（**Actions → Update IPTV playlist → Run workflow**）固定使用 `ubuntu-latest` 验证。

## 使用说明

主订阅地址：

```text
https://raw.githubusercontent.com/liao-zc/iptv-live/main/IPTV_ALL.m3u
```

备用订阅地址（主地址访问困难时可尝试）：

```text
https://testingcf.jsdelivr.net/gh/liao-zc/iptv-live@main/IPTV_ALL.m3u
```

在播放器中添加远程 M3U 订阅并开启自动刷新。备用地址可能有缓存延迟。

其他直播源订阅入口：

| 来源 | 订阅地址 | 更新时间 |
| --- | --- | --- |
| Guovin/iptv-api | [打开订阅](https://guovin.github.io/iptv-api/result.m3u) | 2026-10-12 11:26:19 |
| Guovin/TV | [打开订阅](https://raw.githubusercontent.com/Guovin/TV/gd/output/result.m3u) | 2026-08-27 14:06:24 |
| hujingguang/ChinaIPTV | [打开订阅](https://raw.githubusercontent.com/hujingguang/ChinaIPTV/main/cnTV_AutoUpdate.m3u8) | 自动更新 |
| xisohi/CHINA-IPTV（单播） | [各省单播 TXT](https://github.com/xisohi/CHINA-IPTV/tree/main/Unicast)（本仓库抓取并转为 M3U） | 自动更新 |
| frankwuzp/iptv-cn（IPv4） | [全国通用](https://raw.githubusercontent.com/frankwuzp/iptv-cn/main/tv-ipv4-cn.m3u) · [中国移动](https://raw.githubusercontent.com/frankwuzp/iptv-cn/main/tv-ipv4-cmcc.m3u) | 自动更新 |
| Tzwcard/ChinaTelecom-GuangdongIPTV-RTP-List | [广东电信 RTP 组播 M3U](https://raw.githubusercontent.com/Tzwcard/ChinaTelecom-GuangdongIPTV-RTP-List/master/GuangdongIPTV_rtp.m3u8) | 仅广东电信 IPTV 网络 |
| iptv-org 中国 | [打开订阅](https://raw.githubusercontent.com/iptv-org/iptv/master/streams/cn.m3u) | 2026-11-30 09:14:05 |
| iptv-org 台湾 | [打开订阅](https://raw.githubusercontent.com/iptv-org/iptv/master/streams/tw.m3u) | 2026-11-28 08:11:06 |
| YanG-1989/m3u | [打开订阅](https://raw.githubusercontent.com/YanG-1989/m3u/main/Gather.m3u) | 2026-09-18 18:28:52 |
| fanmingming/live（IPv6） | [打开订阅](https://raw.githubusercontent.com/fanmingming/live/main/tv/m3u/ipv6.m3u) | 2025-05-09 20:49:35 |
| zzzzhy/CHINA-IPTV（单播候选） | [GitHub](https://raw.githubusercontent.com/zzzzzhy/CHINA-IPTV/dist/unicast.m3u) · [国内 CDN](https://cdn.jsdelivr.net/gh/zzzzzhy/CHINA-IPTV@dist/unicast.m3u) | 自动更新 |

自动更新会从 Xisohi README 发现上海、江苏单播列表，解析 TVBox TXT 并转为 M3U；其他省份地址不会导入。Tzwcard 的 RTP 组播 M3U 会作为注释候选汇总到 `IPTV_ALL.m3u`，播放需要匹配的广东电信 IPTV 网络，因此不会被 HTTP(S)/HLS 探测启用；该仓库的 RTSP JSON 地址不在 M3U 输入中。frankwuzp 链接虽在原始清单中重复出现，此处合并列出。其他单播源也可能受地区和运营商限制；GitHub 自动验证节点不能代表大陆手机流量。上表有标注更新时间的项目按对应 M3U 文件的最近更新时间记录。
