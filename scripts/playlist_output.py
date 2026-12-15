"""Write the public and adult-only IPTV playlists from one probe result."""


def attr(value):
    return value.replace("&", "&amp;").replace('"', "&quot;")


def write_one(target, items, disabled, sort_key):
    epg_urls = "https://live.fanmingming.cn/e.xml,https://epg.112114.xyz/pp.xml.gz,https://assets.livednow.com/epg.xml"
    lines = [f'#EXTM3U x-tvg-url="{epg_urls}" url-tvg="{epg_urls}"']
    if disabled:
        lines.extend(["", "# Disabled candidates are retried automatically every run."])

    # Sort active and disabled records together so each channel's candidates stay
    # adjacent, while sort_key keeps related channels (such as CCTV1/CCTV2) ordered.
    records = [(item, False) for item in items] + [(item, True) for item in disabled]
    records.sort(key=lambda record: (sort_key(record[0]), record[1], record[0].source, record[0].url))
    used_active_urls = set()
    for item, is_disabled in records:
        marker = (item.url, tuple(sorted(item.headers.items())))
        if not is_disabled and marker in used_active_urls:
            continue
        if not is_disabled:
            used_active_urls.add(marker)

        prefix = "#DISABLED-EXTINF" if is_disabled else "#EXTINF"
        info = f'{prefix}:-1 tvg-id="{attr(item.tvg_id or item.name)}" tvg-name="{attr(item.name)}"'
        if item.logo:
            info += f' tvg-logo="{attr(item.logo)}"'
        info += f' group-title="{attr(item.group)}",{item.name}'
        if is_disabled:
            reason = item.reason or "not selected"
            supporting_sources = ",".join(item.supporting_sources)
            lines.extend([
                f'# APTV-DISABLED channel="{attr(item.name)}" source="{attr(item.source)}" identity-sources="{attr(supporting_sources)}" reason="{attr(reason)}"',
                info,
            ])
            for key, value in item.headers.items():
                option = "http-user-agent" if key.casefold() == "user-agent" else "http-referrer"
                lines.append(f"#EXTVLCOPT:{option}={value}")
            lines.append(f'#DISABLED-URL:{item.url}')
        else:
            supporting_sources = ",".join(item.supporting_sources)
            lines.extend([
                f'# APTV-SOURCE name="{attr(item.source)}" identity-sources="{attr(supporting_sources)}"',
                "#EXTVLCOPT:network-caching=5000",
                info,
            ])
            for key, value in item.headers.items():
                option = "http-user-agent" if key.casefold() == "user-agent" else "http-referrer"
                lines.append(f"#EXTVLCOPT:{option}={value}")
            lines.append(item.url)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(target)


def write_playlists(root, selected, disabled, sort_key):
    adult_group = "成人频道"
    public_excluded_groups = {adult_group, "地方频道", "其他频道"}
    adult_selected = [item for item in selected if item.group == adult_group]
    adult_disabled = [item for item in disabled if item.group == adult_group]
    # Adult and local channel records belong outside the public playlist.
    public_selected = [item for item in selected if item.group not in public_excluded_groups]
    public_disabled = [item for item in disabled if item.group not in public_excluded_groups]
    write_one(root / "IPTV_ALL.m3u", public_selected, public_disabled, sort_key)
    # Adult-channel discovery is intentionally separate. An empty result from
    # the public catalog must never erase a previously maintained adult list.
    if adult_selected or adult_disabled:
        write_one(root / "IPTV_ADULT.m3u", adult_selected, adult_disabled, sort_key)
