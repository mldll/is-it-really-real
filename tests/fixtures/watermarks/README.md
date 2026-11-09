# Watermark reference fixtures (M4-04)

Pictures with the open `dwtDct` payloads of `skills/is-it-really-real/data/ai-watermarks.json`,
embedded by the reference encoder of `invisible-watermark` 0.2.0
(<https://github.com/ShieldMnt/invisible-watermark>, MIT), and `manifest.json` with what the
reference decoder reads from each. `tests/test_irr_common_watermark.py` checks the skill's
decoder (`irr_common/watermark.py`) and the test-only encoder port (`tests/watermark_encoder.py`)
against them.

Status: **not recorded yet.** Running the package's code needs the maintainer (see the task
spec `docs/dev/tasks/M4-04-aigen-watermarks.md`); the tests that read the manifest are skipped
until then.

## Contents (once recorded)

| File | What |
|---|---|
| `<rule>.png` | `seeded_picture(seed, width, height)` (`tests/watermark_encoder.py`) with the rule's payload, encoded on the BGR array as the generators' reference code does |
| `sdxl-diffusers-rgb.png` | the SDXL payload encoded on the RGB array, as Diffusers 0.19.0-0.27.x did |
| `<rule>-q90.jpg` | `<rule>.png` saved as JPEG quality 90 (Pillow) |
| `manifest.json` | per file: rule, channel order, the bits the reference decoder reads; per picture: whether the port's encoder gives the same pixels and the bits the reference decoder reads from the port's output; tool versions |

Pictures, seeds and sizes: `PICTURES` in `record.py` (the same as `PORT_PICTURES` in the tests).
All are synthetic, generated from a seed: no licence beyond the project's (MIT). Total under
1 MiB (a test checks it).

## Recording

In a separate virtual environment, never the project's (the package's `__init__.py` imports
`torch`, so `record.py` loads `imwatermark/maxDct.py` by file path):

```bash
uv venv refenv
uv pip install --python refenv/bin/python PyWavelets==1.8.0 opencv-python-headless==4.14.0.94 numpy==2.5.4 pillow==13.0.0
pip download invisible-watermark==0.2.0 --no-deps -d dl
unzip dl/invisible_watermark-0.2.0-py3-none-any.whl -d dl/iw
refenv/bin/python tests/fixtures/watermarks/record.py --maxdct dl/iw/imwatermark/maxDct.py
```

Then record the JPEG bit errors in the task spec's Decisions and in `JPEG_Q90_BIT_ERRORS` of
`tests/test_irr_common_watermark.py` (AC2; the test fails until they are filled in) and commit the pictures and
the manifest with the date and versions it states.
