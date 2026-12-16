---
name: job4-motion-graphics
description: DRAFT. Job 4 of the video editor: animate the approved storyboard stills in HyperFrames with subtle motion, reusing the graphics library. Stops at Gate 4.
---

# Job 4: Motion Graphics (HyperFrames)

## Motion rules
- If Suyog has not defined motion taste, ask for 2-4 short videos of motion he likes and add "how they move" to design-system.json (09:18-09:50). Left alone, default AI motion is fast and bouncy (09:18).
- Default style from the reference: a graphic fades in or slides a little, once, just BEFORE he says the word it matches (09:50). Land still; no floating/pulsing loops, no bounce on UI.
- Cards over a talking head (HyperFrames overlays guidance): fade in ~0.4 s power2.out, out ~0.35 s power2.in; a static card goes dead after ~8 s. Overlay scenes need a transparent root.
- Entrances from the beat's anchor word: start ~0.1-0.3 s before the word onset in timeline.json.

## HyperFrames usage on the box
- Scaffold: `hyperframes init job4/hf --skip-skills`. Copy tight_aroll.mp4 to job4/hf/assets/.
- Put the A-roll as a `<video class="clip" muted>` (or with data-has-audio) from 0 to the cut length; root data-duration = cut length (ffprobe). Root data-width/height = target format.
- Each graphic = its own sub-composition in compositions/, mounted with data-start/data-duration and data-track-kind="graphics"; captions go in ONE host with data-track-kind="captions".
- Each composition builds one paused GSAP timeline and registers `window.__timelines["<id>"] = tl`. No clock time, randomness, timers or infinite repeats. Don't tween display/visibility on .clip elements. Don't put CSS transforms on elements GSAP transforms.
- Check: `hyperframes lint`, then `hyperframes check --json` (fix errors). Look: `hyperframes snapshot --at ...`. Optional: <name>.motion.json assertions (appearsBy, staysInFrame) to prove timing and that text stays in frame.
- Render drafts with `--quality draft`; final with `--quality delivery`. Verify with ffprobe.

## Reuse before building (14:27-14:57)
1. Search /workspace/video-editor/assets/graphics-library/ first (rolling number counter, 3-card fly-out, keyword caption, lower third...). Clone and change text/timestamps.
2. Also search the HyperFrames registry: `hyperframes catalog --query "<what the beat should do>" --json` (English queries), install with `hyperframes add <name>`.
3. Build new only when nothing fits; after approval save it to the library with a short README (variables, timing).

## Build one, then batch (10:22)
Build and verify ONE graphic first; get Suyog's look at it if it is a new type. Then build the rest (in parallel if possible) using the approved one as the pattern.

## Gate 4
Show a draft render or preview plus snapshots of each graphic's landed state. STOP until he approves.

## Learned rules
- (add dated rules from Suyog's corrections here)
