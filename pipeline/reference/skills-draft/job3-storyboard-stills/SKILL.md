---
name: job3-storyboard-stills
description: DRAFT. Job 3 of the video editor: lock Suyog's look in design-system.json and render static PNG storyboard stills of every planned graphic on real frames. Stops at Gate 3.
---

# Job 3: Your Look + Storyboard Stills

## Design system (taste comes from Suyog, 03:05, 07:12)
1. If /workspace/video-editor/assets/design-system.json exists, load it. Multiple looks are allowed (08:47).
2. If not (or Suyog wants a new look): ask for 2-4 screenshots of designs he loves (Pinterest, Dribbble, any site), or read references he points to in his Figma (read-only). First DESCRIBE the colours, fonts and mood back to him before building anything; a wrong sentence is cheaper to fix than every graphic (07:44).
3. Save: ONE accent colour, TWO fonts (a Devanagari-capable face plus a Latin face that pair well; e.g. Hind is installed on the box, verify glyph coverage for conjuncts), spacing scale, corner radius, card style, caption style, and later the motion rules.
4. Test the look: three test stills on frames from his video - a title, a big number, and a list of three things (08:16). Take one note at a time so each change is visible. To change the look later, edit design-system.json and rebuild from it; never hand-fix single graphics.

## Storyboard stills (approve before anything moves, 08:47)
1. For every non-face beat in beat_map.json, build the graphic in its final, landed state using the HyperFrames project (job4/hf) or plain HTML, and render a PNG with `hyperframes snapshot --at <t>` (or a headless Chrome screenshot). Composite onto the REAL frame from tight_aroll.mp4 at that beat's time.
2. Put the spoken words under each still (09:18) and assemble storyboard.html / a contact sheet in job3/storyboard/.
3. Check every still for: a graphic covering the face or glasses (the reference first stills had cards touching the glasses because he leaned right, 09:18); Devanagari or English text running off the edge or outside the title-safe box; anything else off. Fixing a PNG takes seconds; re-rendering video takes minutes.
4. Notes on a frame change only that frame.

## Gate 3
Show Suyog the storyboard. STOP until he approves look and placement.

## Learned rules
- (add dated rules from Suyog's corrections here)
