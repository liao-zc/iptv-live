#!/usr/bin/env python3
"""Build a validated, ranked and de-duplicated APTV playlist using stdlib only."""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import functools
import hashlib
import ipaddress
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from channel_identity import unique_playback_urls
from playlist_output import write_playlists
from stream_checks import balanced_candidates, media_probe, decode_video, detect_placeholder, select_decoded

ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "Mozilla/5.0 APTV-Live-Aggregator/2.0"
MAX_DOWNLOAD = 512 * 1024
DNS_TIMEOUT = 3
_dns_cache: dict[tuple[str, int], list | None] = {}
RETIRED_UPSTREAM_SOURCES = {
    "fanmingming/live",
    "legacy snapshot",
    "frankwuzp/iptv-cn China IPv4",
    "frankwuzp/iptv-cn CMCC",
}


@dataclasses.dataclass
class Candidate:
    name: str
    url: str
    source: str
    group: str = "其他频道"
    tvg_id: str = ""
    logo: str = ""
    supporting_sources: list[str] = dataclasses.field(default_factory=list)
    headers: dict[str, str] = dataclasses.field(default_factory=dict)
    identity_reason: str = ""
    key: str = ""
    latency_ms: int = 0
    speed_kbps: int = 0
    width: int = 0
    height: int = 0
    basic_ok: bool = False
    video_ok: bool = False
    video_probe_status: str = "not_run"
    video_probe_attempts: int = 0
    content_identity_status: str = "not_checked"
    content_identity_reason: str = ""
    placeholder_status: str = "not_checked"
    placeholder_reason: str = ""
    score: float = 0.0
    reason: str = ""


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not safe_public_url(newurl):
            raise urllib.error.URLError("unsafe redirect target")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(SafeRedirect())


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


@functools.lru_cache(maxsize=1)
def channel_identity_settings() -> tuple[dict, dict]:
    hints = load_json(ROOT / "config" / "channel_identity_hints.json", {})
    aliases = load_json(ROOT / "config" / "aliases.json", {})
    return hints, aliases


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    temp.replace(path)


def resolve_host(host: str, port: int) -> list | None:
    """Resolve DNS with a hard timeout; getaddrinfo itself ignores socket timeouts."""
    key = (host, port)
    if key in _dns_cache:
        return _dns_cache[key]
    result: dict[str, object] = {}

    def worker() -> None:
        try:
            result["value"] = socket.getaddrinfo(host, port)
        except OSError as exc:
            result["error"] = exc

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(DNS_TIMEOUT)
    value = result.get("value")
    _dns_cache[key] = value if isinstance(value, list) else None
    return _dns_cache[key]


