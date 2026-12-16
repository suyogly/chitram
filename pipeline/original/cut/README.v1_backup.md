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
