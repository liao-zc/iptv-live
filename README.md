# IPTV 直播源

<p align="center"><img src="assets/readme-cover.svg" alt="IPTV 直播源：精选频道、台标与节目单" width="100%"></p>

<p align="center">
  <img src="https://img.shields.io/badge/频道-CCTV%20%7C%20卫视%20%7C%20港澳台%20%7C%20国际-167d9a?style=for-the-badge" alt="频道范围">
  <img src="https://img.shields.io/badge/播放列表-M3U-2b9348?style=for-the-badge" alt="M3U 播放列表">
  <img src="https://img.shields.io/badge/节目单-EPG-f39c35?style=for-the-badge" alt="节目单">
</p>

[![Stars](https://img.shields.io/github/stars/liao-zc/iptv-live?style=flat-square)](https://github.com/liao-zc/iptv-live/stargazers)
[![更新状态](https://img.shields.io/github/actions/workflow/status/liao-zc/iptv-live/update-playlist-runner.yml?branch=main&style=flat-square&label=playlist%20更新)](https://github.com/liao-zc/iptv-live/actions/workflows/update-playlist-runner.yml)

## 订阅地址

**主订阅：** <https://raw.githubusercontent.com/liao-zc/iptv-live/main/IPTV_ALL.m3u>

**备用订阅：** <https://testingcf.jsdelivr.net/gh/liao-zc/iptv-live@main/IPTV_ALL.m3u>

复制订阅地址，粘贴到支持 M3U 的播放器中即可使用。VLC、PotPlayer、TiviMate 等播放器均可尝试。

## 每日自动更新

本仓库每天自动运行直播源采集、校验和播放列表更新任务。任务按北京时间每日约 **00:17** 触发；有变更时发布新的 M3U。

> 🕒 **当前 M3U 更新时间（北京时间）**<br>
> 本仓库 M3U 文件最近更新时间（北京时间）：**2026-12-29 08:53:06**。

## 频道与节目单

<p align="center"><img src="assets/channel-groups.svg" alt="央视频道、全国卫视、港澳台及国际频道分类" width="100%"></p>

- **频道范围：** CCTV、全国主要卫视、港澳台及国际主流频道；不收录地方频道。
- **频道信息：** 同一频道统一名称、频道 ID 和台标，可整理多个直播地址。
- **节目单（EPG）：** 已写入播放列表，提供多个节目单地址作为补充。
- **EPG 地址：** [fanmingming](https://live.fanmingming.cn/e.xml) · [112114](https://epg.112114.xyz/pp.xml.gz) · [Livednow](https://assets.livednow.com/epg.xml)

## 播放体验

直播源会定期采集和检测，按可用记录、历史表现、延迟及速度排序；检测视频画面并过滤确认的无信号、黑屏和循环占位源。播放列表中保留通过筛选的 HTTP(S) 地址。弱网环境可在播放器设置中适当增加网络缓存。

<p align="center"><img src="assets/update-flow.svg" alt="直播源从多源采集、频道校验、画面检测到更新播放列表的流程" width="100%"></p>

## 其他直播源订阅入口：

| 来源 | 订阅地址 | 文件更新时间（北京时间） |
| --- | --- | --- |
| hujingguang/ChinaIPTV | [M3U](https://raw.githubusercontent.com/hujingguang/ChinaIPTV/main/cnTV_AutoUpdate.m3u8) | 2026-12-29 08:07:53 |
| YueChan/Live | [M3U](https://raw.githubusercontent.com/YueChan/Live/refs/heads/main/GNTV.m3u) | 2026-12-22 20:28:41 |
| vbskycn/iptv（IPv4） | [M3U](https://live.zbds.top/tv/iptv4.m3u) · [备用](https://raw.githubusercontent.com/vbskycn/iptv/master/tv/iptv4.m3u) | 2026-12-29 06:06:25 |
| suxuang/myIPTV（IPv4） | [M3U](https://raw.githubusercontent.com/suxuang/myIPTV/main/ipv4.m3u) · [备用](https://cdn.jsdelivr.net/gh/suxuang/myIPTV@main/ipv4.m3u) | 2026-12-10 09:16:25 |
| Xisohi 上海单播（移动） | [TXT](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/mobile.txt) | 2026-12-24 15:48:03 |
| Xisohi 上海单播（电信） | [TXT](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/telecom.txt) | 2026-12-24 15:49:29 |
| Xisohi 上海单播（联通） | [TXT](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/unicom.txt) | 2026-12-24 15:52:59 |
| zzzzzhy/CHINA-IPTV（单播候选） | [M3U](https://raw.githubusercontent.com/zzzzzhy/CHINA-IPTV/dist/unicast.m3u) · [备用](https://cdn.jsdelivr.net/gh/zzzzzhy/CHINA-IPTV@dist/unicast.m3u) | 2026-12-29 03:11:01 |
| Guovin/TV | [M3U](https://raw.githubusercontent.com/Guovin/TV/gd/output/result.m3u) | 2026-08-27 14:06:24 |
| iptv-org 中国 | [M3U](https://raw.githubusercontent.com/iptv-org/iptv/master/streams/cn.m3u) | 2026-12-28 08:24:53 |
| Free-TV/IPTV | [M3U](https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8) | 2026-12-20 05:21:25 |
| iptv-org 港澳及国际精选频道 | [频道列表](https://github.com/iptv-org/iptv/tree/master/streams) | 2026-12-29 08:27:22 |
| YanG-1989/m3u | [M3U](https://raw.githubusercontent.com/YanG-1989/m3u/main/Gather.m3u) | 2026-09-18 18:28:52 |
| best-fan/iptv-sources | [M3U](https://raw.githubusercontent.com/best-fan/iptv-sources/main/cn_all.m3u8) | 2026-12-29 05:06:27 |

## 更新说明

频道和台标配置：[频道目录](config/channel_catalog.json) · EPG 覆盖情况：[报告](reports/epg-coverage.json) · 自动更新：[Actions](https://github.com/liao-zc/iptv-live/actions/workflows/update-playlist-runner.yml)

## 赞赏支持

如果这个项目对你有帮助，欢迎自愿赞赏，感谢支持项目持续维护。

<table>
  <tr>
    <td align="center"><strong>支付宝</strong><br><a href="assets/alipay-payment.jpg"><img src="assets/alipay-payment.jpg" alt="支付宝收款二维码，点击查看原图" width="320"></a></td>
    <td align="center"><strong>微信支付</strong><br><a href="assets/wechat-payment.jpg"><img src="assets/wechat-payment.jpg" alt="微信收款二维码，点击查看原图" width="320"></a></td>
  </tr>
</table>
