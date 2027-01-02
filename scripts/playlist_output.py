"""Write the public and adult-only IPTV playlists from one probe result."""

import json
from functools import lru_cache


@lru_cache(maxsize=1)
def blacklist_rules(root):
    try:
        return json.loads((root / "config" / "stream_blacklist.json").read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}


def is_blacklisted(item, root):
    rules = blacklist_rules(root)
    url = item.url.split("|", 1)[0].casefold()
    blocked_urls = {value.casefold() for value in rules.get("urls", [])}
    return url in blocked_urls or any(
        keyword.casefold() in url for keyword in rules.get("keywords", [])
    )


def attr(value):
    return value.replace("&", "&amp;").replace('"', "&quot;")


def write_one(target, items, disabled, sort_key, root):
    epg_urls = "https://live.fanmingming.cn/e.xml,https://epg.112114.xyz/pp.xml.gz,https://assets.livednow.com/epg.xml"
    lines = [f'#EXTM3U x-tvg-url="{epg_urls}" url-tvg="{epg_urls}"']

    records = [(item, False) for item in items] + [(item, True) for item in disabled]
    records.sort(key=lambda record: (sort_key(record[0]), record[1], record[0].source, record[0].url))
    used_urls = set()
    for item, is_disabled in records:
        if is_blacklisted(item, root):
            continue
        marker = (item.key, item.url, tuple(sorted(item.headers.items())))
        if marker in used_urls:
            continue
        used_urls.add(marker)

        prefix = "#DISABLED-EXTINF" if is_disabled else "#EXTINF"
        info = f'{prefix}:-1 tvg-id="{attr(item.tvg_id or item.name)}" tvg-name="{attr(item.name)}"'
        if item.logo:
            info += f' tvg-logo="{attr(item.logo)}"'
        info += f' group-title="{attr(item.group)}",{item.name}'
        if not is_disabled:
            lines.append("#EXTVLCOPT:network-caching=5000")
        lines.append(info)
        for key, value in item.headers.items():
            option = "http-user-agent" if key.casefold() == "user-agent" else "http-referrer"
            lines.append(f"#EXTVLCOPT:{option}={value}")
        lines.append(f"#DISABLED-URL:{item.url}" if is_disabled else item.url)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(target)


def write_playlists(root, selected, disabled, sort_key):
    adult_group = "成人频道"
    public_excluded_groups = {adult_group, "地方频道", "其他频道"}
    adult_selected = [item for item in selected if item.group == adult_group]
    # Adult and local channel records belong outside the public playlist.
    public_selected = [item for item in selected if item.group not in public_excluded_groups]
    public_disabled = [item for item in disabled if item.group not in public_excluded_groups]
    write_one(root / "IPTV_ALL.m3u", public_selected, public_disabled, sort_key, root)
    if adult_selected:
        adult_disabled = [item for item in disabled if item.group == adult_group]
        write_one(root / "IPTV_ADULT.m3u", adult_selected, adult_disabled, sort_key, root)
