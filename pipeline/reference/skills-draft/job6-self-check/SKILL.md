---
name: job6-self-check
description: DRAFT. Job 6 of the video editor: inspect the finished video frame by frame in two passes, fix only the broken moments, ask Suyog to listen with headphones, and write corrections back into the skills. Stops at Gate 6.
---

# Job 6: Self-Check & Skill Evolution

"Does this look good?" gets a yes because nothing was watched (16:32). Actually look at frames.

## Extract frames
- Around every cut/jump cut in timeline.json: frames just before and after.
- Around every graphic/B-roll entrance and exit in beat_map.json: a strip (e.g. -0.3 s, start, +0.2 s, middle, end).
- `ffmpeg -ss <t> -i final_edit.mp4 -frames:v 1 job6/self_check_frames/<beat>_<t>.jpg`, or `hyperframes snapshot --range a,b --frames N`. Tile strips with ffmpeg `tile` for contact sheets. Also re-transcribe final_edit.mp4 with NepTrans to catch duplicated words left by cuts and to compare word times.

## Pass 1: motion (16:32)
- A graphic that plays twice.
- A graphic that flashes by too fast.
- Text that shows up AFTER he already said it.
- (Reference demo find: a full-screen graphic popped on instead of fading in, 17:04.)

## Pass 2: the speaker and sync (16:32-17:04)
- A graphic covering his face.
- A word he said twice (bad cut).
- Lips not matching the voice.

Two separate passes: "hunting for everything at once is how things get missed" (17:04).

## Fix
Fix only the broken moment/second; leave the rest exactly as it was. Re-check the fixed spots.

## Human audio listen
The check only looks at pictures and cannot hear bad sound (17:35). Suyog listens once with headphones for pops, loud SFX, music level, and lip sync.

## Corrections become rules
When Suyog gives a note: "Fix it and then update the rule in my skill so this mistake never happens again" (17:04). Fix the item, identify which job caused it, and propose/add the rule to that job's "Learned rules".

## Gate 6
Deliver review.md (findings, fixes, remaining doubts), the contact sheets and the final file. STOP for his final okay. Delivery to Suyog (chat attachment or Drive upload) only when he asks.

## Learned rules
- (add dated rules from Suyog's corrections here)
