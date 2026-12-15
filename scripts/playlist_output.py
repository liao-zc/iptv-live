"""Write the public and adult-only IPTV playlists from one probe result."""


def attr(value):
    return value.replace("&", "&amp;").replace('"', "&quot;")


def write_one(target, items, sort_key):
    epg_urls = "https://live.fanmingming.cn/e.xml,https://epg.112114.xyz/pp.xml.gz,https://assets.livednow.com/epg.xml"
    lines = [f'#EXTM3U x-tvg-url="{epg_urls}" url-tvg="{epg_urls}"']

    items = sorted(items, key=lambda item: (sort_key(item), item.source, item.url))
    used_urls = set()
    for item in items:
        marker = (item.url, tuple(sorted(item.headers.items())))
        if marker in used_urls:
            continue
        used_urls.add(marker)

        info = f'#EXTINF:-1 tvg-id="{attr(item.tvg_id or item.name)}" tvg-name="{attr(item.name)}"'
        if item.logo:
            info += f' tvg-logo="{attr(item.logo)}"'
        info += f' group-title="{attr(item.group)}",{item.name}'
        lines.extend(["#EXTVLCOPT:network-caching=5000", info])
        for key, value in item.headers.items():
            option = "http-user-agent" if key.casefold() == "user-agent" else "http-referrer"
            lines.append(f"#EXTVLCOPT:{option}={value}")
        lines.append(item.url)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(target)


def write_playlists(root, selected, sort_key):
    adult_group = "成人频道"
    public_excluded_groups = {adult_group, "地方频道", "其他频道"}
    adult_selected = [item for item in selected if item.group == adult_group]
    # Adult and local channel records belong outside the public playlist.
    public_selected = [item for item in selected if item.group not in public_excluded_groups]
    write_one(root / "IPTV_ALL.m3u", public_selected, sort_key)
    if adult_selected:
        write_one(root / "IPTV_ADULT.m3u", adult_selected, sort_key)
