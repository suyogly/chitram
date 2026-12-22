---
name: chitram
description: Chitram automatic cuts and Nepali/English karaoke captions. Use when asked to cut pauses/retakes and caption a talking-head video with the approved Chitram pipeline (Gemini Transcribe 1, Gemini 3.5 Flash Lite normalization, cut_video.py v2 pause rule, HyperFrames caption-pill-karaoke). Read fully before calling any chitram MCP tool.
---

# Chitram: automatic cuts + captions

Chitram takes one talking-head recording (Nepali + English code-switching) and produces:

1. a cut video with long pauses shortened and discarded retakes removed,
2. the same cut with **romanized** (Latin Nepali + English) karaoke captions,
3. the same cut with **Devanagari + English** karaoke captions.

Everything runs locally through the MCP server (`mcp/server.py`) or the CLI (`PYTHONPATH=src python3 -m chitram ...`).
The processing code is the exact code that produced the approved video (grok-bot-test, job1-v2). It lives unchanged in
`pipeline/original/`. The wrappers in `src/chitram/` only create job folders, pass arguments and collect outputs.
**Do not edit `pipeline/original/`.** If a rule changes, get the owner's approval first and record the change in `docs/PROVENANCE.md`.

The owner is **Suyog**. Taste (style, colours, fonts, how tight a cut feels) belongs to Suyog. Do not invent style changes.

---

## 0. Before you start

1. Call `chitram_doctor`. It must report ffmpeg, a cut Python with numpy + faster-whisper (Silero VAD v6), and `gemini_api_key_present: true` for the Gemini steps.
2. The Gemini key comes from the environment variable `GEMINI_API_KEY`. The saved value may look like `GEMINI_API_KEY=xxxx`; the original code strips that prefix. **Never print, log or commit the key.**
3. Never modify the user's original video. `chitram_create_job` copies it into the job folder and every step works on the copy. `chitram_verify` checks both checksums.
4. Work in a new job folder per run. Do not overwrite an approved output; make a new job or a new output name.

Job layout (`<jobs root>/<tenant>/<job_id>/`, default jobs root `data/jobs`, default tenant `local`):

```
job.json                                   state: source paths, md5, steps done
input/<name>.<ext>                         copy of the source (never modified)
gemini/audio_16k.wav                       mono 16 kHz extraction (sample timeline)
gemini/interactions/transcribe-1/          transcript_gemini-transcribe-1.json/.txt, raw_*.json
captions/romanized/transcript_romanized_model.json | _corrected.json
captions/devanagari/transcript_devanagari_model.json | _corrected.json
probe_and_offset.json speech_map.json words_repaired_for_cut.json retake_candidates.json
decisions.json                             retake decisions (written by set_cut_decisions)
cut_list.json cut_list.txt timeline.json   the edit decision list
<name>_cut.mp4                             the cut video
overlay/                                   private legacy layout used to run the caption builder unchanged
captions-romanized/ captions-devanagari/   HyperFrames projects (index.html, groups.json, caption_remap.json, assets/)
renders/<name>_captions_<version>.mp4      captioned renders + render logs
work/                                      aligned copy, 16k wavs
```

---

## 1. The pipeline, step by step

### Step 1: create the job
- MCP `chitram_create_job {source}` / CLI `create-job <source> [--job-id ID]`.
- Copies the source into `input/` and records md5 of the original and the copy.

### Step 2: transcribe (Gemini Transcribe 1, Interactions API)
- MCP `chitram_transcribe {job}`.
- Extracts audio exactly as in the approved run: `ffmpeg -i SRC -vn -ac 1 -ar 16000 gemini/audio_16k.wav`. This ignores the container start offset, so transcript times are on the **audio sample timeline**.
- Runs the original `pipeline/original/connectors/gemini-transcribe/interactions_transcribe.py` with `gemini-transcribe-1`: Files API upload, then `POST /v1beta/interactions` with
  `generation_config.transcription_config.mode = {type: verbatim, timestamp_granularities: [word]}`.
  If the google-genai SDK is not installed, the wrapper drives the original `server.py` `gemini_transcribe` tool over stdio, which sends the same Interactions request with plain HTTP.