def safe_public_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url.split("|", 1)[0])
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
            return False
        addresses = resolve_host(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        if not addresses:
            return False
        for item in addresses:
            address = ipaddress.ip_address(item[4][0])
            if not address.is_global:
                return False
        return True
    except (ValueError, OSError, socket.gaierror):
        return False


def request_bytes(url: str, timeout: int, limit: int = MAX_DOWNLOAD, headers: dict[str, str] | None = None):
    clean_url = url.split("|", 1)[0].strip()
    if not safe_public_url(clean_url):
        raise ValueError("URL is not a public HTTP(S) address")
    request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    request_headers.update(headers or {})
    request = urllib.request.Request(clean_url, headers=request_headers)
    started = time.monotonic()
    with OPENER.open(request, timeout=timeout) as response:
        first_byte = time.monotonic()
        data = response.read(limit)
        finished = time.monotonic()
        return data, response.geturl(), max(first_byte - started, 0.001), max(finished - first_byte, 0.001)


def download_text(url: str, timeout: int) -> str:
    data, _, _, _ = request_bytes(url, timeout, 4 * 1024 * 1024)
    return data.decode("utf-8-sig", errors="replace")


ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')


def candidate_headers(url: str, inline: dict[str, str]) -> dict[str, str]:
    headers = dict(inline)
    for option in url.partition("|")[2].split("|"):
        key, separator, value = option.partition("=")
        if not separator:
            continue
        key = key.strip().casefold()
        if key in {"user-agent", "http-user-agent"}:
            headers["User-Agent"] = value.strip()
        elif key in {"referer", "referrer", "http-referrer"}:
            headers["Referer"] = value.strip()
    return headers


def parse_m3u(text: str, source: str) -> list[Candidate]:
    result: list[Candidate] = []
    pending = None
    pending_headers: dict[str, str] = {}
    entry_source = source
    entry_supporting_sources: list[str] = []
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        if line.upper().startswith("# APTV-SOURCE "):
            match = re.search(r'\bname="([^"]*)"', line)
            entry_source = match.group(1) if match else source
            support_match = re.search(r'\bidentity-sources="([^"]*)"', line)
            entry_supporting_sources = [x.strip() for x in support_match.group(1).split(",") if x.strip()] if support_match else [entry_source]
        elif line.upper().startswith("# APTV-DISABLED "):
            match = re.search(r'\bsource="([^"]*)"', line)
            entry_source = match.group(1) if match else source
            support_match = re.search(r'\bidentity-sources="([^"]*)"', line)
            entry_supporting_sources = [x.strip() for x in support_match.group(1).split(",") if x.strip()] if support_match else [entry_source]
        elif line.upper().startswith("#DISABLED-EXTINF:"):
            line = "#EXTINF:" + line.split(":", 1)[1]
            attrs = dict(ATTR_RE.findall(line))
            display = line.rsplit(",", 1)[-1].strip() if "," in line else ""
            pending = (attrs, display)
            pending_headers = {}
        elif line.upper().startswith("#EXTINF:"):
            attrs = dict(ATTR_RE.findall(line))
            display = line.rsplit(",", 1)[-1].strip() if "," in line else ""
            pending = (attrs, display)
            pending_headers = {}
        elif pending and line.upper().startswith("#EXTVLCOPT:"):
            option = line.split(":", 1)[1]
            key, separator, value = option.partition("=")
            key = key.strip().casefold()
            if separator and key in {"http-user-agent", "http-referrer", "http-referer"}:
                pending_headers["User-Agent" if key == "http-user-agent" else "Referer"] = value.strip()
        elif pending and line.upper().startswith("#DISABLED-URL:"):
            attrs, display = pending
            disabled_url = line.split(":", 1)[1].strip()
            if re.match(r"^https?://", disabled_url, re.I):
                name = attrs.get("tvg-name") or display or attrs.get("tvg-id") or "Unknown"
                result.append(Candidate(
                    name=name.strip(), url=disabled_url, source=entry_source,
                    group=attrs.get("group-title") or "其他频道",
                    tvg_id=attrs.get("tvg-id", ""), logo=attrs.get("tvg-logo", ""),
                    supporting_sources=list(entry_supporting_sources),
                    headers=candidate_headers(disabled_url, pending_headers),
                ))
            pending = None
            pending_headers = {}
            entry_source = source
            entry_supporting_sources = []
        elif pending and re.match(r"^https?://", line, re.I):
            attrs, display = pending
            name = attrs.get("tvg-name") or display or attrs.get("tvg-id") or "Unknown"
            result.append(Candidate(
                name=name.strip(), url=line, source=entry_source,
                group=attrs.get("group-title") or "其他频道",
                tvg_id=attrs.get("tvg-id", ""), logo=attrs.get("tvg-logo", ""),
                supporting_sources=list(entry_supporting_sources),
                headers=candidate_headers(line, pending_headers),
            ))
            pending = None
            pending_headers = {}
            entry_source = source
            entry_supporting_sources = []
    return result


def folded(value: str) -> str:
    value = value.upper().replace("＋", "+")
    value = re.sub(r"\[[^]]*]", "", value)
    value = re.sub(r"\((?:1080P|720P|576P|480P|SD|HD|FHD|4K)\)", "", value)
    value = re.sub(r"(?:超清|高清|频道|頻道|電視台|电视台|HD|FHD|4K|1080P|720P)", "", value)
    return re.sub(r"[^0-9A-Z+\u3400-\u9fff]", "", value)


def alias_lookup() -> dict[str, str]:
    aliases = load_json(ROOT / "config" / "aliases.json", {})
    lookup: dict[str, str] = {}
    for canonical, values in aliases.items():
        for value in [canonical, *values]:
            lookup[folded(value)] = canonical
    for channel in channel_catalog():
        canonical = channel.get("name", "")
        for value in [canonical, channel.get("tvg_id", ""), *channel.get("aliases", [])]:
            if value:
                lookup[folded(value)] = canonical
    return lookup


@functools.lru_cache(maxsize=1)
def channel_catalog() -> list[dict]:
    document = load_json(ROOT / "config" / "channel_catalog.json", {})
    return document.get("channels", []) if isinstance(document, dict) else []


@functools.lru_cache(maxsize=1)
def catalog_lookup() -> dict[str, dict]:
    result = {}
    for channel in channel_catalog():
        for value in [channel.get("name", ""), channel.get("tvg_id", ""), *channel.get("aliases", [])]:
            if value:
                result[folded(value)] = channel
    return result


def admit_catalog_channels(items: list[Candidate]) -> list[Candidate]:
    """Normalize and admit only explicitly catalogued channels."""
    lookup = catalog_lookup()
    accepted = []
    rejected = 0
    for item in items:
        channel = lookup.get(folded(item.tvg_id)) or lookup.get(folded(item.name))
        if not channel:
            rejected += 1
            continue
        item.name = channel["name"]
        item.tvg_id = channel["tvg_id"]
        item.group = channel["group"]
        item.key = folded(channel["name"])
        accepted.append(item)
    print(f"allowlist accepted={len(accepted)} rejected={rejected} channels={len({x.key for x in accepted})}")
    return accepted


def assign_keys(items: list[Candidate]) -> None:
    aliases = alias_lookup()
    catalog = catalog_lookup()
    for item in items:
        candidates = [item.name, item.tvg_id]
        channel = next((catalog[folded(x)] for x in candidates if folded(x) in catalog), None)
        canonical = channel.get("name", "") if channel else next((aliases[folded(x)] for x in candidates if folded(x) in aliases), "")
        item.key = folded(canonical or item.tvg_id or item.name)
        if canonical:
            item.name = canonical
        if channel:
            item.tvg_id = channel["tvg_id"]
            item.group = channel["group"]


LOGO_SOURCE_PRIORITY = {
    "curated catalog": 110,
    "own registry": 100,
    "Xisohi/CHINA-IPTV": 95,
    "GitHub Issue": 90,
    "Guovin/iptv-api": 85,
    "Guovin/TV": 80,
    "hujingguang/ChinaIPTV": 79,
    "vbskycn/iptv": 78,
    "zwc456baby/iptv_alive": 77,
    "suxuang/myIPTV": 76,
    "iptv-org China": 75,
    "previous output": 20,
    "legacy snapshot": 10,
}


def channel_logo_key(item: Candidate) -> str:
    """Use channel identity rather than source-specific tvg-id for logo grouping."""
    aliases = alias_lookup()
    for value in (item.name, item.tvg_id):
        key = folded(value)
        if key in aliases:
            return folded(aliases[key])
    return folded(item.name or item.tvg_id)


def resolve_channel_logos(items: list[Candidate]) -> dict[str, str]:
    """Choose exactly one logo per normalized channel, preferring fanmingming."""
    upstream = load_json(ROOT / "sources" / "fanmingming-channel-logos.json", {})
    if not isinstance(upstream, dict):
        upstream = {}
    aliases = alias_lookup()

    fallback: dict[str, tuple[int, str]] = {}
    upstream_by_key: dict[str, str] = {}
    for channel in channel_catalog():
        logo = channel.get("logo", "").strip()
        key = folded(channel.get("name", ""))
        if key and logo.startswith(("http://", "https://")):
            fallback[key] = (LOGO_SOURCE_PRIORITY["curated catalog"], logo)
    for raw_key, logo in upstream.items():
        if not isinstance(logo, str) or not logo.startswith("https://"):
            continue
        raw_folded = folded(str(raw_key))
        upstream_by_key[folded(aliases.get(raw_folded, raw_key))] = logo

    for item in items:
        key = channel_logo_key(item)
        logo = item.logo.strip()
        if key and logo.startswith(("http://", "https://")):
            rank = LOGO_SOURCE_PRIORITY.get(item.source, 1)
            current = fallback.get(key)
            if current is None or rank > current[0] or (rank == current[0] and logo.casefold() < current[1].casefold()):
                fallback[key] = (rank, logo)

        # Match fanmingming by either the normalized channel name or the
        # source's tvg-id, then assign it to the shared channel-name key.
        for value in (item.name, item.tvg_id):
            match_key = folded(value)
            canonical = folded(aliases.get(match_key, value))
            logo = upstream_by_key.get(canonical)
            if logo and key:
                upstream_by_key[key] = logo
                break

    resolved = {key: logo for key, (_, logo) in fallback.items()}
    resolved.update(upstream_by_key)
    return resolved


def apply_channel_logos(items: list[Candidate]) -> None:
    """Apply one channel-level logo to every source row for that channel."""
    logos = resolve_channel_logos(items)
    for item in items:
        key = channel_logo_key(item)
        if key in logos:
            item.logo = logos[key]
        else:
            item.logo = ""


def is_local_channel(item: Candidate) -> bool:
    """Exclude municipal and regional subchannels from the public playlist."""
    name = folded(item.name)
    group = folded(item.group)
    local_group = folded("\u5730\u65b9\u9891\u9053")
    if canonical_group(item) == "\u5730\u65b9\u9891\u9053":
        return not name.endswith(folded("\u536b\u89c6"))
    if group in {folded("\u5730\u65b9"), folded("local"), folded("regional")}:
        return not name.endswith(folded("\u536b\u89c6"))
    local_name_patterns = (
        r"^(?:DONGGUAN|HARBIN|SIPING|YICHANG|FUZHOU)",
        r"^(?:XINJIANGTV|HUNANECONOMY|HEBEITV)\d*",
        r"^GUANGXIVARIETY",
    )
    local_city_tokens = tuple(
        folded(value) for value in (
            "\u798f\u5dde", "\u4e1c\u839e", "\u54c8\u5c14\u6ee8", "\u56db\u5e73", "\u5b9c\u660c",
        )
    )
    return (
        any(re.search(pattern, name) for pattern in local_name_patterns)
        or any(token in name for token in local_city_tokens)
        or group == local_group
    )


def candidate_marker(item: Candidate) -> tuple[str, str]:
    """Identify one channel endpoint when upstreams vary only its auth token."""
    raw_url = item.url.split("|", 1)[0].strip()
    parsed = urllib.parse.urlsplit(raw_url)
    volatile = {"accountinfo", "access_token", "auth", "authinfo", "rrsip", "sign", "signature", "token"}
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    stable_query = urllib.parse.urlencode(
        sorted((key, value) for key, value in query if key.casefold() not in volatile)
    )
    endpoint = urllib.parse.urlunsplit(
        (parsed.scheme.casefold(), parsed.netloc.casefold(), parsed.path, stable_query, "")
    )
    header_identity = "&".join(
        f"{key.casefold()}={value}" for key, value in sorted(item.headers.items())
    )
    return folded(item.name or item.key), endpoint + ("|headers=" + header_identity if header_identity else "")


def identity_url_check(item: Candidate) -> tuple[bool, str]:
    """Reject explicit label/URL conflicts and recognize URL identity hints."""
    raw_url = urllib.parse.unquote(item.url.split("|", 1)[0]).upper()
    key = item.key or folded(item.name)

    expected_cctv = re.match(r"^CCTV[- ]?(\d{1,2})(\+|K)?", item.name.strip(), re.I)
    cctv_tokens = list(re.finditer(
        r"CCTV[-_ ]?(\d{1,2})(PLUS|\+|P|K)?(?=HD|SD|UHD|FHD|4K|[^A-Z0-9]|$)",
        raw_url,
        re.I,
    ))
    if expected_cctv and cctv_tokens:
        expected_number = int(expected_cctv.group(1))
        expected_suffix = (expected_cctv.group(2) or "").upper()
        for match in cctv_tokens:
            actual_number = int(match.group(1))
            actual_suffix = (match.group(2) or "").upper()
            if (actual_number, actual_suffix) != (expected_number, expected_suffix):
                expected_name = f"CCTV-{expected_number}{expected_suffix}"
                actual_name = f"CCTV-{actual_number}{actual_suffix}"
                return False, f"URL explicitly identifies {actual_name}, label says {expected_name}"
        return True, "URL contains matching CCTV channel token"

    identity_config, aliases = channel_identity_settings()
    hint_map = identity_config.get("channel_url_hints", {}) if isinstance(identity_config, dict) else {}
    url_key = folded(raw_url)
    matching_channels = set()
    for channel, hints in hint_map.items():
        channel_key = folded(channel)
        if any(folded(hint) and folded(hint) in url_key for hint in hints):
            matching_channels.add(channel_key)
    if matching_channels:
        if key in matching_channels:
            return True, "URL contains matching channel-specific token"
        if len(matching_channels) == 1:
            other = next(iter(matching_channels))
            return False, f"URL contains a channel token for {other}, not {item.name}"

    terms = [folded(item.name)]
    for canonical, values in aliases.items():
        if folded(canonical) == key:
            terms.extend(folded(value) for value in values)
    for term in terms:
        if len(term) >= 5 and not term.isdigit() and term in url_key:
            return True, "URL contains a channel name or alias"
    return False, "URL does not expose a recognizable channel identity"


def identity_validation_reason(item: Candidate, endpoint_claims: dict[str, set[str]]) -> str:
    endpoint = candidate_marker(item)[1]
    claimed_keys = endpoint_claims.get(endpoint, set())
    if len(claimed_keys) > 1:
        labels = ", ".join(sorted(claimed_keys))
        return f"same endpoint is listed for conflicting channel identities ({labels})"

    identity_matches, identity_message = identity_url_check(item)
    if identity_matches:
        return ""
    if identity_message.startswith("URL explicitly identifies") or identity_message.startswith("URL contains a channel token"):
        return identity_message

    # A manually maintained source registry is treated as an explicit local
    # identity decision. Aggregated snapshots alone do not count as corroboration.
    if item.source == "own registry":
        return ""
    corroborating_sources = {
        source for source in item.supporting_sources
        if source not in {"previous output", "legacy snapshot", "own registry"}
    }
    if len(corroborating_sources) >= 2:
        return ""
    return "channel identity is unverified: URL has no channel token and fewer than two upstreams agree"


def confirmed_identity_mismatch(item: Candidate) -> bool:
    """True only when evidence positively identifies a different channel."""
    if item.content_identity_status == "mismatch":
        return True
    return item.identity_reason.startswith((
        "URL explicitly identifies ",
        "URL contains a channel token for ",
        "same endpoint is listed for conflicting channel identities ",
    ))


def fetch_feed(feed: dict, timeout: int) -> list[Candidate]:
    items: list[Candidate] = []
    for url in feed.get("urls", []):
        for attempt in range(2):
            try:
                text = download_text(url, timeout)
                parsed = parse_m3u(text, feed["name"])
                if parsed:
                    for item in parsed:
                        item.supporting_sources = [feed["name"]]
                    print(f"source={feed['name']} entries={len(parsed)} url={url}")
                    items.extend(parsed)
                    break
            except Exception as exc:
                print(f"warning: {feed['name']} attempt={attempt + 1}: {exc}", file=sys.stderr)
    return items


def issue_candidates(timeout: int) -> list[Candidate]:
    repository = os.environ.get("GITHUB_REPOSITORY")
    if not repository:
        return []
    url = f"https://api.github.com/repos/{repository}/issues?state=open&per_page=100"
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            issues = json.load(response)
    except Exception as exc:
        print(f"warning: cannot read community issues: {exc}", file=sys.stderr)
        return []
    result = []
    for issue in issues:
        body = issue.get("body") or ""
        title = issue.get("title") or ""
        if "aptv-source-submission" not in body and not title.lower().startswith("[source]"):
            continue
        match_url = re.search(r"https?://[^\s<>]+", body)
        match_name = re.search(r"###\s*(?:Channel name|频道名称)\s*\n+\s*([^\n]+)", body, re.I)
        if match_url and match_name:
            result.append(Candidate(
                match_name.group(1).strip(), match_url.group(0).rstrip(".,)"), "GitHub Issue",
                supporting_sources=["GitHub Issue"],
            ))
    return result


def collect_candidates(config: dict) -> list[Candidate]:
    timeout = int(config["request_timeout_seconds"])
    items: list[Candidate] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(config["feeds"]))) as pool:
        futures = [pool.submit(fetch_feed, feed, timeout) for feed in config["feeds"]]
        for future in concurrent.futures.as_completed(futures):
            items.extend(future.result())
    current_upstream_urls = {item.url for item in items}
    previous_report = load_json(ROOT / "reports" / "latest.json", {})
    retired_report_urls = {
        item.get("url")
        for item in previous_report.get("channels", [])
        if item.get("source") in RETIRED_UPSTREAM_SOURCES and item.get("url")
    }
    local_sources = [
        (
            path,
            "Guovin/iptv-api" if path.name == "guovin-iptv-api.m3u"
            else "Xisohi/CHINA-IPTV" if path.name == "xisohi-unicast.m3u"
            else "legacy snapshot" if path.name == "legacy-20260817.m3u"
            else "own registry",
        )
        for path in sorted((ROOT / "sources").glob("*.m3u"))
        if path.name != "legacy-20260817.m3u"
    ]
    local_sources.append((ROOT / "IPTV_ALL.m3u", "previous output"))
    local_sources.append((ROOT / "IPTV_ADULT.m3u", "previous output"))
    excluded_xisohi = set()
    try:
        excluded_xisohi = {
            line.strip() for line in (ROOT / "sources" / "xisohi-excluded-urls.txt").read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
    except OSError:
        pass
    for path, source in local_sources:
        if path.exists():
            parsed = parse_m3u(path.read_text(encoding="utf-8-sig", errors="replace"), source)
            if source == "previous output":
                parsed = [
                    item for item in parsed
                    if item.url not in excluded_xisohi
                    and item.url not in retired_report_urls
                    and item.source not in RETIRED_UPSTREAM_SOURCES
                    and not (
                        item.source == "suxuang/myIPTV"
                        and item.url not in current_upstream_urls
                    )
                ]
            items.extend(parsed)
    items.extend(issue_candidates(timeout))
    items = admit_catalog_channels(items)
    assign_keys(items)
    apply_channel_logos(items)
    before_local_filter = len(items)
    items = [item for item in items if not is_local_channel(item)]
    removed_local = before_local_filter - len(items)
    if removed_local:
        print(f"excluded_local_candidates={removed_local}")
    blocked_urls: set[str] = set()
    regional = load_json(ROOT / "config" / "regional_failures.json", {})
    try:
        expires_at = dt.datetime.fromisoformat(regional.get("expires_at", ""))
        if expires_at > dt.datetime.now(dt.timezone.utc):
            blocked_urls = set(regional.get("urls", []))
    except (TypeError, ValueError):
        pass
    if blocked_urls:
        print(f"regional_blocked_urls={len(blocked_urls)} expires_at={regional.get('expires_at')}")
    unique: dict[tuple[str, str], Candidate] = {}
    unique_sources: dict[tuple[str, str], set[str]] = {}
    priority = {
        "own registry": 100,
        "Xisohi/CHINA-IPTV": 95,
        "GitHub Issue": 90,
        "Guovin/iptv-api": 85,
        "Guovin/TV": 80,
        "hujingguang/ChinaIPTV": 79,
        "vbskycn/iptv": 78,
        "zwc456baby/iptv_alive": 77,
        "suxuang/myIPTV": 76,
        "iptv-org China": 75,
        "legacy snapshot": 40,
        "previous output": 20,
    }
    for item in items:
        if not item.key or not re.match(r"^https?://", item.url, re.I):
            continue
        marker = candidate_marker(item)
        if item.url.split("|", 1)[0] in blocked_urls:
            continue
        sources = set(item.supporting_sources or [item.source])
        if marker not in unique:
            unique[marker] = item
            unique_sources[marker] = sources
        else:
            unique_sources[marker].update(sources)
            if priority.get(item.source, 50) > priority.get(unique[marker].source, 50):
                unique[marker] = item
            unique[marker].supporting_sources = sorted(unique_sources[marker])

    endpoint_claims: dict[str, set[str]] = {}
    for item in unique.values():
        endpoint = candidate_marker(item)[1]
        endpoint_claims.setdefault(endpoint, set()).add(item.key)
    rejected_identity = 0
    for item in unique.values():
        item.supporting_sources = sorted(unique_sources[candidate_marker(item)])
        item.identity_reason = identity_validation_reason(item, endpoint_claims)
        rejected_identity += bool(item.identity_reason)
    if rejected_identity:
        print(f"identity_rejected_candidates={rejected_identity}")
    print(f"candidates={len(unique)}")
    return list(unique.values())


def hls_media_probe(url: str, timeout: int, depth: int = 0, headers: dict[str, str] | None = None):
    requester = lambda target, request_timeout, limit=MAX_DOWNLOAD: request_bytes(
        target, request_timeout, limit, headers
    )
    return media_probe(requester, url, timeout, depth)


def basic_probe(item: Candidate, timeout: int) -> Candidate:
    try:
        latency, speed, ok = hls_media_probe(item.url, timeout, headers=item.headers)
        item.latency_ms = int(latency * 1000)
        item.speed_kbps = speed
        item.basic_ok = ok
    except Exception:
        item.basic_ok = False
    return item


def ffprobe(item: Candidate, timeout: int, known_channel_labels=None) -> Candidate:
    return decode_video(
        item, timeout, item.headers.get("User-Agent", USER_AGENT), known_channel_labels, item.headers
    )


def screen_selected_placeholders(items: list[Candidate], timeout: int) -> list[Candidate]:
    pending = [item for item in items if item.placeholder_status == "not_checked"]
    if pending:
        def screen(item):
            item.placeholder_status, item.placeholder_reason = detect_placeholder(
            item.url.split("|", 1)[0], timeout,
            item.headers.get("User-Agent", USER_AGENT), item.headers
            )
            return item

        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            list(pool.map(screen, pending))
    return [item for item in items if item.placeholder_status != "confirmed_placeholder"]


def history_score(item: Candidate, history: dict) -> float:
    record = history.get(hashlib.sha256(item.url.encode()).hexdigest(), {})
    good = int(record.get("successes", 0)); bad = int(record.get("failures", 0))
    reliability = (good + 1) / (good + bad + 2)
    resolution = 20 * math.log2(max(item.width, 320) * max(item.height, 180) / (320 * 180))
    return reliability * 1000 + math.log2(max(item.speed_kbps, 1)) * 60 + resolution - item.latency_ms / 10


def quality_ok(item: Candidate, config: dict, history: dict, require_video: bool = False) -> bool:
    if not item.basic_ok:
        return False
    if item.placeholder_status == "confirmed_placeholder":
        return False
    if item.speed_kbps < int(config["minimum_speed_kbps"]):
        return False
    if item.latency_ms > int(config["maximum_latency_ms"]):
        return False
    record = history.get(hashlib.sha256(item.url.encode()).hexdigest(), {})
    good = int(record.get("successes", 0)); bad = int(record.get("failures", 0))
    if good < int(config["minimum_prior_successes"]):
        return False
    samples = good + bad
    if samples >= int(config["minimum_history_samples"]):
        if good / samples < float(config["minimum_history_success_ratio"]):
            return False
    if require_video:
        if not item.video_ok:
            return False
        if item.content_identity_status == "mismatch":
            return False
        # A failed OCR/frame extraction is inconclusive. Reject CCTV only when
        # the decoded picture positively identifies another channel.
        if re.match(r"^CCTV[- ]?\d{1,2}\+?", item.name.strip(), re.I) and item.content_identity_status == "mismatch":
            return False
        if item.width < int(config["minimum_video_width"]) or item.height < int(config["minimum_video_height"]):
            return False
    return True


def select_streams(items: list[Candidate], config: dict, history: dict) -> tuple[list[Candidate], list[Candidate]]:
    groups: dict[str, list[Candidate]] = {}
    source_priority = {
        "own registry": 100,
        "Xisohi/CHINA-IPTV": 95,
        "GitHub Issue": 90,
        "Guovin/iptv-api": 85,
        "Guovin/TV": 80,
        "hujingguang/ChinaIPTV": 79,
        "vbskycn/iptv": 78,
        "zwc456baby/iptv_alive": 77,
        "suxuang/myIPTV": 76,
        "iptv-org China": 75,
        "previous output": 20,
        "legacy snapshot": 10,
    }
    # CCTV URLs often hide channel identity behind provider-specific paths.
    # Keep upstream-labeled CCTV candidates eligible unless evidence positively
    # contradicts the label. Preserve the stricter URL/corroboration policy for
    # other channels to avoid broadening the entire probe set.
    identity_verified = [
        item for item in items
        if not item.identity_reason
        or (
            re.match(r"^CCTV[- ]?\d{1,2}\+?", item.name.strip(), re.I)
            and not confirmed_identity_mismatch(item)
        )
    ]
    visual_labels: dict[str, set[str]] = {}
    for item in items:
        if item.key:
            visual_labels.setdefault(item.key, set()).update(
                label for label in (item.name, item.tvg_id) if label
            )
    visual_labels = {key: sorted(labels) for key, labels in visual_labels.items()}
    for item in identity_verified:
        groups.setdefault(item.key, []).append(item)
    candidates_to_probe = []
    for values in groups.values():
        values.sort(key=lambda x: source_priority.get(x.source, 1), reverse=True)
        # Probe every collected URL. Source interleaving keeps the queue fair
        # while avoiding a per-channel truncation that silently drops backups.
        candidates_to_probe.extend(balanced_candidates(values, len(values)))
    timeout = int(config["request_timeout_seconds"])
    print(f"basic_probes={len(candidates_to_probe)} channels={len(groups)}")
    with concurrent.futures.ThreadPoolExecutor(max_workers=48) as pool:
        probed = list(pool.map(lambda x: basic_probe(x, timeout), candidates_to_probe))
    passing: dict[str, list[Candidate]] = {}
    visual_hints = load_json(ROOT / "config" / "channel_identity_hints.json", {})
    manually_verified = visual_hints.get("manually_verified_cctv_urls", {})
    for item in probed:
        channel_match = re.match(r"^CCTV[- ]?(\d{1,2})(\+|K)?", item.name.strip(), re.I)
        channel_id = "CCTV" + channel_match.group(1) + (channel_match.group(2) or "").upper() if channel_match else ""
        is_manual_source = (
            channel_id
            and item.url.split("|", 1)[0] in manually_verified.get(channel_id, [])
            and not item.identity_reason
            and item.basic_ok
        )
        if is_manual_source:
            item.content_identity_status = "matched"
            item.content_identity_reason = "source URL is manually verified for this CCTV channel"
        if quality_ok(item, config, history) or is_manual_source:
            item.score = history_score(item, history)
            passing.setdefault(item.key, []).append(item)
    for values in passing.values():
        values.sort(key=lambda x: (-x.score, x.latency_ms, -x.speed_kbps))

    def validate_group(values):
        requires_visual_identity = any("CCTV" in item.name.upper() for item in values)
        if requires_visual_identity:
            verified_map = load_json(ROOT / "config" / "channel_identity_hints.json", {}).get(
                "manually_verified_cctv_urls", {}
            )
            for item in values:
                match = re.match(r"^CCTV[- ]?(\d{1,2})(\+|K)?", item.name.strip(), re.I)
                channel_id = "CCTV" + match.group(1) + (match.group(2) or "").upper() if match else ""
                if item.basic_ok and item.url.split("|", 1)[0] in verified_map.get(channel_id, []):
                    item.content_identity_status = "matched"
                    item.content_identity_reason = "source URL is manually verified for this CCTV channel"
                    return item
        # Validate candidates until a suitable primary is found. All reachable
        # alternatives remain eligible for the backup list and are screened
        # individually before publication.
        validation_values = values
        decoded = select_decoded(
            validation_values,
            lambda candidate: (ffprobe(candidate, timeout, visual_labels), basic_probe(candidate, timeout)),
            lambda candidate: quality_ok(candidate, config, history, require_video=True),
            lambda candidate: history_score(candidate, history),
        )
        if decoded:
            return decoded
        if requires_visual_identity:
            # OCR/FFmpeg inability is not evidence of a wrong channel. Retain
            # the best reachable source unless a frame positively mismatched.
            fallback = next(
                (item for item in validation_values
                 if item.basic_ok and item.content_identity_status != "mismatch"
                 and item.placeholder_status != "confirmed_placeholder"),
                None,
            )
            if fallback:
                fallback.content_identity_status = "source_verified"
                fallback.content_identity_reason = (
                    "upstream channel label and reachable stream; visual identity inconclusive"
                )
            return fallback
        # A failed FFmpeg decode is not proof that an IPTV player cannot play
        # the stream. Keep the best candidate whose manifest and media
        # segments passed the HTTP probe as a usable fallback.
        fallback = next(
            (item for item in validation_values if item.content_identity_status != "mismatch"
             and item.placeholder_status != "confirmed_placeholder"),
            None,
        )
        return decoded or fallback

    selected = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        for result in pool.map(validate_group, passing.values()):
            if result:
                selected.append(result)

    reachable_by_key: dict[str, list[Candidate]] = {}
    for item in probed:
        if item.key and item.basic_ok and item.placeholder_status != "confirmed_placeholder":
            reachable_by_key.setdefault(item.key, []).append(item)
    for values in reachable_by_key.values():
        values.sort(key=lambda x: (
            -history_score(x, history), x.latency_ms, -x.speed_kbps,
            -source_priority.get(x.source, 1), x.url,
        ))

    selected_by_key: dict[str, list[Candidate]] = {}
    for item in selected:
        selected_by_key.setdefault(item.key, []).append(item)
    # Keep every distinct reachable URL. Prefer independent upstreams first,
    # then include additional URLs from the same upstream as well.
    for key, values in reachable_by_key.items():
        chosen = selected_by_key.setdefault(key, [])
        used_urls = {
            (item.url.split("|", 1)[0], tuple(sorted(item.headers.items()))) for item in chosen
        }
        used_sources = {item.source for item in chosen}
        for candidate in values:
            url = candidate.url.split("|", 1)[0]
            marker = (url, tuple(sorted(candidate.headers.items())))
            if marker in used_urls:
                continue
            if not chosen:
                chosen.append(candidate)
                used_urls.add(marker)
                used_sources.add(candidate.source)
                continue
            if candidate.source in used_sources:
                continue
            chosen.append(candidate)
            used_urls.add(marker)
            used_sources.add(candidate.source)
        for candidate in values:
            url = candidate.url.split("|", 1)[0]
            marker = (url, tuple(sorted(candidate.headers.items())))
            if marker in used_urls:
                continue
            chosen.append(candidate)
            used_urls.add(marker)
    selected = [item for values in selected_by_key.values() for item in values]
    selected.sort(key=lambda x: (x.group, x.name))
    return selected, probed


def update_history(history_doc: dict, probed: list[Candidate], retention_days: int) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    streams = history_doc.setdefault("streams", {})
    for item in probed:
        key = hashlib.sha256(item.url.encode()).hexdigest()
        record = streams.setdefault(key, {"url": item.url, "channel": item.name, "successes": 0, "failures": 0})
        field = "successes" if item.basic_ok else "failures"
        record[field] = int(record.get(field, 0)) + 1
        record["last_checked"] = now.isoformat()
        if item.basic_ok:
            record["last_success"] = now.isoformat()
            record["speed_kbps"] = item.speed_kbps
            record["latency_ms"] = item.latency_ms
    cutoff = now - dt.timedelta(days=retention_days)
    for key, record in list(streams.items()):
        try:
            checked = dt.datetime.fromisoformat(record.get("last_checked", ""))
        except ValueError:
            checked = now
        if checked < cutoff:
            del streams[key]



def canonical_group(item: Candidate) -> str:
    """Map every channel into exactly one of the ten public categories."""
    channel = catalog_lookup().get(folded(item.name)) or catalog_lookup().get(folded(item.tvg_id))
    if channel:
        return {
            "CCTV": "央视频道",
            "卫视": "卫视频道",
            "港澳台": "港澳台频道",
            "国际": "国际频道",
        }.get(channel["group"], channel["group"])
    name = item.name.strip()
    group = item.group.strip()
    text = (group + " " + name).upper()

    if "成人" in text or "STRIPCHAT" in text:
        return "成人频道"

    hk_tw_words = (
        "港·澳·台", "港澳台", "台港澳", "香港", "澳门", "澳門", "台湾", "台灣",
        "TVBS", "三立", "东森", "東森", "纬来", "緯來", "台视", "台視",
        "华视", "華視", "民视", "民視", "公视", "公視", "中视", "中視",
        "凤凰", "鳳凰", "翡翠", "明珠", "VIUTV", "TAIWANPLUS", "無線", "无线"
    )
    if item.tvg_id.lower().endswith(".tw@sd") or any(word.upper() in text for word in hk_tw_words):
        return "港澳台频道"

    if "国际" in group or "國際" in group or "欧美" in group or "歐美" in group:
        return "国际频道"

    animation_words = ("动画", "動畫", "动漫", "動漫", "卡通", "少儿", "少兒", "七龙珠", "猫和老鼠")
    if "动画" in group or "動畫" in group or any(word in name for word in animation_words):
        return "动画频道"

    sports_words = ("体育", "體育", "足球", "篮球", "籃球", "台球", "高尔夫", "網球", "网球", "围棋", "圍棋", "赛事", "賽事")
    if "体育" in group or "體育" in group or any(word in name for word in sports_words):
        return "体育频道"

    theater_words = ("电影", "電影", "影院", "剧场", "劇場", "戏剧", "戲劇", "电视剧", "電視劇", "经典", "經典")
    if "电影" in group or "電影" in group or "剧场" in group or "劇場" in group or any(word in name for word in theater_words):
        return "经典剧场"

    if re.match(r"^(?:CCTV|CGTN|CETV)", name, re.I) or "央视" in group or "央视频道" in group:
        return "央视频道"

    if (
        "卫视频道" in group
        or "衛視頻道" in group
        or folded(name).endswith(folded("卫视"))
        or folded(name).endswith(folded("衛視"))
    ):
        return "卫视频道"

    local_markers = (
        "浙江", "江苏", "四川", "河北", "湖北", "福建", "广东", "黑龙江",
        "上海", "安徽", "湖南", "山东", "广西", "河南", "吉林", "甘肃",
        "海南", "辽宁", "云南", "山西", "新疆", "青海", "贵州", "北京",
        "天津", "重庆", "陕西", "宁夏", "内蒙古", "西藏", "地方频道"
    )
    if (
        group.startswith("☘")
        or any(word in group for word in local_markers)
        or any(word in name for word in local_markers)
    ):
        return "地方频道"
    return "其他频道"


GROUP_ORDER = {
    "CCTV": 0,
    "卫视": 1,
    "港澳台": 2,
    "国际": 3,
    "央视频道": 0,
    "卫视频道": 1,
    "港澳台频道": 2,
    "国际频道": 3,
    "地方频道": 4,
    "其他频道": 5,
    "动画频道": 6,
    "体育频道": 7,
    "经典剧场": 8,
    "成人频道": 9,
}


def playlist_sort_key(item: Candidate):
    rank = GROUP_ORDER.get(item.group, GROUP_ORDER["其他频道"])
    upper = item.name.strip().upper()
    if item.group in {"央视频道", "CCTV"}:
        cctv = re.match(r"^CCTV[- ]?(\d{1,2})(\+)?(?:\b|$)", upper)
        if cctv:
            number = int(cctv.group(1))
            plus_rank = 1 if cctv.group(2) else 0
            suffix_rank = 0 if re.fullmatch(r"CCTV[- ]?\d{1,2}\+?", upper) else 1
            return (rank, number, plus_rank, suffix_rank, folded(item.name))
    return (rank, 100, 0, 0, folded(item.name))

def report_for(
    items: list[Candidate], candidates: int, node: str,
    disabled: list[Candidate] | None = None,
    identity_rejected: list[Candidate] | None = None,
) -> dict:
    return {
        "version": 1,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "node": node,
        "candidate_count": candidates,
        "channel_count": len(items),
        "disabled_channel_count": len(disabled or []),
        "disabled_channels": [x.name for x in (disabled or [])],
        "identity_rejected_count": len(identity_rejected or []),
        "identity_rejected": [
            {"channel": x.name, "source": x.source, "url": x.url, "reason": x.identity_reason or x.content_identity_reason}
            for x in (identity_rejected or [])
        ],
        "channels": [dataclasses.asdict(item) for item in items]
    }


def merge_fresh_probe_reports(
    selected: list[Candidate], current_suxuang_urls: set[str] | None = None
) -> list[Candidate]:
    by_endpoint = {
        (item.key, item.url.split("|", 1)[0], tuple(sorted(item.headers.items()))): item
        for item in selected
    }
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
    probe_paths = (ROOT / "reports" / "probes").glob("*.json") if (ROOT / "reports" / "probes").exists() else []
    for path in probe_paths:
        report = load_json(path, {})
        try:
            generated = dt.datetime.fromisoformat(report.get("generated_at", ""))
        except ValueError:
            continue
        if generated < cutoff:
            continue
        for raw in report.get("channels", []):
            try:
                item = Candidate(**{k: v for k, v in raw.items() if k in Candidate.__dataclass_fields__})
            except TypeError:
                continue
            if item.source in RETIRED_UPSTREAM_SOURCES:
                continue
            if (
                item.source == "suxuang/myIPTV"
                and current_suxuang_urls is not None
                and item.url not in current_suxuang_urls
            ):
                continue
            if confirmed_identity_mismatch(item):
                continue
            # Do not let reports created before visual checking was enabled
            # reintroduce an unchecked source into the current playlist.
            if item.content_identity_status in {"not_checked", "not_required", "unavailable"}:
                continue
            if item.name.upper().startswith("CCTV") and item.content_identity_status not in {"matched", "source_verified"}:
                continue
            marker = (item.key, item.url.split("|", 1)[0], tuple(sorted(item.headers.items())))
            current = by_endpoint.get(marker)
            if item.key and item.video_ok and (current is None or item.score > current.score):
                by_endpoint[marker] = item
    return sorted(by_endpoint.values(), key=lambda x: (x.group, x.name, x.url))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--node", default=os.environ.get("APTV_PROBE_NODE", "github-default"))
    parser.add_argument("--probe-only", metavar="PATH")
    args = parser.parse_args()
    config = load_json(ROOT / "config" / "upstreams.json", {})
    history_doc = load_json(ROOT / "data" / "history.json", {"version": 1, "streams": {}})
    candidates = collect_candidates(config)
    selected, probed = select_streams(candidates, config, history_doc.get("streams", {}))
    visual_hints = load_json(ROOT / "config" / "channel_identity_hints.json", {})
    manually_verified = visual_hints.get("manually_verified_cctv_urls", {})
    for item in candidates:
        match = re.match(r"^CCTV[- ]?(\d{1,2})(\+|K)?", item.name.strip(), re.I)
        channel_id = "CCTV" + match.group(1) + (match.group(2) or "").upper() if match else ""
        if (
            channel_id
            and item.url.split("|", 1)[0] in manually_verified.get(channel_id, [])
            and not item.identity_reason
        ):
            selected_match = next((
                candidate for candidate in selected
                if candidate.key == item.key
                and candidate.url.split("|", 1)[0] == item.url.split("|", 1)[0]
            ), None)
            if selected_match:
                if selected_match.content_identity_status != "mismatch":
                    selected_match.content_identity_status = "matched"
                    selected_match.content_identity_reason = "source URL is manually verified for this CCTV channel"
                continue
            if not item.basic_ok:
                basic_probe(item, int(config["request_timeout_seconds"]))
            if item.basic_ok:
                item.content_identity_status = "matched"
                item.content_identity_reason = "source URL is manually verified for this CCTV channel"
                item.score = history_score(item, history_doc.get("streams", {}))
                selected.append(item)
    selected = unique_playback_urls(selected)
    # A channel's primary frame check does not establish the identity of its
    # backup URLs. Probe each retained URL separately and remove only sources
    # with a positive channel mismatch; undecodable-but-reachable streams remain
    # available and are marked as unconfirmed below.
    pending_visual = [item for item in selected if item.video_probe_attempts == 0]
    if pending_visual:
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(lambda candidate: ffprobe(candidate, int(config["request_timeout_seconds"]), None), pending_visual))
    for item in selected:
        if (
            item.basic_ok
            and item.content_identity_status in {"not_checked", "unavailable", "unreadable"}
            and not confirmed_identity_mismatch(item)
        ):
            item.content_identity_status = "source_verified"
            item.content_identity_reason = "upstream label and reachable media; frame identity inconclusive"
    selected_keys = {x.key for x in selected}
    disabled_channels: list[Candidate] = []
    seen_disabled_keys: set[str] = set()
    for item in candidates:
        if item.key and item.key not in selected_keys and item.key not in seen_disabled_keys:
            seen_disabled_keys.add(item.key)
            disabled_channels.append(item)
    for item in selected + disabled_channels:
        item.group = canonical_group(item)
    selected.sort(key=playlist_sort_key)
    disabled_channels.sort(key=playlist_sort_key)
    identity_rejected = [
        item for item in candidates
        if confirmed_identity_mismatch(item)
    ]
    report = report_for(selected, len(candidates), args.node, disabled_channels, identity_rejected)
    if args.probe_only:
        atomic_json(ROOT / args.probe_only, report)
        print(f"probe-only channels={len(selected)}")
        return 0
    current_suxuang_urls = {
        item.url for item in candidates if item.source == "suxuang/myIPTV"
    }
    selected = unique_playback_urls(admit_catalog_channels(
        merge_fresh_probe_reports(selected, current_suxuang_urls)
    ))
    selected = screen_selected_placeholders(selected, int(config["request_timeout_seconds"]))
    # Promote reachable CCTV candidates whose only missing evidence is a
    # decoded frame. This also covers secondary URLs retained as backups.
    for item in selected:
        if (
            re.match(r"^CCTV[- ]?\d{1,2}\+?", item.name.strip(), re.I)
            and item.basic_ok
            and not confirmed_identity_mismatch(item)
            and item.content_identity_status in {"not_checked", "unavailable", "unreadable"}
        ):
            item.content_identity_status = "source_verified"
            item.content_identity_reason = (
                "upstream channel label and reachable stream; visual identity inconclusive"
            )
    selected = [
        item for item in selected
        if not confirmed_identity_mismatch(item)
        and item.placeholder_status != "confirmed_placeholder"
        and item.content_identity_status not in {"not_checked", "unavailable"}
        and (
            not item.name.upper().startswith("CCTV")
            or item.content_identity_status in {"matched", "source_verified"}
        )
    ]
    identity_verified_urls = {
        (item.key, item.url.split("|", 1)[0])
        for item in candidates
        if not item.identity_reason
        or (
            re.match(r"^CCTV[- ]?\d{1,2}\+?", item.name.strip(), re.I)
            and not confirmed_identity_mismatch(item)
        )
    }
    selected = [
        item for item in selected
        if (item.key, item.url.split("|", 1)[0]) in identity_verified_urls
    ]
    selected_identities = {(x.key, x.url.split("|", 1)[0]) for x in selected}
    selected_keys = {x.key for x in selected}
    disabled_channels = []
    seen_disabled_keys = set()
    for item in candidates:
        if item.key and item.key not in selected_keys and item.key not in seen_disabled_keys:
            seen_disabled_keys.add(item.key)
            disabled_channels.append(item)
    probe_status: dict[str, bool] = {}
    for item in probed:
        probe_status[item.url] = probe_status.get(item.url, False) or item.basic_ok
    playlist_disabled: list[Candidate] = []
    for item in candidates:
        if not item.key or (item.key, item.url.split("|", 1)[0]) in selected_identities:
            continue
        if item.placeholder_status == "confirmed_placeholder":
            continue
        if confirmed_identity_mismatch(item):
            # Wrong-channel records are removed from the playlist entirely;
            # retaining them as commented alternatives still invites use.
            continue
        if item.identity_reason:
            item.reason = f"identity check: {item.identity_reason}"
        elif item.content_identity_status in {"not_checked", "unavailable"}:
            item.reason = "visual identity not checked (no decoded frame)"
        elif item.url not in probe_status:
            item.reason = "not probed (candidate limit)"
        elif not probe_status[item.url]:
            item.reason = "probe failed"
        elif item.video_probe_attempts and not item.video_ok:
            item.reason = f"FFmpeg {item.video_probe_status}"
        else:
            item.reason = "not selected (slower or lower rank)"
        playlist_disabled.append(item)
    for item in selected + playlist_disabled + disabled_channels:
        item.group = canonical_group(item)
    # Fresh probe reports can reintroduce rows carrying stale, inconsistent
    # logo URLs. Resolve logos only after the final active/disabled sets exist
    # so every row for a channel (including commented candidates) is identical.
    apply_channel_logos(selected + playlist_disabled + disabled_channels)
    missing_logo_keys = {
        item.key for item in selected + playlist_disabled
        if not item.logo.startswith(("http://", "https://"))
    }
    if missing_logo_keys:
        print(f"excluded_channels_without_logo={len(missing_logo_keys)}")
        selected = [item for item in selected if item.key not in missing_logo_keys]
        playlist_disabled = [item for item in playlist_disabled if item.key not in missing_logo_keys]
        disabled_channels = [item for item in disabled_channels if item.key not in missing_logo_keys]
    selected.sort(key=playlist_sort_key)
    playlist_disabled.sort(key=playlist_sort_key)
    disabled_channels.sort(key=playlist_sort_key)
    minimum = int(config["minimum_output_channels"])
    output_channel_count = len({item.key for item in selected})
    if output_channel_count < minimum:
        print(f"error: only {output_channel_count} channels passed; minimum is {minimum}", file=sys.stderr)
        return 2
    update_history(history_doc, probed, int(config["history_retention_days"]))
    atomic_json(ROOT / "data" / "history.json", history_doc)
    identity_rejected = [
        item for item in candidates
        if confirmed_identity_mismatch(item)
    ]
    atomic_json(
        ROOT / "reports" / "latest.json",
        report_for(selected, len(candidates), args.node, disabled_channels, identity_rejected),
    )
    write_playlists(ROOT, selected, playlist_disabled, playlist_sort_key)
    print(
        f"published_channels={len(selected)} disabled_candidates={len(playlist_disabled)} "
        f"disabled_channels={len(disabled_channels)} identity_rejected={len(identity_rejected)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
