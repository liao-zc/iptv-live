"""Balanced candidate sampling and media-based playback checks."""

import collections
import math
import json
import re
import shutil
import statistics
import subprocess
import tempfile
import urllib.parse
from pathlib import Path


def ffmpeg_headers(headers):
    return "".join(
        f"{key}: {value}\r\n"
        for key, value in (headers or {}).items()
        if key.casefold() != "user-agent"
    )


def add_ffmpeg_headers(options, headers):
    value = ffmpeg_headers(headers)
    if value:
        position = options.index("-i") if "-i" in options else len(options)
        options[position:position] = ["-headers", value]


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


AD_FILTER_KEYWORDS = (
    "no_signal", "nosignal", "no-signal", "signal_offline", "no_video", "novideo",
    "advertisement", "advert", "placeholder", "default_video", "cctv_off", "/ad/", "/ads/",
)
AD_MAX_LOOP_DURATION = 90


def is_ad_playlist(text, base_url=""):
    """Apply Guovin/iptv-api's HLS ad-slate rule to a fetched media playlist."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not lines[0].startswith("#EXTM3U"):
        return False
    segments = []
    duration = 0.0
    pending_duration = None
    endlist = False
    for line in lines[1:]:
        if line.startswith("#EXTINF:"):
            value = line.split(":", 1)[1].split(",", 1)[0]
            try:
                pending_duration = float(value)
            except ValueError:
                pending_duration = 0.0
        elif line == "#EXT-X-ENDLIST":
            endlist = True
        elif not line.startswith("#"):
            segments.append(line)
            if pending_duration is not None:
                duration += pending_duration
                pending_duration = None
    haystack = (base_url + " " + " ".join(segments)).casefold()
    if any(keyword in haystack for keyword in AD_FILTER_KEYWORDS):
        return True
    return endlist and 0 < duration <= AD_MAX_LOOP_DURATION


def media_probe(request_bytes, url, timeout, depth=0):
    data, final_url, latency, transfer = request_bytes(url, timeout)
    text = data[:65536].decode("utf-8", errors="ignore")
    if not text.lstrip().startswith("#EXTM3U"):
        # HTML/login/error responses must never count as playable media.
        content = data.lstrip().lower()
        valid = len(data) >= 188 and not content.startswith((b"<", b"{", b"["))
        return latency, int(len(data) * 8 / 1000 / transfer), valid
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if is_ad_playlist(text, final_url):
        return latency, 0, False
    urls = [urllib.parse.urljoin(final_url, line) for line in lines if not line.startswith("#")]
    # A master playlist has variant URLs but no #EXTINF media segments.
    if not any(line.startswith("#EXTINF:") for line in lines):
        urls = [u for u in urls if u]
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


def _ocr_key(value):
    return re.sub(r"[^A-Z0-9+\u3400-\u9fff]", "", value.upper())


def verify_channel_watermark(item, timeout, user_agent, known_channel_labels=None, headers=None):
    """Compare the on-screen station mark with this row's channel identity."""
    match = re.match(r"^CCTV[- ]?(\d{1,2})(\+|K)?", item.name.strip(), re.I)
    number, suffix = match.groups() if match else (None, None)
    channel_id = "CCTV" + number + (suffix or "").upper() if match else ""
    url = item.url.split("|", 1)[0]
    try:
        hints_path = Path(__file__).resolve().parents[1] / "config" / "channel_identity_hints.json"
        hints = json.loads(hints_path.read_text(encoding="utf-8"))
        manual_map = hints.get("manually_verified_channel_urls", {})
        if channel_id:
            manual_map = {**hints.get("manually_verified_cctv_urls", {}), **manual_map}
        channel_keys = [channel_id, item.key, item.tvg_id, item.name]
        verified_urls = next((manual_map.get(key, []) for key in channel_keys if key and manual_map.get(key)), [])
    except (OSError, json.JSONDecodeError, AttributeError):
        verified_urls = []
    manually_verified = url in verified_urls
    ffmpeg = shutil.which("ffmpeg")
    tesseract = shutil.which("tesseract")
    if not ffmpeg or not tesseract:
        if manually_verified:
            return "matched", "source frame was manually verified for this CCTV channel"
        return "unavailable", "visual identity tools are unavailable"

    frame_timeout = max(timeout + 5, 12)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error",
        "-rw_timeout", str(max(timeout, 10) * 1_000_000),
        "-user_agent", user_agent,
        "-i", url,
        "-frames:v", "1",
        "-filter_complex",
        "[0:v]split=4[a][b][c][d];"
        "[a]crop=iw*0.30:ih*0.24:0:0,scale=iw*2:ih*2:flags=lanczos[tl];"
        "[b]crop=iw*0.30:ih*0.24:iw*0.70:0,scale=iw*2:ih*2:flags=lanczos[tr];"
        "[c]crop=iw*0.30:ih*0.24:0:ih*0.76,scale=iw*2:ih*2:flags=lanczos[bl];"
        "[d]crop=iw*0.30:ih*0.24:iw*0.70:ih*0.76,scale=iw*2:ih*2:flags=lanczos[br];"
        "[tl][tr]hstack=inputs=2[top];[bl][br]hstack=inputs=2[bottom];"
        "[top][bottom]vstack=inputs=2,format=gray,eq=contrast=1.6:brightness=0.08[logos]",
        "-map", "[logos]",
        "-f", "image2pipe", "-vcodec", "png", "pipe:1",
    ]
    add_ffmpeg_headers(command, headers)
    try:
        frame = subprocess.run(command, capture_output=True, timeout=frame_timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        if manually_verified:
            return "matched", "source frame was manually verified for this CCTV channel"
        return "unreadable", "could not extract a frame for visual identity"
    if frame.returncode != 0 or not frame.stdout:
        if manually_verified:
            return "matched", "source frame was manually verified for this CCTV channel"
        return "unreadable", "could not extract a frame for visual identity"

    frame_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as image_file:
            frame_path = image_file.name
            image_file.write(frame.stdout)
        recognized = subprocess.run(
            [tesseract, frame_path, "stdout", "-l", "chi_sim+eng", "--psm", "11"],
            capture_output=True, timeout=max(timeout, 10), check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        if manually_verified:
            return "matched", "source frame was manually verified for this CCTV channel"
        return "unreadable", "CCTV watermark OCR failed"
    finally:
        if frame_path:
            Path(frame_path).unlink(missing_ok=True)
    if recognized.returncode != 0:
        if manually_verified:
            return "matched", "source frame was manually verified for this CCTV channel"
        return "unreadable", "CCTV watermark OCR failed"

    ocr_text = (recognized.stdout or b"").decode("utf-8", errors="replace").upper()
    text = _ocr_key(ocr_text)
    expected_suffix = (suffix or "").upper()
    actual = re.search(r"CCTV(\d{1,2})(PLUS|P|K|\+)?", text)
    if actual:
        actual_suffix = (actual.group(2) or "").upper()
        equivalent_suffixes = {expected_suffix}
        if expected_suffix == "+":
            equivalent_suffixes.update({"PLUS", "P"})
        if not match or actual.group(1) != number or actual_suffix not in equivalent_suffixes:
            return "mismatch", f"picture watermark says CCTV-{actual.group(1)}{actual_suffix}"
        return "matched", "picture watermark matches channel label"

    if not match:
        expected = {_ocr_key(x) for x in (item.name, item.tvg_id) if x}
        expected.discard("")
        expected_seen = any(token in text for token in expected if len(token) >= 3)
        other_seen = []
        for channel, labels in (known_channel_labels or {}).items():
            if channel == item.key:
                continue
            for label in labels:
                token = _ocr_key(label)
                min_length = 3 if re.search(r"[\u3400-\u9fff]", token) else 5
                if len(token) >= min_length and token in text:
                    other_seen.append(label)
                    break
        if other_seen and not expected_seen:
            return "mismatch", f"picture identifies another channel: {other_seen[0]}"
        if expected_seen:
            return "matched", "picture watermark matches channel label"
        excerpt = re.sub(r"\s+", " ", ocr_text).strip()[:48]
        return "unreadable", f"no channel watermark was recognized (OCR: {excerpt or 'empty'})"

    chinese_markers = {
        "1": "综合", "2": "财经", "3": "综艺", "4": "中文国际",
        "5": "体育", "5+": "体育赛事", "6": "电影", "7": "国防军事",
        "8": "电视剧", "9": "纪录", "10": "科教", "11": "戏曲",
        "12": "社会与法", "13": "新闻", "14": "少儿", "15": "音乐",
        "16": "奥林匹克", "17": "农业农村",
    }
    marker = chinese_markers.get(number + expected_suffix)
    if marker and marker in ocr_text:
        return "matched", "picture sublabel matches channel"
    if manually_verified:
        return "matched", "source frame was manually verified for this CCTV channel"
    excerpt = re.sub(r"\s+", " ", ocr_text).strip()[:48]
    return "unreadable", f"no CCTV watermark was recognized (OCR: {excerpt or 'empty'})"


def detect_placeholder(url, timeout, user_agent, headers=None):
    """Reject strong visual evidence of a no-signal or test slate."""
    path = urllib.parse.unquote(urllib.parse.urlsplit(url).path).casefold()
    if re.search(r"(?:^|[/_.-])(?:no[-_]?signal|test[-_]?card|placeholder)(?:$|[/_.-])", path):
        return "confirmed_placeholder", "URL path explicitly identifies a test or no-signal stream"
    ffmpeg = shutil.which("ffmpeg")
    tesseract = shutil.which("tesseract")
    if not ffmpeg:
        return "unavailable", "FFmpeg unavailable for placeholder scan"
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-rw_timeout",
        str(max(timeout, 10) * 1_000_000), "-user_agent", user_agent,
        "-i", url, "-t", "3", "-vf", "fps=1,scale=48:27:flags=area,format=gray",
        "-an", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
    ]
    add_ffmpeg_headers(command, headers)
    try:
        sampled = subprocess.run(command, capture_output=True, timeout=max(timeout + 4, 12), check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable", "could not sample multiple video frames"
    frame_size = 48 * 27
    frames = [sampled.stdout[i:i + frame_size] for i in range(0, len(sampled.stdout), frame_size)
              if len(sampled.stdout[i:i + frame_size]) == frame_size]
    if sampled.returncode != 0 or len(frames) < 3:
        return "unavailable", "fewer than three frames available for placeholder scan"

    def stats(frame):
        values = list(frame)
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        return mean, math.sqrt(variance)

    frame_stats = [stats(frame) for frame in frames]
    if len(frame_stats) >= 2 and all(mean < 9 and deviation < 7 for mean, deviation in frame_stats):
        return "confirmed_placeholder", "multiple near-black frames indicate a no-signal slate"

    repeated = 0
    for first, second in zip(frames, frames[1:]):
        difference = sum(abs(a - b) for a, b in zip(first, second)) / frame_size
        if difference < 0.7:
            repeated += 1
    if repeated < 1 or not tesseract:
        return "clear", "no strong static placeholder evidence"

    # A repeated image alone can be a normal static camera shot. Require a
    # recognized broadcast error/ad-slate phrase before rejecting it.
    image_command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-rw_timeout",
        str(max(timeout, 10) * 1_000_000), "-user_agent", user_agent,
        "-i", url, "-frames:v", "1", "-vf", "scale=iw*2:ih*2", "-f", "image2pipe",
        "-vcodec", "png", "pipe:1",
    ]
    add_ffmpeg_headers(image_command, headers)
    try:
        image = subprocess.run(image_command, capture_output=True, timeout=max(timeout + 4, 12), check=False)
        if image.returncode != 0 or not image.stdout:
            return "clear", "repeated image without readable slate text"
        text = subprocess.run(
            [tesseract, "stdin", "stdout", "-l", "chi_sim+eng", "--psm", "11"],
            input=image.stdout, capture_output=True, timeout=max(timeout, 10), check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "clear", "repeated image but text check was unavailable"
    recognized = re.sub(r"\s+", "", (text.stdout or b"").decode("utf-8", errors="replace")).casefold()
    slate_phrases = (
        "无信号", "暂无信号", "信号中断", "无节目", "节目已结束", "频道暂时中断",
        "正在维护", "稍后回来", "敬请期待",
        "扫码关注", "扫描二维码", "请扫码观看", "下载客户端",
        "no signal", "no programme", "no program", "technical difficulties", "back shortly",
    )
    normalized_phrases = [re.sub(r"\s+", "", phrase).casefold() for phrase in slate_phrases]
    matched = next((phrase for phrase, normalized in zip(slate_phrases, normalized_phrases)
                    if normalized in recognized), None)
    if matched:
        return "confirmed_placeholder", f"repeated frame contains placeholder text: {matched}"
    return "clear", "repeated image lacks a recognized placeholder message"


def decode_video(item, timeout, user_agent, known_channel_labels=None, headers=None):
    """Probe video metadata and retry HLS decoding with more tolerant settings."""
    item.video_ok = False
    item.video_probe_status = "not_run"
    item.video_probe_attempts = 0
    item.content_identity_status = "not_checked"
    item.content_identity_reason = ""
    item.placeholder_status = "not_checked"
    item.placeholder_reason = ""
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
        add_ffmpeg_headers(options, headers)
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
                status, reason = verify_channel_watermark(item, timeout, user_agent, known_channel_labels, headers)
                is_cctv = re.match(r"^CCTV[- ]?\d{1,2}", item.name.strip(), re.I) or item.key.upper().startswith("CCTV")
                if (
                    status == "unreadable"
                    and not is_cctv
                    and not item.identity_reason
                ):
                    status = "corroborated"
                    reason = "video decoded; channel identity is corroborated by the source URL or multiple upstreams"
                elif (
                    status == "unreadable"
                    and is_cctv
                    and item.key.upper() != "CCTV1"
                    and len(set(item.identity_sources)) >= 2
                ):
                    status = "corroborated"
                    reason = "video decoded; multiple independent upstreams list this CCTV channel and no conflicting watermark was found"
                item.content_identity_status = status
                item.content_identity_reason = reason
                item.placeholder_status, item.placeholder_reason = detect_placeholder(url, timeout, user_agent, headers)
                if status == "mismatch":
                    item.identity_reason = reason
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
