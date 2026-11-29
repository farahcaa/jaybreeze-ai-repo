# jaybreeze-ai-repo

AI music videos for Jay Breeze, generated through OpenRouter's video API.

Start here: **[guides/how-to-use-this-repo-always-read.md](guides/how-to-use-this-repo-always-read.md)**

## Quick start
```bash
cp .env.example .env        # then paste your OpenRouter key into .env
python3 request.py projects/i-like/videos/v1 --dry-run
python3 request.py projects/i-like/videos/v1
python3 merge.py projects/i-like/videos/v1
```
Needs Python 3.9+ and, for merging, ffmpeg (`brew install ffmpeg`). No pip packages.