- **Do not switch models.** Not NepTrans, not faster-whisper, not gemini-3.5-transcribe, not Flash Lite for transcription.
- Output words: `{word, start, end, speaker, language}`. On the approved clip: 115 words.
- Check: read the transcript against the audio timing. Look for missing phrases (see mistake 1).

### Step 3: normalize (Gemini 3.5 Flash Lite)
- MCP `chitram_normalize {job}`.
- Runs the original `pipeline/original/captions/normalize_prompts.py` twice:
  - `--mode romanized`: every token in natural romanized Nepali (Latin), English words in standard English spelling.
  - `--mode devanagari`: Nepali stays Devanagari, English words written phonetically in Devanagari become English spelling, English word + Nepali suffix becomes `video लाई` (space before the suffix).
- Strict 1-to-1: same number of items, same `index`, timestamps unchanged. Batches of 120. A batch that breaks 1-to-1 is retried once.
- `'.'` and `'।'` are stripped from `word`; `model_word` keeps the untouched model output.
- Writes `transcript_<v>_model.json` and copies it to `transcript_<v>_corrected.json`.
- Romanized spelling, set by Suyog on 2026-12-17: write `gardaichhu`, not `gardeichu`; `kinaki`, not `kinki`; and `tar`, not `tara`. The shortened spellings are considered cringe in Nepal. The accepted spellings are stored in `src/chitram/romanized_spellings.json`, keyed by the Devanagari word, and applied after romanized normalization and again after audited corrections. A word that is not in that file is left as the model wrote it. After normalization the pipeline writes `captions/romanized/romanized_review.json`, which lists each romanized Nepali word next to its Devanagari source. Check that file before a render. When Suyog corrects another spelling, add it to `romanized_spellings.json`. Do not rewrite a different Devanagari word that happens to share the same Latin letters, for example तारा stays `tara`. Devanagari captions are unchanged.
- On HTTP 503 or other transient errors the script retries the **same** model with backoff. Do not fall back to another model.

### Step 4: audit the normalized words (review)
- Read both model outputs word by word. The approved run needed these corrections:
  - romanized (16): `bhidiyo`→`video` (x2), `its`→`it's`, `gana`→`gonna` (x2), `i`→`I` (x6), `nat`→`not` (x2), `samwan`→`someone`, `no`→`know`, `but`→`bot` (Grok bot).
  - devanagari (3): `भिडियो`→`video` (x2), `but`→`bot`.
- Apply with MCP `chitram_apply_corrections {job, corrections}`, where `corrections = {"romanized": [{"index": 25, "after": "video", "reason": "..."}], "devanagari": [...]}`.
  It writes `transcript_<v>_corrected.json` in the approved format (adds a `corrections` list, changes only `word`).
- Only fix clear spelling/casing errors of English words. Do not rephrase the speaker. Keep 1-to-1 indices.
- The cut and the captions use the **corrected** files.

### Step 5: analyse the cut (no decisions yet)
- MCP `chitram_analyze_cut {job}`. Runs original `cut_video.py` without `--decisions`.
- It:
  1. probes the container and reads the audio/video start offset (`audio_start - video_start`). On the approved clip the audio starts **0.125375 s** after the video. It copies the source, builds `work/aligned_working.mov` with the audio placed on the video timeline (`aresample=async=1:first_pts=0`), and checks the shift by cross-correlation. Transcript times get `+ transcript_time_shift_s`.
  2. builds the speech map with **Silero VAD, `min_silence_duration_ms = 250`, `speech_pad_ms = 0`**, then refines edges with 10 ms RMS against the recording's own noise floor.
  3. repairs word boundaries for cutting only: word starts are kept, Gemini word ends are clipped to the speech segment end (Gemini ends run through pauses).
  4. proposes retake candidates: similar consecutive word spans on romanized words, the later span within the next 3 speech segments.
