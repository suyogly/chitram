# Provenance

Source of truth: `chitram-working-code.tar.gz` (handoff of the working video-editor code). Checksums of every file in it: `pipeline/HANDOFF_SHA256SUMS`.

## Copied byte-for-byte into `pipeline/original/`

| Repo path | Handoff path |
|---|---|
| pipeline/original/cut/cut_video.py | cut/cut_video.py |
| pipeline/original/cut/README.md | cut/README.md |
| pipeline/original/cut/cut_video.v1_backup.py | cut/cut_video.v1_backup.py |
| pipeline/original/cut/README.v1_backup.md | cut/README.v1_backup.md |
| pipeline/original/connectors/gemini-transcribe/interactions_transcribe.py | connectors/gemini-transcribe/interactions_transcribe.py |
| pipeline/original/connectors/gemini-transcribe/server.py | connectors/gemini-transcribe/server.py |
| pipeline/original/connectors/gemini-transcribe/server.generatecontent.bak.py | connectors/gemini-transcribe/server.generatecontent.bak.py |
| pipeline/original/captions/normalize_prompts.py | projects/grok-bot-test/captions/normalize_prompts.py |
| pipeline/original/captions/build_captions.py | projects/grok-bot-test/captions/build_captions.py |
| pipeline/original/captions/build_captions_3to4.py | projects/grok-bot-test/captions/build_captions_3to4.py |
| pipeline/original/captions/build_captions_styles.py | projects/grok-bot-test/captions/build_captions_styles.py |
| pipeline/original/job1-v2/build_captions_cut.py | projects/grok-bot-test/job1-v2/build_captions_cut.py |
| pipeline/original/job1-v2/verify.py, verify_retakes.py, check_audio.py, atoms.py | projects/grok-bot-test/job1-v2/ (same names) |

`tests/test_repro_grok.py::OriginalsUnchanged` checks these against the handoff checksums.

Reference only (not used by the pipeline): `pipeline/reference/normalize_v2.py` (mastercard-test), `pipeline/reference/skills-draft/`, `pipeline/reference/skills-final/`.

## New code (wrappers only)

- `src/chitram/config.py`: paths, finds the cut Python, HyperFrames command.
- `src/chitram/pipeline.py`: job folders (tenant/job), runs the original scripts as subprocesses, corrections writer, audio probe, verify, aspect probe, vertical crop.
- `src/chitram/legacy.py`: runs the caption builder unchanged (see below).
- `src/chitram/cli.py`, `mcp/server.py`: CLI and MCP front ends.
- `src/chitram/aspect.py`, `vertical.py`: aspect detection and locked 9:16 crop from the median trusted face position.
- `src/chitram/timeline.py`: manual keep-range edits, recut, caption retiming.
- `src/chitram/captions_edit.py`, `style.py`, `graphemes.py`: caption text, position, typography, transitions.
- `src/chitram/editor.py`: smallest local editor for timeline, caption text, and drag.

The original cut and caption scripts are still unchanged. Editing features run after those scripts, and the default path with no edits leaves the approved caption HTML as the builder wrote it.

## Unavoidable path handling (no original file changed)

The caption scripts hard-code `/workspace/video-editor/projects/grok-bot-test`:
- `build_captions_cut.py`: `BASE`, reads `CAP/romanized|devanagari/transcript_*_corrected.json`, copies templates `CAP/preview-25-fcbe11-3to4-<version>`, reads `<JOB>/grok_bot_test_cut.mp4`.
- `build_captions_3to4.py`, `build_captions_styles.py`, `build_captions.py`: load each other from that folder.

`legacy.py` builds `<job>/overlay/projects/grok-bot-test/` containing the original caption scripts, the templates from `examples/grok-bot-test/hyperframes-template/`, and the job's corrected transcripts under the expected names. The job folder is symlinked into the overlay, and the cut video is hard-linked as `grok_bot_test_cut.mp4`.
It then runs `build_captions_cut.py <overlay job path>` inside `unshare -Urm` with the overlay bind-mounted on `/workspace/video-editor`. The real `/workspace/video-editor` is untouched.
Fallback when namespaces are unavailable: temporary copies where only the literal prefix `/workspace/video-editor/projects/grok-bot-test` is replaced; replacements are logged in the result `mode`. Both modes produced caption files identical to job1-v2.

`interactions_transcribe.py` has a shebang `#!/workspace/video-editor/venvs/genai/bin/python`; the wrapper calls it with an explicit Python, so the shebang does not matter.

## Behaviour notes

- Transcription: the approved transcript JSON has `"api": "interactions"` and `speaker`/`language` fields, which `interactions_transcribe.py` writes, so that script is the primary path. The fallback through `server.py` sends the same Interactions request but writes a slightly different JSON layout (no `speaker`/`language`); word text and times have the same keys.
- The approved romanized/devanagari inputs were `*_corrected.json`: model output plus audited manual corrections (16 romanized, 3 devanagari). `apply_corrections` writes the same format.
- `job1/decisions.json` from the earlier run is identical to the decisions stored in `job1-v2/cut_list.json`; it is shipped as `examples/grok-bot-test/inputs/decisions.json`.
- HyperFrames renders: the caption project files are identical, and the rendered audio is identical, but the rendered video frames differ slightly from the approved renders (PSNR about 47.8 dB, mean abs diff about 0.19/255 on downscaled gray, frames aligned, no offset). Re-rendering with the older chrome-headless-shell 158.0.8127.107 gave the same result as 158.0.8127.88, so the cause is not that browser update and remains unidentified. Visually the frames look the same.

## Verification (grok-bot-test reproduction from stored inputs)

- timeline.json, speech_map.json, words_repaired_for_cut.json, retake_candidates.json: identical.
- cut_list.json, probe_and_offset.json: identical except recorded file paths.
- grok_bot_test_cut.mp4: byte-identical (md5 af55ab452fe27e269d8b1461bdfb3260).
- captions-{romanized,devanagari}/{index.html,groups.json,caption_remap.json}: identical.
- captioned renders: audio identical; video frames slightly different (see above); audio present, AAC-LC 48 kHz stereo, mean -24.8 dB.
