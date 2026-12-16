# Cut mechanism (Job 1: pauses + repetitive takes, Tier 1)

Script: /workspace/video-editor/cut/cut_video.py
Python: /workspace/video-editor/venvs/whisperx/bin/python (numpy, onnxruntime, faster-whisper Silero VAD v6)

## Run
1. Analyse and propose retake candidates (no decisions yet):

    /workspace/video-editor/venvs/whisperx/bin/python /workspace/video-editor/cut/cut_video.py \
      --source VIDEO --transcript GEMINI_TRANSCRIPT.json \
      --romanized ROMANIZED_CORRECTED.json --devanagari DEVANAGARI_CORRECTED.json \
      --out OUTDIR

   Writes probe_and_offset.json, speech_map.json, words_repaired_for_cut.json, retake_candidates.json.

2. Review retake_candidates.json in context and write OUTDIR/decisions.json:

    {
      "remove_retakes": [{"words": [first, last], "label": "retake|false_start", "reason": "..."}],
      "kept_repeats":   [{"words": [...], "label": "intentional_repeat", "reason": "..."}],
      "protected_pauses": [{"start": s, "end": e, "reason": "..."}],
      "flags": [...]
    }

   Word indices are Gemini word indices. protected_pauses are source times on the aligned timeline.

3. Apply decisions and render:

    ... same command ... --decisions OUTDIR/decisions.json

   Writes OUTDIR/<name>_cut.mp4, cut_list.json, timeline.json. Options:
   --pause-threshold 0.5 --pad-after 0.12 --pad-before 0.09 --edge-keep 0.2 --min-silence-ms 250 --no-render

## What it does
- Copies the source (never modifies it). Reads the audio/video start offset; if audio starts later,
  builds work/aligned_working.mov with the audio placed on the video timeline (aresample first_pts=0),
  and shifts transcript times by that offset. Measures the applied shift by cross-correlation.
- Silero VAD with min_silence_duration_ms 250 and speech_pad 0 (default 2000 ms hides short pauses),
  edges refined with 10 ms RMS against the recording's own noise floor.
- Word starts anchor speech; Gemini word ends are clipped to speech for cutting only.
- Retake candidates: similarity of consecutive word spans on romanized words, later span within the next 3 speech segments.
  The decision of retake vs intentional repeat is made by review and recorded in decisions.json.
- Pauses: non-speech gaps > 0.5 s are shortened, leaving ~0.12 s after outgoing speech and ~0.09 s before incoming speech,
  snapped to the quietest 10 ms nearby; lead-in/tail trimmed to 0.2 s; cuts snapped to frame boundaries.
- Render: trim/concat of kept frame ranges from the aligned copy, 30 ms audio fades at joins, hard picture cuts,
  libx264 CRF 18, AAC 192k.

## v2 pause rule (default since 2026-12-16)
- `--pause-threshold 1.5`: a silence is shortened only if it is longer than 1.5 s. Silences of 1.5 s or less stay exactly as recorded.
- `--pad-after 0.40 --pad-before 0.10`: a shortened silence keeps 0.5 s of air in total, about 0.40 s right after the outgoing phrase and about 0.10 s before the next word. The cut points are exact; they move only if they are not in silence, and then by at most 30 ms.
- Silences are measured from the audio (Silero VAD + 10 ms RMS edges), not from Gemini word ends. All times are on the aligned video timeline (source audio offset +0.125375 s applied).
- Retakes (`decisions.json` -> `remove_retakes`) are removed tightly: only the discarded take plus `--retake-margin 0.08` of neighbouring silence. The silence that remains around the join is then judged by the same 1.5 s rule, so a retake never causes a pause of 1.5 s or less to be cut, and the removed take is never brought back.
- Opening after a removed false start: if the remaining silence before the first kept speech is longer than 1.5 s, it is shortened to `--edge-keep-retake 0.5`.
- Tail: kept in full if it is 1.5 s or shorter; otherwise trimmed to `--edge-keep 0.2`.
- `cut_list.json` -> `pause_log` records, for every gap, the remaining silence, the action, and the kept air.
- Audio output: AAC-LC, 48 kHz, stereo, 192k, default track, `+faststart`.
- To reproduce the old behaviour: `--pause-threshold 0.5 --pad-after 0.12 --pad-before 0.09` (retake handling is the v2 tight removal either way).
- Previous version kept as `cut_video.v1_backup.py` and `README.v1_backup.md`.

Captions on a cut: `projects/grok-bot-test/job1-v2/build_captions_cut.py JOBDIR` remaps the corrected caption transcripts onto the cut timeline, drops removed words, splits groups that straddled a removal, and holds each group until the next one appears.
