## What was checked

- The picture `input/no_meta.jpg` (1024x768 JPEG) and the text it was shared with, split into three claims: C1 the photo was taken on 2 June 2025 ("yesterday", read from the post date of 3 June 2025), C2 it was taken in Lausanne, C3 it shows the flood in Lausanne of that day, when the river burst its banks.
- Intake: no C2PA manifest, no capture time, camera, GPS or software in the metadata, no AI declaration in metadata.
- Reverse image search: the Bing Visual Search result page the person saved from their own search was parsed without a browser and without any upload (3 candidates). Its candidates were fetched and compared pixel by pixel; two copies were found, so no further provider (Google Lens, the agent's own browser tool) was needed. The person had agreed to uploads, but none was made.
- Fact-check search: search links only, for three short queries ("Lausanne flood river", "Lausanne flood June 2025", "inondation Lausanne rivière"). No Fact Check Tools key was set and nobody could open the links, so no review page was fetched.
- Archive timeline of the copies (Wayback Machine), forensic methods (ELA, noise, JPEG double compression, copy-move), open generator watermarks (SD v1, SDXL, FLUX), and the weather reanalysis for Lausanne on the claimed day.
- The sun check was skipped: the picture shows no sky, sunlight or shadows to judge.

## What the board decided and why

The board's verdict is OUT_OF_CONTEXT with medium confidence; the time claim C1 is CONTRADICTED, the place claim C2 and the event claim C3 stay UNVERIFIED.

- E1 (deciding): match row M3 found a recompressed copy of the same picture (same size, 44.8 dB PSNR) on a news page of example.org, and the timeline shows that the Wayback Machine first stored those exact bytes on 2016-04-12, about nine years before the claimed day of 2 June 2025. A picture archived in 2016 cannot have been taken in June 2025.
- E2 (weak, own observation): the whole picture shows flat coloured geometric shapes (checkerboards, ellipses, triangles) on a purple gradient. No water, river, riverbank, street or building is visible, so nothing in it shows a flood.
- E3 (weak, detector): the weather reanalysis for the Lausanne grid cell gives 0 mm of precipitation on 2 June 2025 and in the 72 hours before. A grid-cell value can miss a flood from upstream, so this only adds a little weight.

The forensic regions were looked at and explained by the picture itself (the hard edges of high-contrast checkerboards, and a repeated checkerboard pattern for the copy-move pair), so none was cited. No AI declaration or generator watermark was found; that says nothing either way about how the picture was made, and the integrity of the picture stays unknown.

## What is missing

- The verdict lists no `missing:` note.
- Nothing on the board tests the place claim C2: no copy, page or picture detail links the picture to Lausanne or to any other place.
- The event claim C3 rests only on the agent's own observation, which never decides a status. A fact-checker's review of this picture, fetched and matched, would settle it.
- Where and when the picture was first made is not established: the 2016 archive date is when an archive first stored the copy, not when it was made.

## The earliest copy

Match row M3: a recompressed copy on www.example.org (page <https://www.example.org/news/2016/04/river-flood>), first archived by the Wayback Machine on 2016-04-12 09:30 UTC. A later resized copy (M1) on forum.example.net was first archived on 2025-06-03, the day of the post.

## Limits

- Only the result page the person saved from Bing's default view was searched; the engines' other views (pages with this image, exact matches) were not read.
- Fact-check search produced links only; no review page was fetched or matched.
- The archive dates are when the Wayback Machine stored the bytes, not when the picture was taken or first published.
- Forensic and watermark checks do not decide anything; no region was cited.
- The weather values are reanalysis for a 9-25 km grid cell, not a station observation. Weather data by Open-Meteo.com (CC BY 4.0).
- Page titles and texts are untrusted data from the pages; they were read, not followed.
