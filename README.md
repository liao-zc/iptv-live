# IPTV 直播源

主订阅：`https://raw.githubusercontent.com/liao-zc/iptv-live/main/IPTV_ALL.m3u`
备用订阅：`https://testingcf.jsdelivr.net/gh/liao-zc/iptv-live@main/IPTV_ALL.m3u`

本仓库 M3U 文件最近更新时间（北京时间）：**2026-12-25 17:30:29**。

频道范围：CCTV、全国主要卫视、港澳台和国际主流频道。频道目录在 `config/channel_catalog.json`；目录外的频道不会进入主播放列表。每个频道使用统一的 `tvg-id` 和单一台标；无可用台标时暂不发布该频道。收录所有通过筛查的不同 HTTP(S) 地址，并优先排列不同上游。

EPG：`https://live.fanmingming.cn/e.xml`、`https://epg.112114.xyz/pp.xml.gz`、`https://assets.livednow.com/epg.xml`。播放列表按历史成功率、延迟和实测速率排序，并包含 VLC 网络缓存提示；定时检查会探测 HLS 媒体、解码画面，并过滤确认的黑屏、无信号和带占位提示的循环画面。

每次更新会生成 `reports/epg-coverage.json`，列出有节目单和缺少节目单的频道。

## 其他直播源订阅入口：

| 来源 | 订阅地址 | 文件更新时间（北京时间） |
| --- | --- | --- |
| hujingguang/ChinaIPTV | [M3U](https://raw.githubusercontent.com/hujingguang/ChinaIPTV/main/cnTV_AutoUpdate.m3u8) | 2026-12-25 17:07:46 |
| YueChan/Live | [M3U](https://raw.githubusercontent.com/YueChan/Live/refs/heads/main/GNTV.m3u) | 2026-12-22 20:28:41 |
| vbskycn/iptv（IPv4） | [M3U](https://live.zbds.top/tv/iptv4.m3u) · [备用](https://raw.githubusercontent.com/vbskycn/iptv/master/tv/iptv4.m3u) | 2026-12-25 12:08:43 |
| suxuang/myIPTV（IPv4） | [M3U](https://raw.githubusercontent.com/suxuang/myIPTV/main/ipv4.m3u) · [备用](https://cdn.jsdelivr.net/gh/suxuang/myIPTV@main/ipv4.m3u) | 2026-12-10 09:16:25 |
| Xisohi 上海单播（移动） | [TXT](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/mobile.txt) | 2026-12-24 15:48:03 |
| Xisohi 上海单播（电信） | [TXT](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/telecom.txt) | 2026-12-24 15:49:29 |
| Xisohi 上海单播（联通） | [TXT](https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/Unicast/shanghai/unicom.txt) | 2026-12-24 15:52:59 |
| zzzzzhy/CHINA-IPTV（单播候选） | [M3U](https://raw.githubusercontent.com/zzzzzhy/CHINA-IPTV/dist/unicast.m3u) · [备用](https://cdn.jsdelivr.net/gh/zzzzzhy/CHINA-IPTV@dist/unicast.m3u) | 2026-12-25 01:19:48 |
| Guovin/TV | [M3U](https://raw.githubusercontent.com/Guovin/TV/gd/output/result.m3u) | 2026-08-27 14:06:24 |
| iptv-org 中国 | [M3U](https://raw.githubusercontent.com/iptv-org/iptv/master/streams/cn.m3u) | 2026-12-23 20:13:43 |
| Free-TV/IPTV | [M3U](https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8) | 2026-12-20 05:21:25 |
| iptv-org 港澳及国际精选频道 | [频道列表](https://github.com/iptv-org/iptv/tree/master/streams) | 2026-12-25 17:23:14 |
| YanG-1989/m3u | [M3U](https://raw.githubusercontent.com/YanG-1989/m3u/main/Gather.m3u) | 2026-09-18 18:28:52 |
| best-fan/iptv-sources | [M3U](https://raw.githubusercontent.com/best-fan/iptv-sources/main/cn_all.m3u8) | 2026-12-24 05:44:10 |
