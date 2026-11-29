#!/usr/bin/env python3
"""Find when each lyric is sung, so shots can line up with the vocals.

Runs Whisper (faster-whisper) locally on a slice of the song and prints every line and word
with its time in the FULL song (the same numbers video.json uses for song_start/song_end).

Setup (once):
  python3 -m venv .venv && .venv/bin/pip install faster-whisper

Usage:
  .venv/bin/python timestamps.py "projects/i-like/assets/audio/I Like._UMmaster.m4a" --start 100 --end 147
  ... --prompt "I like money, I like when she kiss me"   # known lyrics help accuracy
  ... --out projects/i-like/assets/audio/lyrics-100-147.json

The first run downloads the Whisper model (a few hundred MB). Rap over a beat is hard for
speech recognition: words can be misheard, but the timings are usually close. Listen and adjust.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def fmt(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:05.2f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("audio")
    parser.add_argument("--start", type=float, default=0, help="seconds into the song")
    parser.add_argument("--end", type=float, help="seconds into the song (default: end)")
    parser.add_argument("--model", default="medium", help="tiny, base, small, medium, large-v3 (default medium)")
    parser.add_argument("--prompt", help="known lyrics / slang to guide recognition")
    parser.add_argument("--out", help="save lines + words as JSON")
    args = parser.parse_args()

    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("faster-whisper isn't installed. Run: python3 -m venv .venv && .venv/bin/pip install faster-whisper\n"
                 "then use .venv/bin/python timestamps.py ...")

    audio = Path(args.audio)
    if not audio.exists():
        sys.exit(f"No such file: {audio}")

    # Decode with ffmpeg ourselves (16 kHz mono float32), which sidesteps PyAV version issues.
    cmd = ["ffmpeg", "-v", "error", "-ss", str(args.start)]
    if args.end:
        cmd += ["-to", str(args.end)]
    cmd += ["-i", str(audio), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"]
    samples = np.frombuffer(subprocess.run(cmd, check=True, capture_output=True).stdout, dtype=np.float32)

    print(f"Transcribing {fmt(args.start)}-{fmt(args.end) if args.end else 'end'} with Whisper {args.model}...",
          file=sys.stderr)
    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    segments, _ = model.transcribe(samples, language="en", word_timestamps=True, vad_filter=False,
                                   initial_prompt=args.prompt, condition_on_previous_text=False)

    lines = []
    for seg in segments:
        words = [{"word": w.word.strip(), "start": round(args.start + w.start, 2),
                  "end": round(args.start + w.end, 2)} for w in (seg.words or [])]
        line = {"start": round(args.start + seg.start, 2), "end": round(args.start + seg.end, 2),
                "text": seg.text.strip(), "words": words}
        lines.append(line)
        print(f"\n{line['start']:7.2f}s ({fmt(line['start'])})  {line['text']}")
        print("   " + "  ".join(f"{w['word']}@{w['start']:.1f}" for w in words))

    if args.out:
        Path(args.out).write_text(json.dumps(lines, indent=2))
        print(f"\nSaved {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
