---
name: video-editor
description: DRAFT. Orchestrator ("make my video") for Suyog's headshot / talking-head videos (landscape YouTube and vertical Reels/Shorts). Runs six single-purpose job skills in order on the cloud Linux box and stops for Suyog's approval after every job. Do not save or install until Suyog approves the drafts.
---

# Video Editor (orchestrator): "make my video"

Use this skill when Suyog asks to edit a talking-head / headshot recording, or asks for any one of the six jobs.

## Core idea (from the reference video, 01:34-02:35)
Never "edit the whole video" in one pass. One pass is really six jobs: cutting mistakes, planning graphics, design taste, motion, B-roll/effects/sound, and checking. Run one job at a time, write its output to a file, and stop for Suyog's okay. "Nothing gets built on top of a mistake you haven't seen" (14:20).
- Rule-based jobs (cut, retiming, loudness) go into scripts so they run the same way every time (14:27).
- Judgement jobs (which take to keep, where a graphic goes) are done by the agent from the transcript/frames.
- Taste (colours, fonts, motion feel) belongs to Suyog. Never invent it; read it from his design system or references (03:05, 17:35).

## Where it runs: cloud box (Linux), not Suyog's Mac
- Box: Linux x86_64, 8 CPU cores (AVX-512/AMX), ~16 GB RAM, no GPU, ~115 GB free disk.
- Encoding: `libx264` (software). `h264_videotoolbox` is macOS-only and is NOT used here. NVENC/VAAPI are listed but there is no GPU device (/dev/dri missing).
- Transcription: faster-whisper 1.2.1 on CPU int8. NepTrans v4 (DontHash/neptrans-v4-ct2, large-v3 fine-tune for Nepali+English code-switching) is downloaded at /workspace/video-editor/models/neptrans-v4-ct2. Measured on this box: ~0.32x realtime with word timestamps + VAD (2 min audio in ~39 s, ~3.8 GB RAM). So a 10-minute recording takes roughly 3-4 minutes.
- HyperFrames CLI 0.9.99 runs through the plugin launcher (`node <hyperframes plugin>/skills/hyperframes/scripts/plugin-cli.mjs <cmd>`). System Google Chrome is used; the doctor notes the capture path falls back to screenshot mode (slower). whisper-cpp is not installed, so do not use `hyperframes transcribe` for Nepali; use faster-whisper + NepTrans.
- Audio filters available: loudnorm, afftdn, sidechaincompress, silencedetect, alimiter, acrossfade, highpass, ebur128. Auphonic is not configured (needs a paid API key), so use the FFmpeg chain unless Suyog provides Auphonic access.
- Fonts: Hind (Devanagari-capable) is installed. Add/verify Noto Sans Devanagari and the Latin font from the design system before relying on them; register non-bundled fonts with @font-face from assets/fonts/.

## Getting footage to the box
1. Chat upload: Suyog attaches the video in chat. Attachments land outside the workspace; copy them into the project folder.
2. Google Drive: Suyog uploads to Drive and shares the file name/link; fetch it with the Drive connector (download) into the project.
3. From his Mac: his desktop "suyogly" is a connected machine; files can be copied to the box with CopyToBox (needs his permission on the device).
Large 4K files: prefer Drive. Keep the original untouched; every job writes new files.

## Project layout (per video)
```
/workspace/video-editor/projects/<yyyy-mm-dd>-<slug>/
  input/raw_video.mp4            # never modified
  job1/synced.mp4  raw_transcript.json  keep_ranges.json  tight_aroll.mp4  timeline.json
  job2/beat_map.json
  job3/storyboard/stills/*.png   storyboard.html
  job4/hf/                       # HyperFrames project (index.html, compositions/, assets/)
  job5/broll/  audio/  final_edit.mp4
  job6/self_check_frames/*.jpg   review.md
  gates.md                       # what was approved, when, and Suyog's notes
```
Persistent, shared across videos: `/workspace/video-editor/assets/design-system.json` (and optional extra looks) and `/workspace/video-editor/assets/graphics-library/`.
Also keep `/workspace/video-editor/references/` for Figma/reference screenshots Suyog points at.

## Output formats
- Ask Suyog once per video: landscape 1920x1080 (YouTube), vertical 1080x1920 (Reels/Shorts), or both. Default = the source orientation.
- Vertical safe areas: captions' bottom edge at least ~672 px from the bottom of 1080x1920 (HyperFrames captions guidance); keep text inside the 80% title-safe box.

## The six jobs and gates
| # | Skill | Input -> Output | Gate |
|---|---|---|---|
| 1 | job1-cut | raw_video -> tight_aroll.mp4 + timeline.json | Gate 1: Suyog spot-checks the cut (watch/listen) |
| 2 | job2-beat-map | timeline.json -> beat_map.json | Gate 2: Suyog approves the plan |
| 3 | job3-storyboard-stills | beat_map + design system -> storyboard stills | Gate 3: Suyog approves look and placement |
| 4 | job4-motion-graphics | approved stills -> animated graphics in HyperFrames | Gate 4: Suyog reviews the animated graphics (preview/draft render) |
| 5 | job5-broll-camera-audio | graphics + B-roll + zooms + sound -> final_edit.mp4 | Gate 5: Suyog reviews the full cut; any paid/AI generation needs approval BEFORE it runs |
| 6 | job6-self-check | final_edit -> frame strips + review.md | Gate 6: Suyog's headphone listen + final okay |

At each gate: present the artifact (file path, a contact sheet, a short summary of decisions and doubts), then STOP. Do not start the next job until Suyog approves. Log approvals and notes in gates.md.

## Corrections become rules
When Suyog gives a correction: fix that timestamp/graphic only, then write the general rule into the SKILL.md of the job that caused the mistake ("Fix it and then update the rule in my skill so this mistake never happens again", 17:04). Add it under that skill's "Learned rules" section with the date and the video it came from. If a skill edit itself needs Suyog's approval, propose the exact text first.

## Reference sources
- Suyog's Figma connection is readable (whoami works as handle "Suyog"). Use it read-only for design references he points to; never modify his files.
