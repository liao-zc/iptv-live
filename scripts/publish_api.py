"""Publish staged files through the GitHub Git Data API.

Self-hosted runners on mainland networks can reach api.github.com while direct
git push to github.com is unreliable. This keeps the validated playlist publish
step working without depending on git push.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API_VERSION = "2022-11-28"
BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"


def api_request(method: str, path: str, token: str, payload=None, attempts: int = 5):
    base = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": "iptv-live-publisher",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    last_error = ""
    for attempt in range(1, attempts + 1):
        request = urllib.request.Request(
            f"{base}{path}", data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            if exc.code in (409, 422, 429, 500, 502, 503, 504) and attempt < attempts:
                last_error = f"HTTP {exc.code}: {detail}"
                time.sleep(min(2 ** attempt, 15))
                continue
            raise RuntimeError(f"{method} {path} failed: HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt < attempts:
                last_error = str(exc)
                time.sleep(min(2 ** attempt, 15))
                continue
            raise RuntimeError(f"{method} {path} failed: {exc}") from exc
    raise RuntimeError(f"{method} {path} failed: {last_error}")


def staged_paths() -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "-z"],
        check=True,
        stdout=subprocess.PIPE,
    )
    return [
        item.decode("utf-8")
        for item in result.stdout.split(b"\0")
        if item
    ]


def collect_paths(arguments: list[str]) -> list[str]:
    paths: set[str] = set()
    for argument in arguments:
        local = Path(argument)
        if local.is_dir():
            paths.update(str(item.as_posix()) for item in local.rglob("*") if item.is_file())
        elif local.is_file():
            paths.add(local.as_posix())
        else:
            print(f"Skipping missing path: {argument}", file=sys.stderr)
    return sorted(paths)


def build_tree_entries(repo: str, token: str, paths: list[str]) -> list[dict]:
    entries: list[dict] = []
    for path in paths:
        local = Path(path)
        if local.exists() and local.is_file():
            content = base64.b64encode(local.read_bytes()).decode("ascii")
            blob = api_request(
                "POST",
                f"/repos/{repo}/git/blobs",
                token,
                {"content": content, "encoding": "base64"},
            )
            entries.append(
                {"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]}
            )
        else:
            entries.append(
                {"path": path, "mode": "100644", "type": "blob", "sha": None}
            )
    return entries


def publish(repo: str, token: str, branch: str, message: str, paths: list[str]) -> str:
    entries = build_tree_entries(repo, token, paths)
    for attempt in range(1, 4):
        ref = api_request("GET", f"/repos/{repo}/git/ref/heads/{branch}", token)
        base_sha = ref["object"]["sha"]
        base_commit = api_request("GET", f"/repos/{repo}/git/commits/{base_sha}", token)
        base_tree = base_commit["tree"]["sha"]
        tree = api_request(
            "POST",
            f"/repos/{repo}/git/trees",
            token,
            {"base_tree": base_tree, "tree": entries},
        )
        commit = api_request(
            "POST",
            f"/repos/{repo}/git/commits",
            token,
            {
                "message": message,
                "tree": tree["sha"],
                "parents": [base_sha],
                "author": {"name": BOT_NAME, "email": BOT_EMAIL},
            },
        )
        try:
            updated = api_request(
                "PATCH",
                f"/repos/{repo}/git/refs/heads/{branch}",
                token,
                {"sha": commit["sha"], "force": False},
            )
        except RuntimeError as exc:
            if attempt < 3 and ("HTTP 409" in str(exc) or "HTTP 422" in str(exc)):
                time.sleep(3 * attempt)
                continue
            raise
        return updated["object"]["sha"]
    raise RuntimeError("publish failed after retries")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--message", default="chore: aggregate and validate APTV streams")
    parser.add_argument("--branch", default=os.environ.get("GITHUB_REF_NAME", "main"))
    parser.add_argument(
        "paths",
        nargs="*",
        help="files or directories to publish; defaults to staged git paths",
    )
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not token or not repo:
        raise SystemExit("GITHUB_TOKEN and GITHUB_REPOSITORY are required")

    paths = collect_paths(args.paths) if args.paths else staged_paths()
    if not paths:
        print("No changes to publish.")
        return 0

    sha = publish(repo, token, args.branch, args.message, paths)
    print(f"Published {len(paths)} changed files to {repo}@{args.branch}: {sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())