# IPTV 直播源

## 更新说明

本仓库 M3U 文件最近更新时间（北京时间）：**2026-12-04 15:51:18**。

`reports/latest.json` 会记录本次验证节点。当前已关闭本机 self-hosted runner 的直播源验证，所有自动更新统一使用 GitHub 托管 runner（`github-hosted-overseas`）。这样可以避免把本机 WiFi/代理出口的验证结果误认为大陆手机流量可播放的结果。自动更新每 24 小时运行一次；`update-local.ps1` 仅用于本机手动更新，但它同样走本机出口，不代表手机流量。

`IPTV_ALL.m3u` 会保留本轮收集到的候选源，但排除“地方频道”、“成人频道”和“其他频道”，包括这些分组的注释候选。每个频道最多启用两条通过 HTTP 清单和媒体分片探测的源，并优先选择不同上游。FFmpeg 会用两档探测参数检查视频流，并在临时网络错误时重连；至少解出一帧即可通过解码检查。FFmpeg 解码结果用于选优，单独的解码失败不会否定播放器可能支持的源；具体失败阶段会记录在 `reports/latest.json` 的 `video_probe_status` 字段。其他未选中、探测失败或速度较慢的源会以 `#DISABLED-EXTINF` / `#DISABLED-URL` 注释保留。完全相同的“频道 + URL”会在收集阶段去重；同一 URL 被不同频道引用时，各频道记录都会保留，只会在一个频道中启用。注释内容不会被播放器加载；下一轮会继续复测。成人频道只保留在单独的 `IPTV_ADULT.m3u` 中。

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

