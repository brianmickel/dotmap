"""Measure the viewer's frame rate while the animation plays.

Opens the viewer in the installed Google Chrome, waits for the map to settle, presses Play,
and records the interval between animation frames until playback ends. Reports the WebGL
renderer, so a software-rendered result is never mistaken for a GPU one.

Usage: uv run python scripts/framerate.py [--headed] [--port 8793]
Writes data/perf/framerate.json and prints a table.
"""

import json
import socket
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CASES = [
    ("race_ethnicity", 12, 41.824, -71.413),
    ("race_ethnicity", 14, 41.8095, -71.4245),
    ("jobs_by_sector", 12, 41.824, -71.413),
    ("jobs_by_sector", 14, 41.824, -71.413),
]
MEASURE = """async () => {
  const gl = document.createElement('canvas').getContext('webgl2');
  const dbg = gl && gl.getExtension('WEBGL_debug_renderer_info');
  const renderer = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : (gl ? gl.getParameter(gl.RENDERER) : 'none');
  const frames = [];
  let last = performance.now();
  let done = false;
  const tick = now => { frames.push(now - last); last = now; if (!done) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  document.getElementById('play').click();
  const start = performance.now();
  while (window.dotmap.t < 1 && performance.now() - start < 60000) await new Promise(r => setTimeout(r, 100));
  done = true;
  const rendered = window.map.queryRenderedFeatures({layers: ['dots']}).length;
  return {renderer, frames: frames.slice(2), seconds: (performance.now() - start) / 1000, rendered};
}"""


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def summarise(frames):
    f = sorted(frames)
    pct = lambda q: f[min(len(f) - 1, int(q * len(f)))]
    return {"frames": len(f), "median_fps": round(1000 / pct(0.5), 1), "p95_frame_ms": round(pct(0.95), 1),
            "worst_frame_ms": round(f[-1], 1), "share_over_33ms": round(sum(x > 33.4 for x in f) / len(f), 3)}


def main():
    headed = "--headed" in sys.argv
    port = free_port()
    server = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "serve.py"), "--port", str(port)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    results = []
    try:
        time.sleep(1)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, headless=not headed,
                                        args=["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"])
            for layer, zoom, lat, lon in CASES:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{port}/viewer/?layer={layer}&t=0#{zoom}/{lat}/{lon}")
                page.wait_for_selector("body[data-idle]", state="attached", timeout=90000)
                loaded = page.evaluate("window.dotmap.layer")
                if loaded != layer:
                    raise RuntimeError(f"asked for {layer}, viewer loaded {loaded}; rebuild the layer index")
                r = page.evaluate(MEASURE)
                row = {"layer": layer, "zoom": zoom, "renderer": r["renderer"], "rendered_dots": r["rendered"],
                       "playback_seconds": round(r["seconds"], 1), **summarise(r["frames"])}
                results.append(row)
                print(json.dumps(row), flush=True)
                page.close()
            browser.close()
    finally:
        server.terminate()
    out = ROOT / "data" / "perf" / "framerate.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"headed": headed, "results": results}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
