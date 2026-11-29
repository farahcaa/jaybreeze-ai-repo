# How to use this repo (always read)

This repo makes AI music videos for the rapper **Jay Breeze**. It's split into two parts:

- **Part 1 is for the Claude agent.** It covers how the repo is laid out, the rules, and the workflow.
- **Part 2 is for Jaden.** It's a plain-English guide for someone who isn't technical.

---

## Part 1: For the Claude agent

### What we're going for
The repo is organized around **ideas**, not individual videos. A project is one song or one concept. Inside it we try **several versions** of a video, tweak them, and keep whatever works, often while chasing a viral short. Keep things modular: every project has the same shape, and so does every video.

Each video is built from **short clips**, one per **shot**. A shot covers a small slice of the song, for example seconds 0–5, then 5–10, then 10–15. Every shot is generated separately, and then the clips are **merged** in order with the song laid underneath. The merge is cheap and the generations are not, so re-roll single shots instead of regenerating the whole video.

### Layout
```
brand/                         Jay Breeze references shared across ALL projects (likeness photos, style notes)
projects/
  _template/                   copy this to start a new project
  <project>/                   one song or idea, e.g. i-like
    project.json               project-wide defaults: song, model, aspect ratio, style, base references
    assets/images|audio|video  shared raw material (all optional)
    videos/
      <version>/               one attempt, e.g. v1, v2-faster-cuts
        video.json             concept + list of shots
        clips/                 generated: shot-01_take-1.mp4, shot-01_take-2.mp4 ... (gitignored)
        requests/              log of every request sent and its result (committed)
        final.mp4              merged cut (gitignored)
request.py                     generate clips via OpenRouter
merge.py                       stitch clips + song with ffmpeg
timestamps.py                  lyric/word timestamps via local Whisper (runs from .venv)
vidlib.py                      shared config loading
.env                           OPENROUTER_API_KEY, DEFAULT_MODEL (never commit)
```

