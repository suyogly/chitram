---
name: job2-beat-map
description: DRAFT. Job 2 of the video editor: plan where graphics, zooms and B-roll go by splitting the cut into beats and assigning a visual state to each. Produces beat_map.json. Stops at Gate 2.
---

# Job 2: The Beat Map

Goal: decide where visuals belong before building any (05:28). Plan only; no graphics yet.

## Restraint
Asked to "add graphics", agents put something on almost every line, which looks cheap and busy (05:40). Graphics were on screen only about a quarter of the time in the reference demo; the rest is just the face (06:42). Treat ~25% as a guide, not a quota.

## Steps
1. Read job1/timeline.json (shifted words) and the jump-cut list.
2. Split the video into beats (a beat = one idea/sentence or a short run of them).
3. Assign each beat one state:
   - **face**: default. Just the speaker.
   - **small-graphic**: a card/label/number over the frame, only when the line says a number, a list, or a keyword worth showing.
   - **full-screen-graphic / b-roll**: only when the line names something the viewer can picture (a place, a website, an object, an abstract idea).
   - **punch-in**: a scale change on the face, useful across jump cuts or on hooks/emphasis. (The reference video names three states per beat - face, small graphic, full screen - and handles punch-ins/effects in Job 5; keep punch-ins as a camera field on any beat.)
   Rule from the video: "Only give a beat a graphic if I say a number, a list, or something you can picture" (06:12).
4. For each beat record: id, start, end (new-timeline seconds), spoken text, state, planned visual (what it shows, exact on-screen text), camera (scale, punch-in or creep), b-roll need (picture-able? candidate source), anchor word (the word the visual should land on), and **reason**.
5. **Number check**: every number spoken must match what appears on screen ("I said three steps and the screen showed six boxes", 06:12-06:42). List every spoken number/list in beat_map.json with its count and confirm the planned items match.
6. Placement notes per graphic: which side/zone is free of the face (check a frame at that time), so Job 3 starts from a sensible layout.

## Output: job2/beat_map.json
`{ "video": ..., "format": "16:9|9:16", "graphic_coverage_estimate": 0.xx, "numbers_check": [...], "beats": [...] }`

## Gate 2
Show Suyog the beat list (table), coverage estimate, and the numbers check. STOP until he approves.

## Learned rules
- (add dated rules from Suyog's corrections here)