| 来源 | 订阅地址 | 文件更新时间（北京时间） |
| --- | --- | --- |
| hujingguang/ChinaIPTV | [https://raw.githubusercontent.com/hujingguang/ChinaIPTV/main/cnTV_AutoUpdate.m3u8](https://raw.githubusercontent.com/hujingguang/ChinaIPTV/main/cnTV_AutoUpdate.m3u8) | 2026-12-04 15:07:53 |
| vbskycn/iptv（IPv4） | [https://live.zbds.top/tv/iptv4.m3u](https://live.zbds.top/tv/iptv4.m3u) · [https://raw.githubusercontent.com/vbskycn/iptv/master/tv/iptv4.m3u](https://raw.githubusercontent.com/vbskycn/iptv/master/tv/iptv4.m3u) | 2026-12-04 12:13:29 |
| zwc456baby/iptv_alive | [https://raw.githubusercontent.com/zwc456baby/iptv_alive/master/live.m3u](https://raw.githubusercontent.com/zwc456baby/iptv_alive/master/live.m3u) | 2026-12-04 04:41:44 |
| suxuang/myIPTV（IPv4） | [https://raw.githubusercontent.com/suxuang/myIPTV/main/ipv4.m3u](https://raw.githubusercontent.com/suxuang/myIPTV/main/ipv4.m3u) · [https://cdn.jsdelivr.net/gh/suxuang/myIPTV@main/ipv4.m3u](https://cdn.jsdelivr.net/gh/suxuang/myIPTV@main/ipv4.m3u) | 2026-11-25 01:19:15 |
| suxuang/myIPTV（移动 IPTV） | [https://raw.githubusercontent.com/suxuang/myIPTV/main/%E7%A7%BB%E5%8A%A8IPTV.m3u](https://raw.githubusercontent.com/suxuang/myIPTV/main/%E7%A7%BB%E5%8A%A8IPTV.m3u) | 2025-08-08 10:02:16 |
| suxuang/myIPTV（APTV 手机专享） | [https://raw.githubusercontent.com/suxuang/myIPTV/main/APTV%E6%89%8B%E6%9C%BA%E4%B8%93%E4%BA%AB.m3u](https://raw.githubusercontent.com/suxuang/myIPTV/main/APTV%E6%89%8B%E6%9C%BA%E4%B8%93%E4%BA%AB.m3u) | 2026-08-18 14:52:10 |
| frankwuzp/iptv-cn（境内通用 IPv4） | [https://raw.githubusercontent.com/frankwuzp/iptv-cn/main/tv-ipv4-cn.m3u](https://raw.githubusercontent.com/frankwuzp/iptv-cn/main/tv-ipv4-cn.m3u) | 2021-12-16 23:20:55 |
| frankwuzp/iptv-cn（中国移动 IPv4） | [https://raw.githubusercontent.com/frankwuzp/iptv-cn/main/tv-ipv4-cmcc.m3u](https://raw.githubusercontent.com/frankwuzp/iptv-cn/main/tv-ipv4-cmcc.m3u) | 2021-11-26 23:00:52 |
| Xisohi 上海单播（移动） | [https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/mobile.txt](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/mobile.txt) | 2026-07-27 17:22:28 |
| Xisohi 上海单播（电信） | [https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/telecom.txt](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/telecom.txt) | 2026-08-17 10:43:27 |
| Xisohi 上海单播（联通） | [https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/unicom.txt](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/unicom.txt) | 2026-09-28 09:02:12 |
| Xisohi 江苏单播（移动） | [https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/jiangsu/mobile.txt](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/jiangsu/mobile.txt) | 2026-08-06 14:56:02 |
| Xisohi 江苏单播（电信） | [https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/jiangsu/telecom.txt](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/jiangsu/telecom.txt) | 2025-05-30 22:19:46 |
| Xisohi 江苏单播（联通） | [https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/jiangsu/unicom.txt](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/jiangsu/unicom.txt) | 2026-11-25 17:38:09 |
| zzzzzhy/CHINA-IPTV（单播候选） | [https://raw.githubusercontent.com/zzzzzhy/CHINA-IPTV/dist/unicast.m3u](https://raw.githubusercontent.com/zzzzzhy/CHINA-IPTV/dist/unicast.m3u) · [https://cdn.jsdelivr.net/gh/zzzzzhy/CHINA-IPTV@dist/unicast.m3u](https://cdn.jsdelivr.net/gh/zzzzzhy/CHINA-IPTV@dist/unicast.m3u) | 2026-12-03 15:40:56 |
| Guovin/iptv-api | [https://guovin.github.io/iptv-api/result.m3u](https://guovin.github.io/iptv-api/result.m3u) | 2026-10-12 11:26:19 |
| Guovin/TV | [https://raw.githubusercontent.com/Guovin/TV/gd/output/result.m3u](https://raw.githubusercontent.com/Guovin/TV/gd/output/result.m3u) | 2026-08-27 14:06:24 |
| iptv-org 中国 | [https://raw.githubusercontent.com/iptv-org/iptv/master/streams/cn.m3u](https://raw.githubusercontent.com/iptv-org/iptv/master/streams/cn.m3u) | 2026-12-04 08:14:10 |
| iptv-org 台湾 | [https://raw.githubusercontent.com/iptv-org/iptv/master/streams/tw.m3u](https://raw.githubusercontent.com/iptv-org/iptv/master/streams/tw.m3u) | 2026-12-02 14:04:01 |
| YanG-1989/m3u | [https://raw.githubusercontent.com/YanG-1989/m3u/main/Gather.m3u](https://raw.githubusercontent.com/YanG-1989/m3u/main/Gather.m3u) | 2026-09-18 18:28:52 |
| fanmingming/live（IPv6） | [https://raw.githubusercontent.com/fanmingming/live/main/tv/m3u/ipv6.m3u](https://raw.githubusercontent.com/fanmingming/live/main/tv/m3u/ipv6.m3u) | 2025-05-09 20:49:35 |

自动更新会从 Xisohi README 发现上海、江苏单播列表，解析 TVBox TXT 并转为 M3U；其他省份地址不会导入。Tzwcard 仓库提供的是 RTP 组播地址，需匹配的广东电信 IPTV 网络和支持组播的播放器；此类地址不作为通用 HTTP(S) M3U 候选，因此不导入 `IPTV_ALL.m3u`。该仓库的 RTSP JSON 地址同样不导入。其他单播源也可能受地区和运营商限制；GitHub 自动验证节点不能代表大陆手机流量。表格的更新时间按每个上游文件的最近一次 GitHub 提交时间计算，统一显示为北京时间。
