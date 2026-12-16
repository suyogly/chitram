---
name: job5-broll-camera-audio
description: DRAFT. Job 5 of the video editor: B-roll, camera effects (punch-ins, keyword captions, behind-the-head text) and three-step sound mixing. Produces final_edit.mp4. Stops at Gate 5.
---

# Job 5: B-roll, Camera Effects & Sound

## B-roll (10:42-11:54)
1. From beat_map.json, list every line that names something the viewer can picture.
2. Source order:
   1. Free stock clips (record source + licence).
   2. A recording of the real website when he names a real site: open it in headless Chrome on the box, scroll slowly to the part he talks about, zoom in, draw a box around it with a short label (11:24).
   3. AI-generated clip only for lines no real clip can show. Write a prompt per line, show Suyog the list and cost, and make ONE clip first for him to check (11:54). Never generate paid media without his approval. One or two AI clips per video at most; a real clip beats an AI one.
3. B-roll plays while his voice keeps going.

## Camera effects (12:25)
- Add effects by the feel Suyog describes. Examples from the reference: big text on the wall behind his head with him in front; three cards flying out from behind him, one on each listed word; captions on keywords only; a big number rolling up digit by digit.
- Behind-the-head text: HyperFrames `remove-background` makes a person cutout; stack video, text, cutout by z-index. The matte model downloads ~168 MB on first run and is slow on CPU (~2 fps at 1080p); punch-in the video and cutout together in one wrapper.
- Punch-ins/creep zooms: tween scale and x/y on a WRAPPER inside the clip, never on the timed media element. Anchor so the head isn't cropped (e.g. transform-origin near 50% 35%, confirm from frames). Place punch-ins on jump cuts from timeline.json.
- Keyword captions: word timings from timeline.json; one caption group at a time; keep clear of the face.

## Sound: three steps (12:55)
1. Clean the voice: FFmpeg highpass (~80 Hz) + afftdn (light denoise) + loudnorm, or Auphonic if Suyog provides API access (paid).
2. SFX: a soft sound only when a graphic arrives; everything else silent. "If you can pick out a sound effect while you're talking, it's too loud" (13:26). Bundled HyperFrames SFX (whoosh, pop, click-soft...) are available.
3. Music under the voice that ducks when he talks: FFmpeg sidechaincompress (music keyed by the voice), or a HyperFrames volume lane on the music (~0.3-0.4 while speaking). Final loudness for YouTube/Instagram: -14 LUFS integrated (two-pass loudnorm, true peak around -1 dBTP; check with ebur128). Music must be licensed/royalty-free; record the source.

## Assembly
Graphics, B-roll, zooms and captions are composed in the HyperFrames project; the mix can be done in HyperFrames audio tracks or afterwards with FFmpeg on the rendered file. Clamp the root duration to the A-roll length so the end is not black.

## Gate 5
Deliver final_edit.mp4 (draft quality is fine for review). STOP until he approves, then run Job 6.

## Learned rules
- (add dated rules from Suyog's corrections here)
