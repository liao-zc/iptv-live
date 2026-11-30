# IPTV 直播源

## 更新说明

本仓库 M3U 文件最近更新时间（北京时间）：**2026-11-30 18:18:47**。

`reports/latest.json` 会记录本次验证节点：每次更新开始时先探测大陆 self-hosted runner，在线时优先使用它（`mainland-self-hosted`），否则自动回退到 `github-hosted-overseas`（GitHub 托管 runner，海外节点）。自动更新每 24 小时运行一次；`update-local.ps1` 用于本机大陆网络手动更新，会先检查出口 IP，不是中国大陆会拒绝执行。

无效频道会暂时注释并继续复测；检测恢复后会自动重新启用。

### 验证节点切换

每次自动更新开始时，会临时触发 `runner-probe.yml` 到标签为 `self-hosted, Windows, X64, mainland` 的 runner；如果在约 40 秒内能开始或成功完成，就使用大陆 runner，否则取消探测并回退到 `ubuntu-latest`。不会再运行独立的高频心跳任务，只在更新时检查一次。

要启用大陆节点：

1. 注册标签为 `self-hosted, Windows, X64, mainland` 的 runner（当前本机注册名 `windows-shanghai-telecom`），并保持在线；
2. 安装 Git for Windows（提供 `bash` 和 `git`）、Python 3.10+、`ffmpeg`、`ffprobe`，并确保 runner 的 `.env` 中 `PATH` 能找到它们；
3. 下一次更新会优先在大陆 runner 上运行，`node` 记录为 `mainland-self-hosted`。

workflow 在 Windows runner 上使用 Git Bash 执行命令；代码通过 GitHub API 下载仓库快照，验证结果通过 `scripts/publish_api.py` 走 GitHub API 发布，不依赖 `git clone` 或 `git push`。如果 runner 离线，更新会多等待约 40 秒，然后自动回退，不会无限排队。当前本机 runner 以登录用户身份运行，并在登录时自动启动；如果要改成开机即运行的系统服务，需要用管理员权限安装服务。

### 本机手动更新（大陆网络）

适合没有大陆 runner、但本机在中国大陆的情况。确认未开启 VPN/代理后，在仓库根目录运行：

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
- `-RunCi`：提交后允许 GitHub Actions 触发（按心跳检测选择大陆或海外节点，可能覆盖本机刚生成的结果；仅在大陆 runner 在线且需要远端复验时建议使用）。
- `-Node mainland-shanghai`：指定 `reports/latest.json` 中记录的探测节点名称，默认 `mainland-local`。
- `-AllowNonMainland`：出口 IP 不是/无法确认中国大陆时仍继续（不推荐）。
- `-Python`、`-Ffprobe`、`-Ffmpeg`：手动指定工具路径；不指定时脚本会自动查找。

需要 Python 3.10+、ffmpeg、ffprobe、git。脚本会自动把 ffprobe/ffmpeg 所在目录加入当前会话的 PATH。

GitHub Actions 的手动入口（**Actions → Update IPTV playlist → Run workflow**）会按心跳检测自动选择大陆 self-hosted runner 或 `ubuntu-latest`。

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
| iptv-org 中国 | [打开订阅](https://raw.githubusercontent.com/iptv-org/iptv/master/streams/cn.m3u) | 2026-11-30 09:14:05 |
| iptv-org 台湾 | [打开订阅](https://raw.githubusercontent.com/iptv-org/iptv/master/streams/tw.m3u) | 2026-11-28 08:11:06 |
| YanG-1989/m3u | [打开订阅](https://raw.githubusercontent.com/YanG-1989/m3u/main/Gather.m3u) | 2026-09-18 18:28:52 |
| fanmingming/live（IPv6） | [打开订阅](https://raw.githubusercontent.com/fanmingming/live/main/tv/m3u/ipv6.m3u) | 2025-05-09 20:49:35 |

上表中的时间均为北京时间，按对应 M3U 文件的最近更新时间记录。