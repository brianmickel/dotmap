# Viewer performance

**Measured:** 2026-11-29 · **Script:** `scripts/framerate.py` · **Raw results:** `data/perf/framerate.json` (not in git)

## Playback frame rate

The animation holds 60 frames per second at full zoom and at zoom 12 over Providence, for both the 3-period race layer and the 23-period jobs layer. No frame took longer than 16.8 ms.

| Layer | Zoom | Dots in view | Playback | Median frames per second | 95th percentile frame | Worst frame |
|---|---|---|---|---|---|---|
| race ethnicity | 12 | 207,618 | 2.8 s | 59.9 | 16.7 ms | 16.8 ms |
| race ethnicity | 14 | 106,296 | 2.6 s | 59.9 | 16.7 ms | 16.8 ms |
| jobs by sector | 12 | 154,612 | 26.7 s | 59.9 | 16.7 ms | 16.8 ms |
| jobs by sector | 14 | 197,818 | 26.8 s | 59.9 | 16.7 ms | 16.8 ms |

## How it was measured

- **Browser:** the installed Google Chrome, headless, through Playwright, at 1440 × 900.
- **Renderer:** `ANGLE (Apple, ANGLE Metal Renderer: Apple M4 Max, Unspecified Version)`. This is the laptop's GPU through Metal, not software rendering. A low-end GPU or a phone was not tested.
- **Method:** the script waits for the map to settle, presses Play, and records the interval between animation frames until playback reaches the last period.
- **Guard:** the script fails if the viewer loaded a different layer than requested. A first run silently measured the race layer twice, because the jobs layer was missing from the layer index.
- **Animation cost:** each frame changes one style expression (`circle-opacity`), and MapLibre re-evaluates it per dot on the GPU. Tiles are not reloaded during playback.

## Not yet measured

- Phones and integrated GPUs.
- Frame rate at zooms 4 to 10 over a whole state. Since the pipeline thins dots itself ([D9](decisions.md#d9-thin-dots-below-full-zoom-by-each-dots-own-random-value-one-fraction-per-zoom)), no tile below full zoom holds more than 50,000 dots, so these zooms should be no heavier than the zoom-12 case.
- Time to first render on a cold cache over a real network; these runs read tiles from a local server.
