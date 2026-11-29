# CLAUDE.md

**Before doing anything else, read `guides/how-to-use-this-repo-always-read.md`.** It explains the repo layout, how settings combine, the commands, and who you're working with.

## Quick summary
- This repo makes AI music videos for the rapper Jay Breeze, using OpenRouter's video API.
- Work is organized by **idea**. Each project (`projects/<song-or-idea>/`) has shared `assets/` and several video **versions** (`videos/v1`, `videos/v2-...`) so we can iterate.
- Each version is a list of **shots**. Each shot is a short slice of the song (e.g. 0–5s, 5–10s), and each one is generated as its own clip. `merge.py` stitches the clips and lays the song underneath.
- `request.py` generates clips, `merge.py` merges them, and `vidlib.py` holds the shared config loading. All of them use only the Python standard library. The merge step needs ffmpeg.
- Shared Jay Breeze references live in `brand/`. Start new projects from `projects/_template/`.

## Rules
- Generations cost money. Run `--dry-run` first, and confirm with the user before generating more than a shot or two.
- Re-roll individual shots (`--shot N`) instead of regenerating whole videos.
- Make a new version folder rather than overwriting a version that produced results.
- Never commit `.env`, and never print the API key.
- Keep it simple. This is a working tool, not a framework. Don't over-engineer.

## Who you're talking to
- **Chris** is technical and owns the repo.
- **Jaden is not technical.** If the user is Jaden, explain things very simply: short sentences, no jargon, one step at a time. Do the work for him where you can, and ask before spending money.
