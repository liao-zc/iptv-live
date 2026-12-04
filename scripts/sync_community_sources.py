"""Import Xisohi's changing per-region unicast lists and convert TVBox TXT to M3U."""

from __future__ import annotations

import concurrent.futures
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

from build_playlist import Candidate, ROOT, assign_keys, download_text
from playlist_output import attr


INDEX_URL = "https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/README.md"
RAW_ROOT = "https://raw.githubusercontent.com/xisohi/CHINA-IPTV/main/"
LINK_RE = re.compile(r"\./Unicast/[\w-]+/[\w-]+\.txt", re.IGNORECASE)
URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
TIMEOUT = 8
ALLOWED_REGIONS = {"shanghai", "jiangsu"}
# Prefer mobile streams where several operator files publish the same channel.
CARRIER_PRIORITY = {"mobile": 0, "telecom": 1, "unicom": 2, "broadent": 3}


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
    previous_playlist_urls = set()
    for playlist in (ROOT / "IPTV_ALL.m3u", ROOT / "IPTV_ADULT.m3u"):
        if playlist.exists():
            for line in playlist.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                value = line.split(":", 1)[1].strip() if line.startswith("#DISABLED-URL:") else line.strip()
                if URL_RE.fullmatch(value):
                    previous_playlist_urls.add(value)
    try:
        index = download_text(INDEX_URL, TIMEOUT)
    except Exception as exc:
        print(f"warning: cannot read Xisohi index; retaining existing snapshot: {exc}", file=sys.stderr)
        return 0

    all_paths = sorted(
        path for path in set(LINK_RE.findall(index))
        if Path(path).stem.casefold() in {"mobile", "telecom", "unicom"}
    )
    # Only keep one candidate per channel in each of the two requested regions.
    paths = sorted(
        (
            path for path in all_paths
            if path.split("/")[2].casefold() in ALLOWED_REGIONS
            and not (
                path.split("/")[2].casefold() == "jiangsu"
                and Path(path).stem.casefold() == "telecom"
            )
        ),
        key=lambda path: (
            path.split("/")[2].casefold(),
            CARRIER_PRIORITY.get(Path(path).stem.casefold(), 99),
            path.casefold(),
        ),
    )
    if not paths:
        print("warning: Xisohi index contained no Unicast TXT links; retaining existing snapshot", file=sys.stderr)
        return 0

    rows: list[tuple[str, str, str, str]] = []
    failed = 0
    # Read all regions as well to produce a deny list for stale Xisohi entries
    # already copied into the previous generated playlist.
    excluded_paths = [path for path in all_paths if path not in paths]
    excluded_urls: set[str] = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        futures = [pool.submit(read_unicast_list, path) for path in paths]
        for path, future in zip(paths, futures):
            try:
                region = path.split("/")[2].casefold()
                rows.extend((*row, region) for row in future.result())
            except Exception as exc:
                failed += 1
                print(f"warning: Xisohi list unavailable {path}: {exc}", file=sys.stderr)

        excluded_futures = [pool.submit(read_unicast_list, path) for path in excluded_paths]
        for path, future in zip(excluded_paths, excluded_futures):
            try:
                excluded_urls.update(url for _, url, _ in future.result())
            except Exception as exc:
                failed += 1
                print(f"warning: Xisohi list unavailable {path}: {exc}", file=sys.stderr)

    # Retain the previous snapshot if the upstream had a broad outage.
    if not rows:
        print("warning: Xisohi returned no unicast streams; retaining existing snapshot", file=sys.stderr)
        return 0

    # Normalize channel aliases using the same rules as the playlist builder,
    # then retain just the first (preferred carrier) row per region and channel.
    candidates = [Candidate(name, url, "Xisohi/CHINA-IPTV", group=group) for name, url, group, _ in rows]
    candidate_regions = {id(item): region for item, (_, _, _, region) in zip(candidates, rows)}
    assign_keys(candidates)
    lines = ["#EXTM3U"]
    seen = set()
    selected_urls = set()
    for item in candidates:
        marker = (item.key, item.url)
        if marker in seen:
            continue
        region = candidate_regions[id(item)]
        region_marker = (item.key, region)
        if region_marker in seen:
            continue
        seen.add(marker)
        seen.add(region_marker)
        selected_urls.add(item.url)
        lines.extend([
            f'#EXTINF:-1 group-title="{attr(item.group)}",{item.name}',
            item.url,
        ])

    target = ROOT / "sources" / "xisohi-unicast.m3u"
    old_snapshot_urls = set()
    if target.exists():
        old_snapshot_urls = {
            line.strip() for line in target.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            if URL_RE.fullmatch(line.strip())
        }
    target.parent.mkdir(exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(target)
    excluded_urls.update(old_snapshot_urls - selected_urls)
    # Only persist denylisted URLs that could be reintroduced from the last
    # generated playlists; this keeps the maintenance file small.
    excluded_urls.intersection_update(previous_playlist_urls)
    excluded_file = ROOT / "sources" / "xisohi-excluded-urls.txt"
    if excluded_urls:
        excluded_file.write_text("\n".join(sorted(excluded_urls)) + "\n", encoding="utf-8", newline="\n")
    else:
        excluded_file.unlink(missing_ok=True)
    print(f"Xisohi unicast lists={len(paths)} excluded_lists={len(excluded_paths)} failed_lists={failed} selected_candidates={len(seen) // 2} excluded_urls={len(excluded_urls)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(sync())
