---
name: job1-cut
description: DRAFT. Job 1 of the video editor: sync A/V, transcribe with word timestamps (NepTrans v4 on the cloud box), remove retakes and pauses, produce tight_aroll.mp4 + timeline.json. Stops at Gate 1.
---

# Job 1: The Cut

Goal: a tight, mistake-free A-roll. Never modify input/raw_video.mp4.

## Steps
1. **Inspect**: `ffprobe` the raw file (duration, resolution, fps, audio streams, rotation). Copy/normalise to a constant frame rate if the source is variable frame rate (VFR phone footage breaks cuts).
2. **A/V offset first** (video 15:29): if the picture lags the sound, apply a fixed offset before any cut, e.g. `ffmpeg -itsoffset <sec> -i video ... ` (sign chosen so lips match voice). Determine the offset once per camera setup (compare a clap or plosive against the mouth) and record it in the project and in design-system/setup notes so it is applied automatically next time.
3. **Word-level transcript** (the agent cannot hear; it reads text, 03:36):
   ```python
   from faster_whisper import WhisperModel
   m = WhisperModel("/workspace/video-editor/models/neptrans-v4-ct2", device="cpu", compute_type="int8", local_files_only=True)
   segments, info = m.transcribe(audio_float32_16k, language=None, task="transcribe", beam_size=1,
                                 condition_on_previous_text=False, word_timestamps=True, vad_filter=True)
   ```
   - Box quirk: decoding a file path through PyAV fails (av 19.1 incompatibility). Extract audio with ffmpeg to 16 kHz mono WAV and pass a numpy float32 array, or repair the av package in a venv.
   - Model notes (README): language auto-detect uses only the first 30 s and is not word-level code-switch detection; try `language="ne"` for Nepali-led recordings and compare. Accuracy: ~30% WER on code-switched conversation (benchmark), so read the transcript and flag doubtful words.
   - Speed on this box: ~0.32x realtime incl. word timestamps (measured, English test clip).
   - Write job1/raw_transcript.json: segments plus words [{id, text, start, end, probability}].
   - English-only footage: cached faster-whisper medium is a fine fallback (0.21x realtime). HyperFrames' own transcribe defaults to small.en, which translates non-English speech; don't use it for Nepali.
4. **Retakes (agent judgement)**: read raw_transcript.json, find repeated/stumbled/false-start lines, keep only the LAST clean take of each line (04:06). Write the decisions with reasons to job1/keep_ranges.json (keep ranges in source seconds, plus removed ranges with reason: retake | pause | false start).
   - Pick-up lines: if Suyog records a single replacement line later, swap it in for the old line instead of re-cutting everything (05:08).
5. **Pauses (script)**: deterministic script removes pauses/gaps longer than 0.5 s (04:37). Keep a small pad (~0.08-0.15 s) at each cut edge so word onsets/tails aren't clipped; verify against word timestamps. Snap cuts to low-energy points; apply short audio crossfades (~20-40 ms) to avoid pops.
6. **Render the cut** on the box: trim/concat with re-encode, `ffmpeg ... -c:v libx264 -preset medium -crf 18 -c:a aac -b:a 192k` (frame-accurate; stream copy only cuts on keyframes). For HyperFrames later, keep keyframes frequent (`-g <fps>`).
7. **timeline.json**: every kept word with timestamps shifted to the new timeline, plus the mapping from new time -> source time and a list of jump-cut positions (needed by the beat map and the self-check).

## Gate 1
Give Suyog tight_aroll.mp4, the before/after duration, the list of removed takes, and any doubtful transcript words. STOP until he approves. Each job works on its own: if he only wants clean cuts, stop here (03:05).

## Learned rules
- (add dated rules from Suyog's corrections here)