- Writes `probe_and_offset.json`, `speech_map.json`, `words_repaired_for_cut.json`, `retake_candidates.json`.

### Step 6: decide retakes (judgement, review in context)
- Read each candidate **with its context** (the `context` field, neighbouring words, the speech map). Decide: discarded retake / false start, or intentional repeat.
- Rules:
  - Retakes are usually **consecutive**: the speaker says a line, stumbles or stops, and says it again. **Keep the last clean take**, remove the earlier one(s).
  - Include filler words that belong to the discarded take (on the approved clip `like` before the first "I am not giving my full effort" was removed with it: words 56-63).
  - A false start at the opening (words 0-2 "To be honest", restarted as "Well, to be honest...") is removed like a retake.
  - **Keep intentional repeats.** Approved examples: "someday it's gonna blow up someday I am gonna be someone" (rhetorical parallel), "edit gardaichhu kin edit gardaichhu?" (deliberate question), "this video" recurring in two different sentences.
  - Record kept repeats in `kept_repeats` with the reason, so the decision is auditable.
- Save with MCP `chitram_set_cut_decisions {job, decisions}`:

```json
{
  "remove_retakes": [{"words": [0, 2], "label": "false_start", "reason": "..."},
                     {"words": [56, 63], "label": "retake", "reason": "..."}],
  "kept_repeats":   [{"candidate": 1, "words": [30, 40], "label": "intentional_repeat", "reason": "..."}],
  "protected_pauses": [],
  "flags": []
}
```

  `words` are **inclusive Gemini word indices**. `protected_pauses` are source times on the aligned (video) timeline.
- If unsure whether a repeat is intentional, keep it and list it in `flags` for Suyog.

### Step 7: apply the cut
- MCP `chitram_apply_cut {job}`. Runs original `cut_video.py --decisions decisions.json` with its **default v2 parameters**. Do not pass other values unless Suyog asks.
- **Pause rule (approved):**
  - A silence is shortened **only if it is longer than 1.5 s** (`--pause-threshold 1.5`). Silences of 1.5 s or less stay exactly as recorded.
  - A shortened silence keeps **0.5 s of air**: about **0.40 s after** the outgoing phrase (`--pad-after 0.40`) and about **0.10 s before** the next word (`--pad-before 0.10`).
  - Silences are measured from the audio (Silero + RMS edges), not from Gemini word ends.
  - Retakes are removed tightly: only the discarded take plus `--retake-margin 0.08` of neighbouring silence. The silence that remains is then judged by the same 1.5 s rule.
  - Opening after a removed false start: if the remaining silence before the first kept speech is > 1.5 s, it is shortened to 0.5 s (`--edge-keep-retake 0.5`).
  - Lead-in without a removed false start: trimmed to 0.2 s. Tail: kept if ≤ 1.5 s, otherwise trimmed to 0.2 s.
  - Cuts snap to frame boundaries. Audio gets 30 ms fades at joins; picture cuts are hard. libx264 CRF 18, AAC-LC 48 kHz stereo 192k, default track, `+faststart`.
- Approved result on grok-bot-test: 65.274 s → 54.967 s, 5 kept ranges, removals: opening false start + lead-in (0-2.767), pause 5.267-7.567, retake 31.6-34.0, pause 36.467-37.867, pause 43.033-44.467.
- `cut_list.json` → `pause_log` lists every gap with remaining silence, action and kept air. Read it.