### How settings combine
- `project.json` → `defaults`: these apply to every video in the project.
- `video.json` → `defaults`: these override the project defaults for this version only.
- Shot fields (`model`, `aspect_ratio`, `resolution`, `generate_audio`, `style`, `duration`) override both.
- `references` work differently: they **add up**. The project list, the video list and the shot list are all sent together as `input_references`.
- `first_frame` and `last_frame` on a shot are sent as `frame_images`, which tells the model to start or end on that image.
- Paths are looked up in this order: the video folder, then the project folder, then the repo root. So `assets/images/x.jpg` and `brand/likeness/front.jpg` both work.
- Each shot's slot in the final cut is `song_end - song_start`, measured in seconds of the song file. For I Like that's the full master, so 1:44 is `104`. The clip requested from the model is the slot rounded up, but never shorter than `min_duration` (Seedance's minimum is 4s). A shot can also set `duration` directly. `merge.py` trims each clip back to its slot, and `trim_start` uses a later part of the clip. Run `python3 request.py --models` to see the lengths each model supports.
- References can be images, videos (`.mp4`/`.mov`) or audio (`.mp3`/`.m4a`/`.wav`). The script picks `image_url`, `video_url` or `audio_url` from the file extension.
- Sound: by default the clips are silent under the song. A shot with `"generate_audio": true` and `"keep_audio": true` keeps its generated sound effects, mixed with the song (used for intros). `song_fade_in` (seconds) in `defaults` fades the song in.
- Extra fields such as `lyric` and `notes` are for people. The script ignores them.

### Commands
```bash
python3 request.py projects/i-like/videos/v1 --dry-run   # check what will be sent (free)
python3 request.py projects/i-like/videos/v1             # generate every shot (each run = new take)
python3 request.py projects/i-like/videos/v1 --shot 2    # re-roll just shot 2
python3 request.py --models                              # list video models + supported durations
python3 merge.py projects/i-like/videos/v1               # -> final.mp4 with the song
.venv/bin/python timestamps.py "<song file>" --start 90 --end 147 --out <project>/assets/audio/lyrics-90-147.json
                                                         # when each lyric/word is sung (local Whisper)
```
Use `timestamps.py` to set `song_start`/`song_end` from the real vocals, not from guesses. It needs a one-time setup: `python3 -m venv .venv && .venv/bin/pip install faster-whisper`. The first run downloads the Whisper model. It may mishear words, but the timings are reliable. Don't pass `--prompt` with the full lyrics: Whisper tends to echo the prompt back and invent timings for it.
To merge a take other than the newest one, set `"take": 2` on that shot in `video.json`.

### Workflow when helping
1. To start a new idea, copy `projects/_template` to `projects/<slug>` and fill in `project.json`.
2. To try a new version, copy an existing `videos/vN` folder to `videos/vN+1-short-description`. Change only what's different, and leave older versions alone.
3. Write shot prompts as concrete visual direction: subject, action, camera, lighting. The script appends the concept and style automatically, so don't repeat them.
4. Always run `--dry-run` first. **Generations cost real money**, so confirm with the user before generating many shots.
5. When re-rolling, regenerate only the shots that need it, then merge.

### API notes (OpenRouter, checked Nov 2026)
- Requests go to `POST /api/v1/videos`, which is async. The script polls `GET /api/v1/videos/{id}` and downloads the result from `unsigned_urls[0]` with the API key.
- Local files are sent as base64 `data:` URLs. The docs confirm this for `frame_images`, but every `input_references` example uses a public `https://` URL. If a model rejects a reference, host the file publicly and put the URL in the JSON instead.
- Seedance 2.0 models accept image, video and audio references (`audio_url` / `video_url`). They support clips of 4–15s at 480p or 720p and can generate audio. Providers without support for a given input type may silently ignore it.
- `merge.py` always lays the real song on top, so `generate_audio` is `false` by default. Turn it on only for shots whose sound effects you keep.

### Who you're talking to
- **Chris** is technical and built this repo. Be normal and concise.
- **Jaden is not technical.** If the user says they're Jaden, or seems to be, explain everything very simply. Use short sentences and no jargon. Give one step at a time and say exactly what to type or click. Do as much as possible for him rather than giving instructions. Before spending money on generations, tell him roughly what it will do and ask first.

---

## Part 2: For Jaden

Hey Jaden 👋 Here's how this works, without the tech talk.

### The big idea
- A **project** is a song, like "I Like". It has a folder where we drop the pictures and the song file.
- Inside a project we make **versions** of a video: v1, v2, v3. Each one is a different try.
- Every video is made of **short clips**, about 5 seconds each. Each clip matches a piece of the song, like the first 5 seconds, then the next 5. The AI makes each clip, and then we glue them together with the song playing over them.
- If one clip looks bad, we redo only that clip, not the whole video.

### The easy way (recommended)
You don't need to touch the code. Open this folder in the **Claude app** and just talk to it, like this:

> "I'm Jaden. Make a new version of the I Like video where Jay is on a rooftop at sunset."

> "Redo clip 2, it looks weird."

> "Put it all together so I can watch it."

Claude will do the steps for you and tell you where the finished video is.

### Where things go
- **Pictures of Jay** (face, outfits): put them in `brand/likeness/`.
- **Pictures or the song for one project**: put them in `projects/<song name>/assets/`.
- **Finished videos** end up in `projects/<song name>/videos/<version>/final.mp4`.

### One-time setup (ask Chris if you get stuck)
1. Install the **Claude** desktop app and open this folder in it.
2. Ask Chris for the **OpenRouter key**. Claude can put it in the right spot for you. Don't share the key with anyone.
3. If Claude says it needs `ffmpeg`, tell it "go ahead and install it."

Making clips costs a little money each time, so Claude will check with you before it makes a bunch.
