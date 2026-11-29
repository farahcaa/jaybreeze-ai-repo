"""Shared helpers for request.py and merge.py: loading a project + video config."""
from __future__ import annotations

import json
import math
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load_env() -> None:
    """Load KEY=VALUE lines from .env into os.environ (no extra packages needed)."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        sys.exit(f"Missing file: {path}")
    except json.JSONDecodeError as e:
        sys.exit(f"{path} is not valid JSON (line {e.lineno}, column {e.colno}): {e.msg}")


class Video:
    """One video inside a project: projects/<project>/videos/<video>/video.json."""

    def __init__(self, video_dir: str | Path):
        self.dir = Path(video_dir).resolve()
        if not (self.dir / "video.json").exists():
            sys.exit(f"No video.json in {self.dir}. Point at a folder like projects/i-like/videos/v1")
        self.project_dir = self.dir.parent.parent
        project_file = self.project_dir / "project.json"
        self.project = load_json(project_file) if project_file.exists() else {}
        self.video = load_json(self.dir / "video.json")
        self.clips_dir = self.dir / "clips"
        self.requests_dir = self.dir / "requests"

    # Settings: project.json "defaults" < video.json "defaults" < shot fields.
    def settings(self, shot: dict | None = None) -> dict:
        merged = {**self.project.get("defaults", {}), **self.video.get("defaults", {})}
        for key in ("model", "aspect_ratio", "resolution", "generate_audio", "style"):
            if shot and shot.get(key) is not None:
                merged[key] = shot[key]
        return merged

    # References add up: project + video + shot.
    def references(self, shot: dict) -> list[str]:
        refs = (
            self.project.get("defaults", {}).get("references", [])
            + self.video.get("defaults", {}).get("references", [])
            + self.video.get("references", [])
            + shot.get("references", [])
        )
        return list(dict.fromkeys(r for r in refs if r))

    def shots(self) -> list[dict]:
        return self.video.get("shots", [])

    def shot(self, shot_id: int) -> dict:
        for s in self.shots():
            if s.get("id") == shot_id:
                return s
        sys.exit(f"No shot with id {shot_id} in {self.dir / 'video.json'}")

    def song(self) -> Path | None:
        song = self.video.get("song") or self.project.get("song")
        return self.find_file(song) if song else None

    def find_file(self, rel: str) -> Path | None:
        """Look for a path relative to the video folder, then the project, then the repo root."""
        for base in (self.dir, self.project_dir, ROOT):
            p = (base / rel).resolve()
            if p.exists():
                return p
        return None

    @staticmethod
    def slot_duration(shot: dict, settings: dict) -> float:
        """How long the shot lasts in the final cut (song_end - song_start)."""
        if shot.get("song_start") is not None and shot.get("song_end") is not None:
            return float(shot["song_end"]) - float(shot["song_start"])
        if shot.get("duration") is not None:
            return float(shot["duration"])
        if settings.get("duration") is not None:
            return float(settings["duration"])
        sys.exit(f"Shot {shot.get('id')} needs song_start/song_end or a duration.")

    @staticmethod
    def generate_duration(shot: dict, settings: dict) -> int:
        """How long a clip to ask the model for: shot "duration" if set, else the slot
        rounded up, but never below the model's minimum ("min_duration" in defaults).
        merge.py trims the clip back down to its slot."""
        if shot.get("duration") is not None:
            return int(shot["duration"])
        slot = Video.slot_duration(shot, settings)
        return max(math.ceil(slot), int(settings.get("min_duration", 1)))

    # Takes: clips/shot-01_take-1.mp4, shot-01_take-2.mp4, ...
    @staticmethod
    def take_name(shot_id: int, take: int) -> str:
        return f"shot-{shot_id:02d}_take-{take}"

    def takes(self, shot_id: int) -> list[int]:
        pattern = re.compile(rf"shot-{shot_id:02d}_take-(\d+)\.(mp4|json)$")
        found = set()
        for folder in (self.clips_dir, self.requests_dir):
            if folder.exists():
                for f in folder.iterdir():
                    m = pattern.match(f.name)
                    if m:
                        found.add(int(m.group(1)))
        return sorted(found)

    def clip_takes(self, shot_id: int) -> list[int]:
        return [t for t in self.takes(shot_id)
                if (self.clips_dir / f"{self.take_name(shot_id, t)}.mp4").exists()]