### Step 8: build captions on the cut timeline
- MCP `chitram_build_captions {job}`. Runs the original `job1-v2/build_captions_cut.py` (which imports `build_captions_3to4.py` → `build_captions_styles.py` → `build_captions.py`).
- These scripts hard-code `/workspace/video-editor/projects/grok-bot-test`. The wrapper builds `overlay/projects/grok-bot-test/` with the caption scripts, the locked templates and this job's corrected transcripts, links the job folder in, links the cut as `grok_bot_test_cut.mp4`, and runs the script in a mount namespace with the overlay bind-mounted on `/workspace/video-editor`. The originals are not modified. See `docs/PROVENANCE.md`.
- What it does:
  - adds the audio offset to caption times, maps word starts through the kept ranges to the cut timeline;
  - clips word ends to the speech-segment end (Gemini ends run through pauses), then maps them;
  - **drops words inside removed retakes / false starts**, so removed words never appear in captions;
  - keeps the earlier 3-4 word grouping; a group that straddles a removal keeps only its kept words; short groups are rebalanced (merged with a neighbour if ≤ 4 words and gap < 0.6 s, or re-split with the previous group);
  - a group appears 0.04 s before its first word and stays until the next group appears (0.04 s before its first word), so the previous group holds across kept or shortened pauses.
- Writes `captions-romanized/` and `captions-devanagari/` with `index.html`, `groups.json`, `caption_remap.json`, and the cut copied to `assets/media/source.mp4`.

### Step 9: render captions
- MCP `chitram_render_captions {job}`. Runs `npx --yes hyperframes@0.10.46 render . -o renders/<name>_captions_<version>.mp4 -f 30` in each project (quality default "looks", CRF 16).
- Output is 55.000 s for the approved clip (one extra frame and ~43 ms silent audio at the end, same as approved).

### Step 10: verify and hand over
- MCP `chitram_verify {job}`: source checksums unchanged, audio stream present and audible (mean volume), removed retake words absent from captions, no `.` or `।`, pause log.
- Also check yourself:
  - `ffprobe` each output: an audio stream exists, AAC, enabled, default.
  - Listen (or measure) at each join in `timeline.json` → `joins_new_time`: no clipped word starts or tails, no clicks.
  - Extract stills around the opening and every join for both caption versions: caption text, colour and position.
  - Confirm the kept takes are present and removed takes are absent (the original `verify_retakes.py` does waveform matching, but it uses fixed file names and times for grok-bot-test).
- Give Suyog the three files (cut, romanized captions, Devanagari captions), before/after duration, the list of removed takes and shortened pauses, corrections applied, and any doubts. **Stop for his review.**

---

## 2. Locked caption style (do not change without Suyog)

- Component: HyperFrames `caption-pill-karaoke` markup/CSS merged into the host composition, words written into the HTML.
- Size **25 px** (template 20 px replaced by the builder).
- Spoken word **#fcbe11**, unspoken **#A6A6A6**; colour fade 0.1 s, starting 0.05 s before the word.
- **3-4 displayed words** per group.
- Latin: **Inter 450**, letter-spacing **-0.03em**.
- Emphasized romanized words: **Cormorant Garamond Italic 350**, letter-spacing **-0.055em**, 1.2em.
- Devanagari: **Noto Sans Devanagari 350**, letter-spacing **-0.065em**, 0.95em.
- Faint black stroke (`-webkit-text-stroke: 0.35px rgba(0,0,0,0.55)`), **no white/pill background**, **lower centre** (group top 540 px on 1280x720).
- Emphasis list is in `build_captions.py` (`is_emph`): brand names and a few key words. Do not extend it without approval.
- **No full stops `.` and no purnabiram `।`** in captions. Commas, `?` and `!` stay.
- Two versions every time: romanized, and Devanagari + English.
- Not yet: loudness-based bold/italic emphasis (seen at competitor Kalakar). Noted for later only.

---

## 3. What went wrong before, and what to do instead

