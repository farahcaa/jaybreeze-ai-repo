#!/usr/bin/env python3
"""Stitch a video's clips together in shot order and lay the song underneath.

Usage:
  python3 merge.py projects/i-like/videos/v1             # -> <video>/final.mp4
  python3 merge.py projects/i-like/videos/v1 --no-song   # no song track
  python3 merge.py projects/i-like/videos/v1 --out teaser.mp4

Per shot (in video.json):
  "take": 2           use that take instead of the newest one
  "trim_start": 1.5   skip the first 1.5s of the clip (use a later part of it)
  "keep_audio": true  keep the clip's own generated sound (e.g. sound effects in an intro)
                      mixed with the song; otherwise the clip is silent under the song

Each clip is cut to its slot (song_end - song_start). The song starts at the first shot's
song_start, so shots should cover back-to-back parts of the song. "song_fade_in" (seconds) in the
project or video defaults fades the song in at the start.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys

from vidlib import Video


def probe(path) -> tuple[int, int, bool]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json", str(path)],
        capture_output=True, text=True, check=True).stdout
    streams = json.loads(out)["streams"]
    v = next(s for s in streams if s["codec_type"] == "video")
    return v["width"], v["height"], any(s["codec_type"] == "audio" for s in streams)


def canvas_size(settings: dict) -> tuple[int, int] | None:
    """Output frame size from aspect_ratio + resolution (e.g. 9:16 + 720p -> 720x1280).
    Clips with a different shape (models sometimes follow the reference image's shape)
    are scaled to fill and center-cropped."""
    try:
        a, b = (int(x) for x in settings["aspect_ratio"].split(":"))
        short = int(str(settings["resolution"]).rstrip("pP"))
    except (KeyError, ValueError):
        return None
    long = round(short * max(a, b) / min(a, b) / 2) * 2
    return (short, long) if a < b else (long, short)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video_dir")
    parser.add_argument("--no-song", action="store_true", help="don't add the song audio")
    parser.add_argument("--out", default="final.mp4", help="output file name inside the video folder")
    args = parser.parse_args()

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} is not installed. On a Mac: brew install ffmpeg")

    video = Video(args.video_dir)
    shots = video.shots()
    if not shots:
        sys.exit("No shots in video.json.")

    parts = []  # (clip path, slot seconds, trim_start, keep_audio, has_audio)
    for shot in shots:
        sid = shot["id"]
        takes = video.clip_takes(sid)
        take = shot.get("take") or (takes[-1] if takes else None)
        if take is None or take not in takes:
            sys.exit(f"Shot {sid}: no clip for take {take}. Available takes: {takes or 'none'}. "
                     f"Run: python3 request.py {args.video_dir} --shot {sid}")
        clip = video.clips_dir / f"{Video.take_name(sid, take)}.mp4"
        slot = Video.slot_duration(shot, video.settings(shot))
        _, _, has_audio = probe(clip)
        keep = bool(shot.get("keep_audio"))
        if keep and not has_audio:
            print(f"Warning: shot {sid} has keep_audio but its clip has no sound (generate_audio was off?).")
        parts.append((clip, slot, float(shot.get("trim_start") or 0), keep and has_audio))
        print(f"shot {sid}: take {take}, {slot:g}s" + (" + clip audio" if keep and has_audio else ""))

    for a, b in zip(shots, shots[1:]):
        if a.get("song_end") is not None and b.get("song_start") is not None and a["song_end"] != b["song_start"]:
            print(f"Warning: gap/overlap between shot {a['id']} and {b['id']} - the song will drift from the visuals.")

    width, height = canvas_size(video.settings()) or probe(parts[0][0])[:2]
    total = sum(p[1] for p in parts)
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for clip, *_ in parts:
        cmd += ["-i", str(clip)]

    filters, vlabels, alabels = [], [], []
    for i, (clip, slot, start, keep) in enumerate(parts):
        filters.append(
            f"[{i}:v]trim=start={start}:duration={slot},setpts=PTS-STARTPTS,"
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,fps=30[v{i}]")
        vlabels.append(f"[v{i}]")
        if keep:
            filters.append(f"[{i}:a]atrim=start={start}:duration={slot},asetpts=PTS-STARTPTS,"
                           f"aformat=sample_rates=44100:channel_layouts=stereo,apad=whole_dur={slot}[a{i}]")
        else:
            filters.append(f"anullsrc=r=44100:cl=stereo,atrim=duration={slot}[a{i}]")
        alabels.append(f"[a{i}]")
    filters.append("".join(vlabels) + f"concat=n={len(parts)}:v=1:a=0[v]")
    filters.append("".join(alabels) + f"concat=n={len(parts)}:v=0:a=1[clipaudio]")

    song = None if args.no_song else video.song()
    if not args.no_song and song is None:
        print("No song file found (set \"song\" in project.json and put the file in assets/audio).")
    if song:
        start = shots[0].get("song_start") or 0
        fade = float(video.settings().get("song_fade_in") or 0)
        cmd += ["-ss", str(start), "-t", str(total), "-i", str(song)]
        song_chain = f"[{len(parts)}:a]aformat=sample_rates=44100:channel_layouts=stereo"
        if fade:
            song_chain += f",afade=t=in:d={fade}"
        filters.append(song_chain + "[song]")
        filters.append("[clipaudio][song]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        filters.append("[clipaudio]anull[a]")

    out = video.dir / args.out
    cmd += ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", str(total), str(out)]
    subprocess.run(cmd, check=True)
    print(f"Done: {out} ({total:g}s)")


if __name__ == "__main__":
    main()
