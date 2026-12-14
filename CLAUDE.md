# CLAUDE.md: rules for every Claude Code session in this repository

This repository holds the legacy ExFMD-CP co-simulation work (CARLA, ROS2, Artery) and the new
CPU-only pipeline in the Python package `exfmd/`. These rules apply to all work on `exfmd/` and
its tests. Two members work in parallel. Respect the ownership map.

## 1. Hardware and scope
- CPU only. The machine has 2 GB of GPU VRAM. Never install or launch CARLA, ROS/ROS2, Unreal,
  Artery/OMNeT++ Docker images, torch, CUDA or anything that needs a GPU.
- Mobility comes from SUMO in headless mode only: the `eclipse-sumo` and `libsumo` wheels, no GUI.
- F2MD is only a comparison baseline. Do not build new work on it.
- Do not move, delete or edit legacy directories (`cosimulation/`, `artery-services/`,
  `perception/`, `real-vehicle/`, `results/`, `scripts/`, `tests/cpm/`, `tests/exfmd_cp/`, ...).
  New code goes into new paths only.

## 2. Read before coding
- Read `docs/contract.md` and `exfmd/contract/` before you write any code. They define schemas,
  units, frames and I/O. If either is missing or unclear, stop and ask. Do not guess.

## 3. Ownership map
| Owner    | Paths |
|----------|-------|
| Member 1 | `exfmd/sim/`, `tests/sim/` |
| Member 2 | `exfmd/detect/` (incl. `baselines/`), `exfmd/eval/`, `exfmd/app/`, `exfmd/fixtures/`, `tests/detect/`, `tests/eval/`, `tests/app/` |
| Shared   | `exfmd/contract/`, `docs/contract.md`, `tests/contract/`, `tests/integration/`, `tests/fixtures/`, `CLAUDE.md`, `pyproject.toml`, `Makefile`, `.github/` |

- Never edit the other member's paths.
- Edit shared paths only in a contract PR on a `shared/contract-x.y.z` branch, reviewed by both members.
- `.github/CODEOWNERS` enforces this map.

## 4. Truth wall
- `exfmd/detect/` may load data only through `exfmd.contract.io.load_receiver_view`. It must
  not read simulator output, truth tables or label files directly.
- Ground-truth and label columns are never features, nor are columns derived from them. This
  holds for training, calibration, thresholds and fusion.

## 5. Numerical conventions
- SI units everywhere: m, s, m/s, m/s², rad.
- Timestamps are `int64` milliseconds.
- All positions and velocities are in the world frame **W** unless the contract states otherwise.
- Randomness comes only from an explicit `numpy.random.Generator` that is passed in. Never use the
  global `np.random.*` state or the `random` module. Seeds are recorded with every output.

## 6. Scientific integrity
- Never fabricate, estimate or "fill in" results, metrics, figures or logs. Report only what
  was actually run, and its real output.
- Never skip, xfail, weaken or delete a failing test to get a green run. Fix the cause or report it.

## 7. Git workflow
- Branches: `m1/<ID>-slug` (Member 1), `m2/<ID>-slug` (Member 2), `shared/contract-x.y.z`.
- Commit messages: `<ID>: summary` (e.g. `S0a: repository bootstrap`).
- Never push to `main` and never merge. Open a (draft) PR instead.
- Do not commit `datasets/`, `outputs/` or `reports/`. The only data allowed in git is under
  `tests/fixtures/`, and it must stay under 5 MB in total.

## 8. Commands
```
make install     # pip install -e ".[dev]"
make lint        # ruff check on exfmd and the new test dirs
make test        # pytest -m "not slow"
make test-all    # all pytest tests in testpaths
```
Markers: `slow` (over 10 s) and `sumo` (needs the SUMO binary). CI runs `pytest -m "not slow and not sumo"`
and, on pull requests, `pytest -m "sumo and not slow"`.
Legacy tests still run as before: `python -m unittest discover -s tests/exfmd_cp`.