| # | Mistake | What to do |
|---|---|---|
| 1 | **NepTrans missed speech**: the local NepTrans v4 transcript dropped spoken words. | Transcribe with **Gemini Transcribe 1 via Interactions API**, verbatim, word timestamps. Read the transcript and flag doubtful words. |
| 2 | **Gemini word ends run through pauses**: a word's `end` often extends into the following silence, so pauses looked shorter and caption words stayed "active" in silence. | Use word **starts** as anchors. For cutting and caption ends use the speech map (Silero + RMS). `repair_words` and `build_captions_cut.py` already clip ends. |
| 3 | **Silero default `min_silence_duration_ms = 2000`** merges speech across pauses shorter than 2 s and hides them. | The working cut uses **250 ms** (`--min-silence-ms 250`, the default of the v2 script). Do not change it. |
| 4 | **Audio offset 0.125375 s**: the source audio starts 0.125375 s after the video, and the transcript was made from audio extracted without that offset. Ignoring it shifts every cut and caption. | Let `cut_video.py` detect and apply the offset; caption times get `+ transcript_time_shift_s`. Check `probe_and_offset.json`. |
| 5 | **Old 0.5 s pause rule was too aggressive**: cutting every pause over 0.5 s felt mechanical, because short gaps are normal breathing room. | Cut only pauses **longer than 1.5 s** (approved by Suyog). |
| 6 | **Tight joins of 0.05-0.07 s clip** words and sound rushed. | Keep **0.5 s of air** on shortened pauses (0.40 s after + 0.10 s before). Never close a pause completely. |
| 7 | **Silent-playback report although the file had audio**: a delivered render was reported as having no audio, but the file had a stereo AAC track at normal level (about -23.5 dB). The cause was on the playback side. | Before saying audio is missing, check with `chitram_probe_audio` / `ffprobe` (stream present, enabled, default) and `volumedetect` (mean level). If the file is fine, say so and offer another container/format or a download. |
| 8 | **Flash Lite 503**: the normalization model sometimes returns 503. | Retry the **same** model (`gemini-3.5-flash-lite`) with backoff, as the script does. Do not switch models. |
| 9 | **Removed retake words in captions**: words from a discarded take could remain on screen. | Captions drop token indices in `remove_retakes` and words whose start falls in a removed range. Check `caption_remap.json` → `dropped_token_indices` and `chitram_verify`. |
| 10 | **Caption times on the wrong timeline**: captions timed on the source timeline drift after cuts. | Always remap to the cut timeline through `cut_list.json` keep ranges (step 8). |
| 11 | **Split groups**: after dropping removed words, groups were left with 1-2 words. | The builder rebalances/re-splits short groups. Check `caption_remap.json` → `notes` and group sizes in `groups.json`. |
| 12 | **Original video safety**: edits must never touch the source. | Work on the job copy. `cut_video.py` also copies the source into `work/`. Verify md5 before and after. |
| 13 | Normalization spelling: English words romanized phonetically (`bhidiyo`, `gana`, `nat`), `i` lowercased, `but` for "bot". | Audit and apply corrections (step 4). |

---

## 4. Edge cases

