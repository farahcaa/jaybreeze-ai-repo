#!/usr/bin/env python3
"""Generate the clips for one video by sending each shot to OpenRouter.

Usage:
  python3 request.py projects/i-like/videos/v1             # every shot (each run = a new take)
  python3 request.py projects/i-like/videos/v1 --shot 2    # only shot 2
  python3 request.py projects/i-like/videos/v1 --dry-run   # print the requests, send nothing
  python3 request.py --models                              # list OpenRouter video models

Clips land in <video>/clips/shot-01_take-1.mp4; a log of each request in <video>/requests/.
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from vidlib import Video, load_env

API = "https://openrouter.ai/api/v1"
FAILED = {"failed", "cancelled", "expired"}
POLL_SECONDS = 20
MAX_WAIT_SECONDS = 30 * 60


class ApiError(Exception):
    pass


def api(method: str, url: str, body: dict | None = None, raw: bool = False):
    key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPEN_ROUTER_KEY")
    if not key:
        sys.exit("OPENROUTER_API_KEY is missing. Copy .env.example to .env and paste your key in.")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            payload = r.read()
    except urllib.error.HTTPError as e:
        raise ApiError(f"HTTP {e.code} from {method} {url}: {e.read().decode(errors='replace')}")
    except urllib.error.URLError as e:
        raise ApiError(f"Could not reach OpenRouter: {e.reason}")
    return payload if raw else json.loads(payload)


VIDEO_EXT = {".mp4", ".mov", ".webm", ".m4v"}
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".flac"}


def media_kind(ref: str) -> str:
    ext = os.path.splitext(ref.split("?")[0])[1].lower()
    return "video" if ext in VIDEO_EXT else "audio" if ext in AUDIO_EXT else "image"


def media_url(video: Video, ref: str) -> str:
    """Public URLs pass through; local files are sent as base64 data URLs."""
    if ref.startswith(("http://", "https://", "data:")):
        return ref
    path = video.find_file(ref)
    if not path:
        raise ApiError(f"Reference file not found: {ref} (looked in the video folder, project folder and repo root)")
    mime = mimetypes.guess_type(path.name)[0] or {"video": "video/mp4", "audio": "audio/mpeg"}.get(
        media_kind(ref), "image/jpeg")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def reference_item(video: Video, ref: str) -> dict:
    """input_references entry: image_url, video_url or audio_url depending on the file type."""
    key = f"{media_kind(ref)}_url"
    return {"type": key, key: {"url": media_url(video, ref)}}


def build_request(video: Video, shot: dict) -> dict:
    s = video.settings(shot)
    if not s.get("model"):
        s["model"] = os.environ.get("DEFAULT_MODEL")
    if not s.get("model"):
        raise ApiError("No model set: add one to project.json defaults or DEFAULT_MODEL in .env")

    parts = [shot.get("prompt", "").strip()]
    if video.video.get("concept"):
        parts.append(f"Overall concept: {video.video['concept']}")
    if s.get("style"):
        parts.append(f"Visual style: {s['style']}")
    body = {
        "model": s["model"],
        "prompt": "\n\n".join(p for p in parts if p),
        "duration": Video.generate_duration(shot, s),
    }
    for key in ("aspect_ratio", "resolution", "generate_audio"):
        if s.get(key) is not None:
            body[key] = s[key]

    frames = []
    for field, frame_type in (("first_frame", "first_frame"), ("last_frame", "last_frame")):
        if shot.get(field):
            frames.append({"type": "image_url", "image_url": {"url": media_url(video, shot[field])},
                           "frame_type": frame_type})
    if frames:
        body["frame_images"] = frames

    refs = video.references(shot)
    if refs:
        body["input_references"] = [reference_item(video, r) for r in refs]
    return body


def loggable(body: dict) -> dict:
    """Copy of the request with base64 images shortened so logs stay readable."""
    text = json.dumps(body)
    out = json.loads(text)
    for key in ("frame_images", "input_references"):
        for item in out.get(key, []):
            inner = item[item["type"]]
            if inner["url"].startswith("data:"):
                inner["url"] = f"<base64 {item['type'].removesuffix('_url')}, {len(inner['url'])} chars>"
    return out


def write_log(video: Video, name: str, record: dict) -> None:
    video.requests_dir.mkdir(parents=True, exist_ok=True)
    (video.requests_dir / f"{name}.json").write_text(json.dumps(record, indent=2))


def run(video: Video, shots: list[dict], dry_run: bool) -> None:
    jobs = []  # (shot, take name, record, job)
    for shot in shots:
        sid = shot["id"]
        try:
            body = build_request(video, shot)
        except ApiError as e:
            print(f"[shot {sid}] skipped: {e}")
            continue
        if dry_run:
            print(f"[shot {sid}] would send:\n{json.dumps(loggable(body), indent=2)}\n")
            continue
        take = (video.takes(sid) or [0])[-1] + 1
        name = Video.take_name(sid, take)
        record = {"submitted_at": datetime.now(timezone.utc).isoformat(), "shot": shot, "request": loggable(body)}
        try:
            job = api("POST", f"{API}/videos", body)
        except ApiError as e:
            record["error"] = str(e)
            write_log(video, name, record)
            print(f"[shot {sid}] submit failed: {e}")
            continue
        record["job_id"] = job.get("id")
        write_log(video, name, record)
        print(f"[shot {sid}] submitted as {name} (job {job.get('id')})")
        jobs.append((shot, name, record, job))

    if not jobs:
        return
    print(f"Waiting for {len(jobs)} clip(s). This usually takes 30 seconds to a few minutes...")
    pending = list(jobs)
    started = time.time()
    while pending and time.time() - started < MAX_WAIT_SECONDS:
        time.sleep(POLL_SECONDS)
        for item in list(pending):
            shot, name, record, job = item
            try:
                status = api("GET", job.get("polling_url") or f"{API}/videos/{job['id']}")
            except ApiError as e:
                print(f"[shot {shot['id']}] poll error (will retry): {e}")
                continue
            state = status.get("status")
            if state == "completed":
                try:
                    content = api("GET", status["unsigned_urls"][0], raw=True)
                except (ApiError, KeyError, IndexError) as e:
                    record["error"] = f"download failed: {e}"
                    print(f"[shot {shot['id']}] download failed: {e}")
                else:
                    video.clips_dir.mkdir(parents=True, exist_ok=True)
                    out = video.clips_dir / f"{name}.mp4"
                    out.write_bytes(content)
                    print(f"[shot {shot['id']}] saved {out.relative_to(video.project_dir.parent.parent)}")
                record.update(status=state, usage=status.get("usage"), generation_id=status.get("generation_id"))
                write_log(video, name, record)
                pending.remove(item)
            elif state in FAILED:
                record.update(status=state, error=status.get("error"))
                write_log(video, name, record)
                print(f"[shot {shot['id']}] {state}: {status.get('error')}")
                pending.remove(item)
    for shot, name, record, job in pending:
        print(f"[shot {shot['id']}] still not done after {MAX_WAIT_SECONDS // 60} min (job {job.get('id')}).")


def list_models() -> None:
    data = api("GET", f"{API}/videos/models")
    models = data.get("data", data) if isinstance(data, dict) else data
    for m in models:
        durations = m.get("supported_durations")
        frames = m.get("supported_frame_images")
        print(f"{m.get('id', '?'):45} durations={durations}  frames={frames}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video_dir", nargs="?", help="e.g. projects/i-like/videos/v1")
    parser.add_argument("--shot", type=int, action="append", help="only this shot id (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="show what would be sent, send nothing")
    parser.add_argument("--models", action="store_true", help="list available video models")
    args = parser.parse_args()
    load_env()

    try:
        if args.models:
            return list_models()
        if not args.video_dir:
            parser.error("give a video folder, e.g. projects/i-like/videos/v1")
        video = Video(args.video_dir)
        shots = [video.shot(i) for i in args.shot] if args.shot else video.shots()
        run(video, shots, args.dry_run)
    except ApiError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
