"""Diagnostic plots of the sensor model: pd vs range and sigma vs range, per class.

    python -m exfmd.sim.diagnostics_sensors [--out reports/diagnostics] [--weather clear]

Writes one PNG per sensor type. Lines are the configured model (SensorModel.pd and
SensorModel.sigmas). Dots are empirical values measured by running exfmd.sim.sensors.scan on
simulated, fully visible targets (fixed seed), and the figure says so. Nothing is drawn
that the model did not produce.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from exfmd.sim.sensors import (
    CLASS_NAMES,
    SENSOR_CONFIG_DIR,
    SensorModel,
    load_sensor_type,
    scan,
)

TYPES = ("front_radar", "front_camera", "lidar_360", "rsu_360")
# Validated categorical palette (fixed order; light surface). Direct labels relieve contrast.
COLORS = {"pedestrian": "#257de0", "cyclist": "#f47230", "car": "#00b894", "truck_bus": "#f2a600"}
LABELS = {"pedestrian": "pedestrian", "cyclist": "cyclist", "car": "car", "truck_bus": "truck/bus"}
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
N_EMPIRICAL = 2000  # simulated targets per empirical point
SEED = 0


def empirical(model: SensorModel, cls_id: int, ranges: np.ndarray, rng: np.random.Generator):
    """Measured pd, radial and tangential sigma at each range (targets on the boresight)."""
    pd, sr, st = [], [], []
    for r in ranges:
        targets = np.tile((r, 0.0, 0.0, 4.0, 1.8), (N_EMPIRICAL, 1))
        cls = np.full(N_EMPIRICAL, cls_id, dtype=np.uint8)
        res = scan(model, np.zeros(2), 0.0, targets, cls, np.zeros((0, 5)),
                   np.full(N_EMPIRICAL, -1), None, rng)  # fmt: skip
        real = res.source_index >= 0
        pd.append(real.sum() / N_EMPIRICAL)
        sr.append(np.std(res.x[real] - r) if real.sum() > 1 else np.nan)
        st.append(np.std(res.y[real]) if real.sum() > 1 else np.nan)
    return np.array(pd), np.array(sr), np.array(st)


def _style(ax, title: str, ylabel: str, xmax: float) -> None:
    ax.set_title(title, loc="left", fontsize=11, color=TEXT)
    ax.set_xlabel("range from sensor (m)", color=MUTED, fontsize=9)
    ax.set_ylabel(ylabel, color=MUTED, fontsize=9)
    ax.set_xlim(0, xmax * 1.22)  # room for direct labels at the line ends
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#bbbbbb")
    ax.tick_params(colors=MUTED, labelsize=8)


def _end_labels(ax, ends: dict[str, float], xmax: float) -> None:
    """Direct labels at the right end of each line, nudged apart to avoid collisions."""
    lo, hi = ax.get_ylim()
    gap = 0.045 * (hi - lo)
    placed: list[float] = []
    for name, y in sorted(ends.items(), key=lambda kv: kv[1]):
        y_text = max([y] + [p + gap for p in placed])
        placed.append(y_text)
        ax.annotate(LABELS[name], (xmax, y), xytext=(xmax * 1.02, y_text), color=TEXT,
                    fontsize=8, va="center")  # fmt: skip


def plot_sensor(name: str, weather: str, out_dir: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    model = SensorModel(load_sensor_type(SENSOR_CONFIG_DIR / f"{name}.yaml"), weather)
    rmax = model.cfg.range_m
    r_line = np.linspace(0.0, rmax, 200)
    r_dots = np.linspace(0.05, 1.0, 12) * rmax
    rng = np.random.default_rng(SEED)
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), constrained_layout=True)
    panels = (
        ("Detection probability (fully visible target)", "pd"),
        ("Radial noise sigma", "sigma (m)"),
        ("Tangential noise sigma", "sigma (m)"),
    )
    for ax, (title, ylabel) in zip(axes, panels, strict=True):
        _style(ax, title, ylabel, rmax)
    ends = [{}, {}, {}]
    for cls_name, cls in CLASS_NAMES.items():
        ids = np.full(len(r_line), int(cls))
        curves = (model.pd(ids, r_line), *model.sigmas(ids, r_line))
        dots = empirical(model, int(cls), r_dots, rng)
        for k, (ax, curve, dot) in enumerate(zip(axes, curves, dots, strict=True)):
            ax.plot(r_line, curve, color=COLORS[cls_name], linewidth=2, label=LABELS[cls_name])
            ax.plot(r_dots, dot, "o", color=COLORS[cls_name], markersize=5,
                    markeredgecolor="white", markeredgewidth=1)  # fmt: skip
            ends[k][cls_name] = float(curve[-1])
    axes[0].set_ylim(0, 1.05)
    for ax in axes[1:]:
        ax.set_ylim(bottom=0)
    for ax, end in zip(axes, ends, strict=True):
        _end_labels(ax, end, rmax)
    axes[0].legend(frameon=False, fontsize=8, loc="lower left")
    fig.suptitle(
        f"{name}  ·  range {rmax:g} m, FoV {np.degrees(model.cfg.fov_width_rad):.0f}°, "
        f"weather {weather}",
        x=0.01, ha="left", fontsize=12, color=TEXT,
    )  # fmt: skip
    fig.text(
        0.01, -0.04,
        f"Lines: configured model (configs/sensors/{name}.yaml). Dots: empirical values from "
        f"simulated scans, {N_EMPIRICAL} targets per point, seed {SEED}.",
        fontsize=8, color=MUTED, ha="left",
    )  # fmt: skip
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"sensor_{name}_{weather}.png"
    fig.savefig(path, dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="reports/diagnostics")
    parser.add_argument("--weather", default="clear")
    args = parser.parse_args(argv)
    for name in TYPES:
        print(plot_sensor(name, args.weather, Path(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