- **Pause exactly 1.5 s**: kept (only *longer than* 1.5 s is shortened).
- **Pause next to a removed retake**: judge the silence that *remains* after the tight retake removal. On the approved clip the 3.52 s gap around the retake left 1.115 s, so it was kept.
- **Deliberate dramatic beat** longer than 1.5 s: it will be shortened by default. If it is clearly intentional, add it to `protected_pauses` (aligned source times) and mention it to Suyog.
- **Opening false start**: removed with the lead-in; remaining opening silence > 1.5 s is cut to 0.5 s before the first kept speech.
- **Loud non-speech sound at the very start** (approved clip 0.13-0.28 s): removed with the lead-in.
- **Retake at the very beginning** (`w0 == 0`): removal starts at 0.0.
- **Several retakes of the same line**: keep the last clean take; remove each earlier take by its word range.
- **Non-consecutive repeated phrase** in different sentences: usually not a retake; keep.
- **Immediate single-word repetitions** (stutters) are only flagged (`immediate_word_repetitions_flag_only`), not removed automatically.
- **Uncertain transcript word** (approved clip word 53 बाचेको / bacheko): keep it, flag it, do not let it drive cuts.
- **Source without audio**: `cut_video.py` exits with "no audio stream".
- **Normalization not 1-to-1 after retry**: the output has `issues`; fix by review before cutting, because word indices must line up across transcript, romanized and devanagari.
- **Corrections input**: `index` must equal the word's own `index`; otherwise the tool refuses.
- **Re-running a step** overwrites that step's outputs in the same job. Create a new job if an earlier result must be kept.
- **Caption builder path**: if user namespaces are unavailable, the wrapper uses a temporary copy with only the legacy path prefix replaced and logs it (`mode` in the result). Check `mode` if caption output looks wrong.
- **Vertical video**: `create_job` records aspect ratio. Vertical stays vertical. Landscape stays landscape unless `chitram_make_vertical` is called. That crop is 9:16 and locked: the face is found, one horizontal crop position is chosen for the whole clip (the median of the trusted face positions), and that position is held for the entire video. The tracker prefers the alt2 Haar cascade and does not pick the largest box, because a curtain or background can look like a bigger face. A profile turn or a brief false detection far from the last trusted face is ignored when choosing that locked position. If no face is found, or OpenCV has no CascadeClassifier, the crop is centred and `vertical_crop.json` records the fallback. `vertical_crop.json` also records the locked crop x. Caption position scales from the approved lower-centre placement.
- **Other languages**: the normalization prompts are for Nepali-English code-switching.
- **Editable timeline**: the automatic pause/retake cut is the starting point. `chitram_edit_timeline` can change keep-range boundaries, restore a removed section, or remove a section. Captions are rebuilt so timing follows the edited cut. The automatic cut is kept in `cut_list.automatic.json`.
- **Caption text, position, style**: `chitram_edit_caption_text` edits one version. `chitram_set_caption_position` stores a dragged position (fractions of the frame). `chitram_set_caption_style` sets typography, colours, and transitions for the whole video or selected groups. The approved look stays the default. Custom font upload is not supported. Letter transitions split Devanagari grapheme clusters. No particle burst.
- **Local editor**: `python3 -m chitram editor JOB` serves a small page for timeline, caption text, drag position, and style.

---

## 5. MCP tools

| Tool | Purpose |
|---|---|
| `chitram_doctor` | environment check |
| `chitram_get_skill` | this document |
| `chitram_create_job` | copy source into a new job |
| `chitram_list_jobs`, `chitram_job_status` | inspect jobs |
| `chitram_transcribe` | step 2 |
| `chitram_normalize` | step 3 |
| `chitram_apply_corrections` | step 4 |
| `chitram_analyze_cut` | step 5 |
| `chitram_set_cut_decisions` | step 6 |
| `chitram_apply_cut` | step 7 |
| `chitram_build_captions` | step 8 |
| `chitram_render_captions` | step 9 |
| `chitram_verify`, `chitram_probe_audio` | step 10 |
| `chitram_probe_aspect` | detect aspect ratio and orientation |
| `chitram_make_vertical` | crop landscape to 9:16 with face tracking |
| `chitram_get_timeline`, `chitram_edit_timeline` | read or manually edit keep ranges |
| `chitram_edit_caption_text` | edit caption text for one version |
| `chitram_set_caption_position` | store dragged caption position |
| `chitram_set_caption_style` | typography, colours, transitions |

The skill is also available as MCP resource `chitram://skill` and MCP prompt `chitram`.

## 6. Reproducing the approved video

`examples/grok-bot-test/` holds the approved inputs (`inputs/`) and outputs (`expected/job1-v2/`). `tests/test_repro_grok.py` reruns the cut and caption steps from those inputs and compares. See README.md.

## 7. Learned rules (add dated rules from Suyog's corrections)
- (2026-12-16) Cut a pause only if longer than 1.5 s; keep 0.5 s air (0.40 s after + 0.10 s before). Approved by Suyog.
- (2026-12-16) Captions must be remapped to the cut timeline and must not show removed retake words.
- (2026-12-22) Timeline is editable after the automatic cut. Caption text, dragged position, per-caption style, typography, and in/hold/out transitions can be changed. Approved look and pause rule stay the default.
