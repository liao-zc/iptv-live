"""Balanced candidate sampling and media-based playback checks."""

import collections
import json
import shutil
import statistics
import subprocess
import urllib.parse


def balanced_candidates(values, limit):
    """Round-robin sources so a large old registry cannot exclude a new feed."""
    buckets = collections.OrderedDict()
    for value in values:
        buckets.setdefault(value.source, collections.deque()).append(value)
    result = []
    while buckets and len(result) < limit:
        for source in list(buckets):
            result.append(buckets[source].popleft())
            if not buckets[source]:
                del buckets[source]
            if len(result) >= limit:
                break
    return result


def media_probe(request_bytes, url, timeout, depth=0):
    data, final_url, latency, transfer = request_bytes(url, timeout)
    text = data[:65536].decode("utf-8", errors="ignore")
    if not text.lstrip().startswith("#EXTM3U"):
        # HTML/login/error responses must never count as playable media.
        content = data.lstrip().lower()
        valid = len(data) >= 188 and not content.startswith((b"<", b"{", b"["))
        return latency, int(len(data) * 8 / 1000 / transfer), valid
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if "#EXT-X-ENDLIST" in text:
        return latency, 0, False
    urls = [urllib.parse.urljoin(final_url, line) for line in lines if not line.startswith("#")]
    if not urls:
        return latency, 0, False
    if any(line.startswith("#EXT-X-STREAM-INF") for line in lines):
        if depth >= 3:
            return latency, 0, False
        child_latency, speed, valid = media_probe(request_bytes, urls[0], timeout, depth + 1)
        return latency + child_latency, speed, valid
    # Measure two recent complete segments, not the tiny manifest response.
    speeds = []
    for segment_url in urls[-2:]:
        segment, _, first_byte, elapsed = request_bytes(segment_url, timeout)
        if len(segment) < 188 or segment.lstrip().lower().startswith((b"<", b"{", b"[")):
            return latency + first_byte, 0, False
        latency = max(latency, first_byte)
        speeds.append(int(len(segment) * 8 / 1000 / elapsed))
    return latency, int(statistics.median(speeds)), True


def decode_video(item, timeout, user_agent):
    """Probe video metadata and retry HLS decoding with more tolerant settings."""
    item.video_ok = False
    item.video_probe_status = "not_run"
    item.video_probe_attempts = 0
    probe = shutil.which("ffprobe")
    decoder = shutil.which("ffmpeg")
    if not probe or not decoder:
        item.video_probe_status = "tools_missing"
        return item
    url = item.url.split("|", 1)[0]
    # Larger analysis windows help with live playlists whose first segments do
    # not contain codec headers or a keyframe. Reconnect only on transient HTTP
    # and network errors; permanent 4xx responses should fail promptly.
    profiles = [
        {
            "name": "standard",
            "probe_size": "5M",
            "analyze_duration": "5M",
            "reconnect": False,
        },
        {
            "name": "hls_retry",
            "probe_size": "20M",
            "analyze_duration": "20M",
            "reconnect": True,
        },
    ]
    probe_timeout = max(timeout + 3, 10)
    decode_timeout = max(timeout + 5, 12)

    def input_options(profile):
        options = [
            "-rw_timeout", str(max(timeout, 10) * 1_000_000),
            "-user_agent", user_agent,
            "-probesize", profile["probe_size"],
            "-analyzeduration", profile["analyze_duration"],
        ]
        if profile["reconnect"]:
            options.extend([
                "-reconnect", "1",
                "-reconnect_streamed", "1",
                "-reconnect_delay_max", "2",
                "-reconnect_on_network_error", "1",
                "-reconnect_on_http_error", "5xx,408,429",
            ])
        return options

    def failure_kind(stderr, default):
        message = (stderr or "").lower()
        for code in (401, 403, 404, 410, 429, 500, 502, 503, 504):
            if f"http error {code}" in message or f"server returned {code}" in message:
                return f"http_{code}"
        if "timed out" in message or "timeout" in message:
            return "network_timeout"
        if "invalid data found" in message or "not a valid" in message:
            return "invalid_media_data"
        if "could not find codec parameters" in message:
            return "codec_parameters_missing"
        return default

    try:
        videos = []
        last_probe_failure = "ffprobe_failed"
        for profile in profiles:
            item.video_probe_attempts += 1
            try:
                result = subprocess.run(
                    [probe, "-v", "error", *input_options(profile),
                     "-show_entries", "stream=codec_type,width,height", "-of", "json", url],
                    capture_output=True, text=True, timeout=probe_timeout, check=False,
                )
            except subprocess.TimeoutExpired:
                last_probe_failure = "ffprobe_timeout"
                continue
            try:
                streams = json.loads(result.stdout or "{}").get("streams", [])
            except ValueError:
                streams = []
            videos = [s for s in streams if s.get("codec_type") == "video"]
            if videos:
                break
            last_probe_failure = failure_kind(result.stderr, "no_video_stream" if not result.returncode else "ffprobe_failed")
        if not videos:
            item.video_probe_status = last_probe_failure
            return item
        item.width = max(int(s.get("width") or 0) for s in videos)
        item.height = max(int(s.get("height") or 0) for s in videos)
        last_decode_failure = "ffmpeg_decode_failed"
        for profile in profiles:
            item.video_probe_attempts += 1
            decode_options = [decoder, "-v", "error", *input_options(profile)]
            if profile["reconnect"]:
                decode_options.extend(["-fflags", "+discardcorrupt+genpts", "-err_detect", "ignore_err"])
            try:
                decoded = subprocess.run(
                    [*decode_options, "-i", url, "-map", "0:v:0", "-an", "-frames:v", "1",
                     "-progress", "pipe:1", "-nostats", "-f", "null", "-"],
                    capture_output=True, text=True, timeout=decode_timeout, check=False,
                )
            except subprocess.TimeoutExpired:
                last_decode_failure = "ffmpeg_timeout"
                continue
            frames = [
                int(line.split("=", 1)[1]) for line in decoded.stdout.splitlines()
                if line.startswith("frame=") and line.split("=", 1)[1].isdigit()
            ]
            if decoded.returncode == 0 and frames and max(frames) >= 1:
                item.video_ok = True
                item.video_probe_status = "passed_retry" if profile["reconnect"] else "passed"
                return item
            last_decode_failure = failure_kind(decoded.stderr, "no_video_frames" if not frames else "ffmpeg_decode_failed")
        item.video_probe_status = last_decode_failure
    except (OSError, ValueError):
        item.video_ok = False
        item.video_probe_status = "probe_error"
    return item


def select_decoded(values, validate, quality, score):
    """Pick the fastest validated source, using stability score to break ties."""
    ordered = sorted(values, key=lambda item: (-item.speed_kbps, item.latency_ms, -item.score))
    for candidate in ordered:
        validate(candidate)
        if quality(candidate):
            candidate.score = score(candidate)
            return candidate
    return None
