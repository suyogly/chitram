# Chitram

Captioning tool + automatic cuts for talking-head videos (Nepali/English). Local backend with an MCP server for
OpenCode, Claude Code, Codex or Grok Bot. Job folders are scoped by tenant (`data/jobs/<tenant>/<job>`) so a hosted,
logged-in multi-tenant service can be added later without moving the pipeline.

**Agents: read [skills/chitram/SKILL.md](skills/chitram/SKILL.md) first.**

## Layout

```
pipeline/original/        exact approved processing code (byte-identical copies, do not edit)
  cut/cut_video.py          pauses + retakes, v2 rule (1.5 s / 0.5 s air)
  connectors/gemini-transcribe/  interactions_transcribe.py, server.py (Gemini Transcribe 1, Interactions API)
  captions/normalize_prompts.py  Gemini 3.5 Flash Lite normalization (romanized, Devanagari+English)
  captions/build_captions*.py    caption grouping and locked style template
  job1-v2/build_captions_cut.py  caption remap onto the cut timeline
  job1-v2/{verify,verify_retakes,check_audio,atoms}.py  verification helpers from the approved run
pipeline/reference/       older/reference scripts and earlier skill notes
pipeline/HANDOFF_SHA256SUMS  checksums of the handoff archive contents
src/chitram/              pipeline wrappers: jobs, steps, CLI, MCP helpers
apps/api/                 FastAPI HTTP API (OpenAPI at /docs)
apps/web/                 React + Vite + TanStack Router editor
packages/contracts/       shared API notes for later clients
mcp/server.py             local stdio MCP server (stdlib only) + client config examples
skills/chitram/SKILL.md   full instructions (linked from .agents/skills, .claude/skills, ./SKILL.md)
examples/grok-bot-test/   approved inputs, expected outputs, HyperFrames caption templates
tests/                    regression test reproducing the approved cut and captions
docs/PROVENANCE.md        what was copied, from where, and every difference
data/jobs/                job folders (git-ignored)
```

## Requirements

- Python >= 3.10 for the wrappers (standard library only).
- A Python with `numpy` and `faster-whisper` (Silero VAD v6) for the cut step. Auto-detected:
  `/workspace/video-editor/venvs/whisperx/bin/python`, then `.venv-cut/`, then the current Python.
  Override with `CHITRAM_CUT_PYTHON`. Install with `uv venv .venv-cut && uv pip install -p .venv-cut -r requirements-cut.txt`.
- `ffmpeg` / `ffprobe`.
- Node + `npx` for HyperFrames 0.10.46 (`npx --yes hyperframes@0.10.46`), override with `CHITRAM_HYPERFRAMES`.
- `GEMINI_API_KEY` in the environment for transcription and normalization. Optional: google-genai SDK
  (`requirements-gemini.txt`) for the original `interactions_transcribe.py`; otherwise the original `server.py` is driven over stdio.
- Linux user namespaces (`unshare -Urm`) for running the caption builder unchanged; a logged fallback exists.

## Start the MCP server

```
python3 /path/to/chitram/mcp/server.py
```

Client configs: see [mcp/README.md](mcp/README.md).

## CLI

```
export PYTHONPATH=src
python3 -m chitram doctor
python3 -m chitram create-job /path/video.mov --job-id myjob
python3 -m chitram transcribe myjob
python3 -m chitram normalize myjob
python3 -m chitram apply-corrections myjob corrections.json     # optional audit fixes
python3 -m chitram analyze-cut myjob
python3 -m chitram set-decisions myjob decisions.json
python3 -m chitram apply-cut myjob
python3 -m chitram build-captions myjob
python3 -m chitram render-captions myjob
python3 -m chitram verify myjob
python3 -m chitram probe-aspect /path/video.mov
python3 -m chitram make-vertical myjob
python3 -m chitram timeline myjob
python3 -m chitram edit-timeline myjob edits.json
python3 -m chitram edit-caption-text myjob romanized "kinaki" --group 11 --word 0
python3 -m chitram set-caption-position myjob 0.5 0.75
python3 -m chitram set-caption-style myjob style.json
python3 -m chitram editor myjob
```

A requested 9:16 crop is locked for the whole clip. Face positions are sampled with OpenCV Haar cascades when installed (`pip install -r requirements-edit.txt`); the tracker prefers `haarcascade_frontalface_alt2.xml` and chooses the talking-head face rather than the largest box. The crop x is the median of those trusted face positions and does not move. If OpenCV is missing, or the installed OpenCV has no `CascadeClassifier` (OpenCV 5), or no face is found, the crop is centred and the fallback is recorded.

## Editing

The automatic cut is the starting timeline. After `apply-cut`, keep-range boundaries can be changed, a removed section restored, or a section removed. Caption times follow the edited cut. Caption text can be corrected per version. Captions can be dragged on the local editor preview. Style, typography, and in/hold/out transitions can apply to the whole video or to selected captions. The approved look remains the default.

## Test

```
CHITRAM_TEST_SOURCE=/workspace/video-editor/projects/grok-bot-test/input/grok_bot_test.mov python3 -m unittest discover -s tests -v
```

Without `CHITRAM_TEST_SOURCE` the media steps are skipped (the source video is not in the repo).

## Web UI

The monorepo keeps the pipeline, API, and web app separate. The React app talks only to the FastAPI API.

One command starts everything: the API, the job worker processes, and the web app.

```
chitram start                 # API + workers + built web app at http://127.0.0.1:8765
chitram start --dev           # same, with the Vite dev server (/api proxy) instead of the built app
chitram start --workers 2 --port 8765
```

The frontend is built automatically when it is missing or out of date (`--rebuild` forces it,
`--no-build` skips it). Uploads are queued in a durable queue and processed by the worker
processes, not by the API, so more workers can be added with `--workers`. A worker that dies is
restarted. Ctrl+C stops the API, the workers, and the dev server together.

The older separate commands still work:

```
make install
make seed
make build
make api          # serves the API and the built web app at http://127.0.0.1:8765
```

For frontend development, run the API and Vite together:

```
make api
make web          # http://127.0.0.1:5173 proxies /api to the backend
```

OpenAPI docs: http://127.0.0.1:8765/docs

Drop an MP4 or MOV to create a job. Upload streams to disk, processing runs in the background, and
`GET /api/projects/{id}/status` reports progress. `GEMINI_API_KEY` is required for a new video.
The demo seed builds projects from the approved fixtures and the design still.

The UI covers Projects, the caption editor (Style / Cuts / Format), timeline editing, and Export
(burned-in MP4 or SRT). Approved defaults stay: 25 px captions, spoken `#fcbe11`, unspoken `#A6A6A6`,
3–4 words, locked fonts, pause cut only above 1.5 s with 0.5 s air, romanized `kinaki` / `gardaichhu` / `tar`.
Login, payments, and Supabase are not built yet. Jobs stay tenant-scoped under `data/jobs/<tenant>/` so
accounts and object storage can be added later without moving the pipeline.

## Later: hosted multi-tenant

The wrappers are the application layer. A hosted version would add an API (HTTP) and auth in front of the same
`pipeline.*` functions, map each logged-in user to a `tenant`, store jobs in per-tenant object storage, and run
steps as queued jobs. Keep `pipeline/original/` unchanged behind that layer.
