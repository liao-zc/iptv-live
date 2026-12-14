"""Write the public and adult-only IPTV playlists from one probe result."""


def attr(value):
    return value.replace("&", "&amp;").replace('"', "&quot;")


def write_one(target, items, disabled, sort_key):
    lines = ['#EXTM3U x-tvg-url="https://epg.112114.xyz/pp.xml.gz,https://assets.livednow.com/epg.xml"']
    if disabled:
        lines.extend(["", "# Disabled candidates are retried automatically every run."])

    # Sort active and disabled records together so each channel's candidates stay
    # adjacent, while sort_key keeps related channels (such as CCTV1/CCTV2) ordered.
    records = [(item, False) for item in items] + [(item, True) for item in disabled]
    records.sort(key=lambda record: (sort_key(record[0]), record[1], record[0].source, record[0].url))
    used_active_urls = set()
    for item, is_disabled in records:
        if not is_disabled and item.url in used_active_urls:
            continue
        if not is_disabled:
            used_active_urls.add(item.url)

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
                f'#DISABLED-URL:{item.url}',
            ])
        else:
            supporting_sources = ",".join(item.supporting_sources)
            lines.extend([
                f'# APTV-SOURCE name="{attr(item.source)}" identity-sources="{attr(supporting_sources)}"',
                info,
                item.url,
            ])
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(target)


def write_playlists(root, selected, disabled, sort_key):
    adult_group = "成人频道"
    public_excluded_groups = {adult_group, "鍦版柟棰戦亾", "\u5176\u4ed6\u9891\u9053"}
    adult_selected = [item for item in selected if item.group == adult_group]
    adult_disabled = [item for item in disabled if item.group == adult_group]
    # Adult and local channel records belong outside the public playlist.
    public_selected = [item for item in selected if item.group not in public_excluded_groups]
    public_disabled = [item for item in disabled if item.group not in public_excluded_groups]
    write_one(root / "IPTV_ALL.m3u", public_selected, public_disabled, sort_key)
    write_one(root / "IPTV_ADULT.m3u", adult_selected, adult_disabled, sort_key)
