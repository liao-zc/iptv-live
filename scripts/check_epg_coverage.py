#!/usr/bin/env python3
"""Report active playlist channel coverage across configured XMLTV feeds."""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import gzip
import io
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "Mozilla/5.0 APTV-EPG-Coverage/1.0"


def normalize(value: str) -> str:
    return re.sub(r"[^0-9a-z\u3400-\u9fff]", "", value.casefold())


def active_channels(path: Path) -> tuple[dict[str, str], list[str], set[str]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    header = next((line for line in text.splitlines() if line.startswith("#EXTM3U")), "")
    match = re.search(r'x-tvg-url="([^"]+)"', header)
    feeds = [value.strip() for value in match.group(1).split(",") if value.strip()] if match else []
    channels = {}
    logos = set()
    for line in text.splitlines():
        if not line.startswith("#EXTINF:"):
            continue
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', line))
        channel_id = attrs.get("tvg-id", "").strip()
        name = attrs.get("tvg-name", "").strip()
        if channel_id:
            channels[channel_id] = name or channel_id
        logo = attrs.get("tvg-logo", "").strip()
        if logo.startswith(("http://", "https://")):
            logos.add(logo)
    return channels, feeds, logos


def check_logo(url: str, timeout: int) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-31"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            prefix = response.read(32)
            valid_type = content_type.casefold().startswith("image/")
            valid_signature = (
                prefix.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"BM", b"\x00\x00\x01\x00"))
                or (len(prefix) >= 12 and prefix[0:4] == b"RIFF" and prefix[8:12] == b"WEBP")
                or prefix.lstrip().startswith(b"<svg")
            )
            valid_image = valid_type or valid_signature
            return {
                "url": url,
                "ok": valid_image and bool(prefix),
                "status": response.status,
                "content_type": content_type,
                "error": None if valid_image and prefix else "response is empty or not an image",
            }
    except Exception as exc:
        return {"url": url, "ok": False, "status": None, "content_type": None,
                "error": f"{type(exc).__name__}: {exc}"}


def fetch_channel_ids(url: str, timeout: int) -> tuple[set[str], set[str], set[str], str | None, str | None]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/xml,*/*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
        if payload[:2] == b"\x1f\x8b":
            payload = gzip.decompress(payload)
        channel_ids = set()
        programme_channels = set()
        channel_names_by_id = {}
        latest_programme = None
        for _, element in ET.iterparse(io.BytesIO(payload), events=("end",)):
            if element.tag == "channel" and element.get("id"):
                channel_id = element.get("id").strip()
                channel_ids.add(channel_id)
                channel_names_by_id[channel_id] = {normalize(channel_id)} | {
                    normalize(child.text.strip())
                    for child in element.findall("display-name")
                    if child.text and child.text.strip()
                }
                element.clear()
            elif element.tag == "programme":
                start = element.get("start", "")
                if element.get("channel"):
                    programme_channels.add(element.get("channel").strip())
                if start and (latest_programme is None or start > latest_programme):
                    latest_programme = start
                element.clear()
        programme_names = set().union(*(
            channel_names_by_id.get(channel_id, {normalize(channel_id)})
            for channel_id in programme_channels
        )) if programme_channels else set()
        return channel_ids, programme_channels, programme_names, latest_programme, None
    except Exception as exc:  # Record per-feed failure and continue to fallbacks.
        return set(), set(), set(), None, f"{type(exc).__name__}: {exc}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--playlist", default="IPTV_ALL.m3u")
    parser.add_argument("--output", default="reports/epg-coverage.json")
    parser.add_argument("--timeout", type=int, default=45)
    args = parser.parse_args()

    channels, feeds, logos = active_channels(ROOT / args.playlist)
    results = []
    covered: set[str] = set()
    normalized_names: set[str] = set()
    for url in feeds:
        ids, programme_ids, names, latest, error = fetch_channel_ids(url, args.timeout)
        covered.update(ids.intersection(programme_ids))
        normalized_names.update(names)
        results.append({
            "url": url,
            "channel_ids": len(ids),
            "channel_ids_with_programmes": len(ids.intersection(programme_ids)),
            "latest_programme_start": latest,
            "error": error,
        })
    missing = [
        {"tvg_id": channel_id, "name": name}
        for channel_id, name in sorted(channels.items())
        if channel_id not in covered and normalize(channel_id) not in normalized_names and normalize(name) not in normalized_names
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        logo_results = list(pool.map(lambda url: check_logo(url, args.timeout), sorted(logos)))
    document = {
        "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "playlist": args.playlist,
        "active_channels": len(channels),
        "covered_channels": len(channels) - len(missing),
        "coverage_ratio": round((len(channels) - len(missing)) / len(channels), 4) if channels else 0,
        "missing_channels": missing,
        "feeds": results,
        "logo_count": len(logos),
        "broken_logos": [item for item in logo_results if not item["ok"]],
        "logo_checks": logo_results,
    }
    output = ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"EPG coverage: {document['covered_channels']}/{len(channels)}; report={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
