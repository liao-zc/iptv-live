#!/usr/bin/env python3
"""Sync channel logo URLs from fanmingming/live's demo M3U catalog."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from build_playlist import Candidate, ROOT, assign_keys, download_text, resolve_channel_logos


CATALOG_URL = "https://raw.githubusercontent.com/fanmingming/live/main/tv/m3u/demo.m3u"
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
LOGO_RE = re.compile(r'\s+tvg-logo="[^"]*"')
TIMEOUT = 15


def read_catalog(text: str) -> dict[str, str]:
    entries: list[Candidate] = []
    for line in text.replace("\r", "").splitlines():
        if not line.startswith("#EXTINF:"):
            continue
        attrs = dict(ATTR_RE.findall(line))
        logo = attrs.get("tvg-logo", "").strip()
        name = attrs.get("tvg-name", "").strip()
        if not name or not logo.startswith("https://live.fanmingming.com/tv/"):
            continue
        # Use the .cn mirror shown in the upstream README's player example.
        logo = logo.replace("https://live.fanmingming.com/", "https://live.fanmingming.cn/", 1)
        entries.append(Candidate(name=name, tvg_id=attrs.get("tvg-id", ""), url="", source="fanmingming/live", logo=logo))
    assign_keys(entries)
    return {item.key: item.logo for item in entries if item.key and item.logo}


def refresh_playlist(path: Path, logos: dict[str, str]) -> int:
    if not path.exists():
        return 0
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    changed = 0
    records: list[tuple[int, Candidate]] = []
    source = "previous output"
    for index, line in enumerate(lines):
        source_match = re.search(r'\b(?:name|source)="([^"]*)"', line)
        if line.startswith(("# APTV-SOURCE ", "# APTV-DISABLED ")) and source_match:
            source = source_match.group(1)
            continue
        if not (line.startswith("#EXTINF:") or line.startswith("#DISABLED-EXTINF:")):
            continue
        attrs = dict(ATTR_RE.findall(line))
        display = line.rsplit(",", 1)[-1].strip() if "," in line else ""
        item = Candidate(
            name=attrs.get("tvg-name") or display,
            tvg_id=attrs.get("tvg-id", ""),
            url="",
            source=source,
            logo=attrs.get("tvg-logo", ""),
        )
        records.append((index, item))
    items = [item for _, item in records]
    assign_keys(items)
    # Reuse the build's channel-level fallback policy for channels absent from
    # fanmingming, while applying upstream logos as the preferred mapping.
    resolved = resolve_channel_logos(items)
    resolved.update({key: value for key, value in logos.items() if isinstance(value, str) and value.startswith("https://")})
    for index, item in records:
        logo = resolved.get(item.key)
        if not logo:
            continue
        attrs = dict(ATTR_RE.findall(lines[index]))
        escaped = logo.replace("&", "&amp;").replace('"', "&quot;")
        if "tvg-logo" in attrs:
            replacement = f' tvg-logo="{escaped}"'
            updated, count = LOGO_RE.subn(replacement, lines[index], count=1)
        else:
            updated, count = re.subn(r'(?=\s+group-title=)', f' tvg-logo="{escaped}"', lines[index], count=1)
        if count and updated != lines[index]:
            lines[index] = updated
            changed += 1
    if changed:
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        temporary.replace(path)
    return changed


def sync() -> int:
    target = ROOT / "sources" / "fanmingming-channel-logos.json"
    try:
        text = download_text(CATALOG_URL, TIMEOUT)
        logos = read_catalog(text)
        if not logos:
            raise ValueError("upstream catalog contained no supported channel logos")
    except Exception as exc:
        if target.exists():
            print(f"warning: logo catalog unavailable; using cached catalog: {exc}", file=sys.stderr)
            logos = json.loads(target.read_text(encoding="utf-8"))
        else:
            print(f"error: cannot obtain fanmingming logo catalog: {exc}", file=sys.stderr)
            return 1
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(json.dumps(logos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        temporary.replace(target)

    changed = sum(refresh_playlist(ROOT / name, logos) for name in ("IPTV_ALL.m3u", "IPTV_ADULT.m3u"))
    print(f"fanmingming_logo_channels={len(logos)} playlist_entries_updated={changed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(sync())
