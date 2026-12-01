"""Import Xisohi's changing per-region unicast lists and convert TVBox TXT to M3U."""

from __future__ import annotations

import concurrent.futures
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

from build_playlist import ROOT, download_text
from playlist_output import attr


INDEX_URL = "https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/README.md"
RAW_ROOT = "https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/"
LINK_RE = re.compile(r"\./Unicast/[\w-]+/[\w-]+\.txt", re.IGNORECASE)
URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
TIMEOUT = 8


def read_unicast_list(path: str) -> list[tuple[str, str, str]]:
    text = download_text(urljoin(RAW_ROOT, path.removeprefix("./")), TIMEOUT)
    group = "其他频道"
    result = []
    for raw in text.replace("\r", "").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "【")):
            continue
        if "," not in line:
            continue
        name, value = (part.strip() for part in line.split(",", 1))
        if value.lower() == "#genre#":
            if name:
                group = name
            continue
        if name and URL_RE.fullmatch(value):
            result.append((name, value, group))
    return result


def sync() -> int:
    try:
        index = download_text(INDEX_URL, TIMEOUT)
    except Exception as exc:
        print(f"warning: cannot read Xisohi index; retaining existing snapshot: {exc}", file=sys.stderr)
        return 0

    paths = sorted(set(LINK_RE.findall(index)))
    if not paths:
        print("warning: Xisohi index contained no Unicast TXT links; retaining existing snapshot", file=sys.stderr)
        return 0

    rows: list[tuple[str, str, str]] = []
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        futures = [pool.submit(read_unicast_list, path) for path in paths]
        for path, future in zip(paths, futures):
            try:
                rows.extend(future.result())
            except Exception as exc:
                failed += 1
                print(f"warning: Xisohi list unavailable {path}: {exc}", file=sys.stderr)

    # Retain the previous snapshot if the upstream had a broad outage.
    if not rows:
        print("warning: Xisohi returned no unicast streams; retaining existing snapshot", file=sys.stderr)
        return 0

    lines = ["#EXTM3U"]
    seen = set()
    for name, stream_url, group in rows:
        marker = (name.casefold(), stream_url)
        if marker in seen:
            continue
        seen.add(marker)
        lines.extend([
            f'#EXTINF:-1 group-title="{attr(group)}",{name}',
            stream_url,
        ])

    target = ROOT / "sources" / "xisohi-unicast.m3u"
    target.parent.mkdir(exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(target)
    print(f"Xisohi unicast lists={len(paths)} failed_lists={failed} unique_candidates={len(seen)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(sync())
