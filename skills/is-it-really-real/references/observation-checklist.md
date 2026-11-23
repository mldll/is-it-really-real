# Observation checklist

What to look at in the picture, how to cut a crop of it, the closed vocabulary of the sun
check, and what an observation can and cannot show. An observation is your own reading of
pixels: weak evidence (`observed`, origin `agent`, cap 3) that never decides a verdict alone,
but often tells you which record to look for.

## Contents

- [How to look](#how-to-look)
- [Dating cues](#dating-cues)
- [Place cues](#place-cues)
- [Event cues](#event-cues)
- [Editing and generation cues](#editing-and-generation-cues)
- [Cutting a crop](#cutting-a-crop)
- [Sun vocabulary](#sun-vocabulary)
- [What an observation can and cannot show](#what-an-observation-can-and-cannot-show)

## How to look

1. Look at the whole picture first (the subject under `input/`, or every keyframe of a video
   under `intake/keyframes/<sha8>/`), then at the areas the cues below name.
2. For each area you judge, cut a crop with `crop.py` and look at the crop: your item cites the
   crop, and the evidence image draws its box on the subject.
3. Compare with the claims, one at a time. Write down what you see, not what it implies
   ("the shop signs are in Polish", not "this is Poland").
4. Look for people only as part of the scene. Never identify a person, never search for a face,
   never describe a person's identity, ethnicity or character.

## Dating cues

- Season: leaves, snow, crops in fields, clothing for heat or cold.
- Time of day: the sun's height and shadows (the sun check below), street lights on, a dark
  sky.
- Objects of an era: vehicle models and number-plate formats, phones, shop fronts, posters with
  dates, a building that was built or demolished at a known time (a record of that date is a
  page to fetch, not an observation).
- Picture properties: a frame, a timestamp burnt into the corner, film grain, a resolution or
  aspect ratio of an older device. A burnt-in date is what the camera was set to.

## Place cues

- Writing: the language and script of signs, the format of street names, phone numbers and
  number plates.
- Built environment: architecture, road markings, traffic side, the shape of street lamps and
  bollards, power lines.
- Landscape: mountains, coastline, vegetation; a landmark that can be compared with a
  reference picture of the claimed place (fetched with `fetch.py --url`, then compared by eye:
  an `observed` item citing a crop of each). A fetch after the timeline makes it partial: run
  `match.py` and `firstseen.py` again before step 8.

## Event cues

- Does the scene show what the claimed event would leave (flood water at the claimed depth,
  smoke, a crowd, damage), and only that?
- Banners, uniforms, flags and vehicles named in the context: right for the claimed place and
  time?
- Weather in the picture against the claimed day (the weather check records the claimed hours).

## Editing and generation cues

- At every region `forensics.py` ranks: crop it and look for a hard edge, a repeated texture,
  a mismatch of noise, blur or lighting. A region you can explain (text, a bright sky, a
  repeated window) is no finding.
- Shadows and reflections that disagree with each other or with the light source.
- AI-typical errors: hands and fingers, text that is not quite letters, earrings or glasses that
  differ left and right, patterns that melt into each other, background objects that merge.
  These are observations, never proof: real photos have them too, and current generators avoid
  many of them.
- A visible watermark or logo of a photo agency or a broadcaster: an observation of the
  picture's source or a sign that a copy exists, filed without a family (never `watermark`,
  `evidence-for-agents.md`, "Never do").

## Cutting a crop

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/crop.py --run <run> --from input/<name> --box <x>,<y>,<w>,<h>
uv run ${CLAUDE_SKILL_DIR}/scripts/crop.py --run <run> --from intake/keyframes/<sha8>/kf-0002.png --box <x>,<y>,<w>,<h> --zoom 3
```

- The box is left, top, width and height in the pixels a person sees (EXIF orientation
  applied); `intake.md` gives the picture's size. Sides at least 8 px; a zoom of 2-8 enlarges
  nearest-neighbour (sides at most 4096 px).
- Sources: the subject under `input/`, a keyframe, a fetched picture under `pages/images/`, or
  an earlier crop. Pictures under `search/browser/` are refused: saved result pages show the
  person's search, not the subject.
- Cut tight around what you name, with a little context; zoom small details so they can be
  seen in the report. A crop shows where you looked, not what is there.

## Sun vocabulary

`context.py sun --shows <word>` takes these words only (repeat `--shows` for several):

| Word | Use for | Decides |
|---|---|---|
| `direct-sunlight` | hard shadows cast by the sun, a sunlit outdoor scene | mismatch when the sun never rose above -2 degrees |
| `night-sky` | an outdoor sky that is dark | mismatch when the sun never fell below +10 degrees |
| `clear-sky` | a cloudless sky | recorded only |
| `overcast` | a fully clouded sky, no hard shadows | recorded only |
| `rain-falling` | rain visible in the air | recorded only |
| `wet-ground` | wet streets, puddles | recorded only |
| `snow-falling` | snow visible in the air | recorded only |
| `snow-lying` | snow on the ground or roofs | recorded only |
| `flooding` | standing or flowing flood water | recorded only |

`--shadow-azimuth DEG` records a shadow's direction as you read it (0-360 degrees from north;
recorded only). Use an outdoor crop: a lit room or a moonlit long exposure is neither
`direct-sunlight` nor `night-sky`. Twilight is neither: the margins (-2 and +10 degrees) exist
for dusk and dawn, so choose a decisive word only when the scene is plainly sunlit or plainly
night.

## What an observation can and cannot show

- It can point to a contradiction (snow on a claimed summer day, a sunlit scene at a claimed
  midnight, signs in another language) and so to the record that would decide it (the sun
  check, a fetched reference page, an earlier copy).
- It can support a claim weakly ("water covers the street", for a flood claim), strength 2-3.
- It cannot decide a verdict: `observed` items are never gate items, and all of them together
  are one origin (`agent`).
- It cannot say who made the picture, whether a person in it is who the context says, or that
  a picture is AI-generated or edited: those need records (`intake.py`, `match.py`,
  `firstseen.py`).
- An observation contradicting `H:authentic` (your own doubt) may lower `AUTHENTIC`; it never
  raises another verdict.
