# ExFMD-CP dashboard (M2-8a skeleton)

Offline Streamlit page for one receiver: the static map, the receiver's pose and sensor
regions, and the received objects coloured by detector score. Every number comes from files
on disk: the receiver view via `exfmd.contract.io.load_receiver_view` and the detector
outputs written by `exfmd.detect.run`. The app reads no simulator truth or labels and never
calls a detector.

## Launch

Run everything with the project's own environment, where `exfmd` and the pinned
dependencies are installed. A global `streamlit` from another Python fails with
`ModuleNotFoundError: No module named 'exfmd'`. One-time setup from the repository root (Windows):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Produce detector outputs, then start the app on localhost:

```powershell
.\.venv\Scripts\python.exe -m exfmd.detect.run --dataset tests/fixtures/toy --method voting --split fixture --out outputs
.\.venv\Scripts\python.exe -m streamlit run exfmd/app/dashboard.py --server.address localhost --browser.gatherUsageStats false -- --dataset tests/fixtures/toy --outputs outputs
```

On Linux or macOS use `.venv/bin/python` instead.

`--server.address localhost` keeps the app off the network and stops Streamlit from looking
up the machine's public IP. `--browser.gatherUsageStats false` disables usage telemetry.
The paths can also come from `EXFMD_DATASET` and `EXFMD_OUTPUTS`.

## What the page shows

- Sidebar: dataset and outputs paths, run, method (only methods with outputs for that run
  and dataset hash), receiver pseudonym, time on the 100 ms grid, and the reception window.
- Bird's-eye view in the world frame W: drivable, walkable and building layers, the
  receiver pose (triangle) and one wedge per `ego_sensors` row, and each object's latest
  report received in the window. Colour runs from green (score 0) to red (score 1). A black
  cross marks `decision = true`. Grey means the method has no score for that report.
- Counters (objects shown, flagged, drop candidates for this receiver) and a table of the
  shown reports.
- Footer: dataset hash source and SHA-256 (as used by `exfmd.detect.run`), the outputs
  directory and the SHA-256 over its files, and the split.

## Checklist

| Item | Status |
| --- | --- |
| Frame building (pose, sensors, latest report per object, W conversion, scores) | Unit-tested on toy scenes (`tests/app/test_dashboard.py`) |
| Plot (map polygons, one wedge per sensor, one marker per object, flagged crosses) | Unit-tested; a rendered PNG of `stealthy_ghost_witnessed` at 5 s was inspected by eye |
| App script runs on a toy scene, switches run and time without exceptions | `streamlit.testing.v1.AppTest`; first run 1.35 s on this laptop |
| Missing outputs give a warning with the command to produce them | `AppTest` |
| `streamlit run` starts headless and answers on localhost | Measured: health endpoint ready 1.9 s after launch |
| Page drawn in a real browser, interaction by mouse | Not verified in this session; check by hand before the demo |
| Works without network | Bound to localhost; no CDN or external request in the app code. A full airplane-mode test was not run |

Increment B (M2-8b) adds sender regions, drop-candidate outlines, truth and label overlays,
playback, the evidence card, trust timeline, comparison page and demo presets.
