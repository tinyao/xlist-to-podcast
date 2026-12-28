#!/usr/bin/env python3
"""Upload a local file to Aliyun OSS with the REST API and verify the public URL.

Reads OSS_ACCESS_KEY_ID and OSS_ACCESS_KEY_SECRET from the environment.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import os
import sys
import urllib.error
import urllib.request
from email.utils import formatdate
from pathlib import Path

DEFAULT_BUCKET = "xlist-podcast"
DEFAULT_ENDPOINT = "oss-cn-beijing.aliyuncs.com"


def credentials() -> tuple[str, str]:
    access_id = os.environ.get("OSS_ACCESS_KEY_ID", "").strip()
    secret = os.environ.get("OSS_ACCESS_KEY_SECRET", "").strip()
    if not access_id or not secret:
        raise SystemExit("OSS_ACCESS_KEY_ID and OSS_ACCESS_KEY_SECRET must be set")
    return access_id, secret


def public_url(bucket: str, endpoint: str, key: str) -> str:
    return f"https://{bucket}.{endpoint}/{key.lstrip('/')}"


def sign(secret: str, method: str, content_type: str, date: str, bucket: str, key: str) -> str:
    canonical = f"/{bucket}/{key.lstrip('/')}"
    string_to_sign = f"{method}\n\n{content_type}\n{date}\n{canonical}"
    digest = hmac.new(secret.encode("utf-8"), string_to_sign.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


def authorized_request(
    method: str,
    url: str,
    *,
    bucket: str,
    key: str,
    data: bytes | None = None,
    content_type: str = "",
) -> urllib.request.Request:
    access_id, secret = credentials()
    date = formatdate(usegmt=True)
    signature = sign(secret, method, content_type, date, bucket, key)
    headers = {
        "Date": date,
        "Authorization": f"OSS {access_id}:{signature}",
    }
    if content_type:
        headers["Content-Type"] = content_type
    return urllib.request.Request(url, data=data, headers=headers, method=method)


def object_exists(bucket: str, endpoint: str, key: str) -> bool:
    url = public_url(bucket, endpoint, key)
    request = authorized_request("HEAD", url, bucket=bucket, key=key)
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            return 200 <= resp.status < 300
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        raise


def content_type_for(path: Path) -> str:
    suffix = path.suffix.lower()
    return {
        ".mp3": "audio/mpeg",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
    }.get(suffix, "application/octet-stream")


def verify_public(url: str, expected: bytes) -> dict:
    request = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(request, timeout=60) as resp:
        body = resp.read()
        status = resp.status
    md5 = hashlib.md5(body).hexdigest()
    expected_md5 = hashlib.md5(expected).hexdigest()
    if status != 200:
        raise SystemExit(f"public GET {url} returned {status}")
    if len(body) != len(expected) or md5 != expected_md5:
        raise SystemExit(
            f"public GET mismatch: status={status} bytes={len(body)} md5={md5} "
            f"expected_bytes={len(expected)} expected_md5={expected_md5}"
        )
    return {"status": status, "bytes": len(body), "md5": md5, "url": url}


def upload_file(
    local_path: Path,
    key: str,
    *,
    overwrite: bool = False,
    bucket: str | None = None,
    endpoint: str | None = None,
) -> dict:
    bucket = bucket or os.environ.get("OSS_BUCKET_NAME") or DEFAULT_BUCKET
    endpoint = endpoint or os.environ.get("OSS_ENDPOINT") or DEFAULT_ENDPOINT
    payload = local_path.read_bytes()
    url = public_url(bucket, endpoint, key)
    if object_exists(bucket, endpoint, key) and not overwrite:
        raise SystemExit(f"refusing to overwrite existing object {key}; pass --overwrite")
    content_type = content_type_for(local_path)
    request = authorized_request("PUT", url, bucket=bucket, key=key, data=payload, content_type=content_type)
    with urllib.request.urlopen(request, timeout=120) as resp:
        if resp.status not in (200, 201):
            raise SystemExit(f"OSS PUT failed with HTTP {resp.status}")
    return verify_public(url, payload)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Upload a file to Aliyun OSS and verify the public URL")
    parser.add_argument("--file", required=True)
    parser.add_argument("--key", required=True, help="Object key, e.g. ai-builders/episodes/YYYY-MM-DD/audio.mp3")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--bucket", default=None)
    parser.add_argument("--endpoint", default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    result = upload_file(
        Path(args.file),
        args.key,
        overwrite=args.overwrite,
        bucket=args.bucket,
        endpoint=args.endpoint,
    )
    print(f"uploaded {result['url']} bytes={result['bytes']} md5={result['md5']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
