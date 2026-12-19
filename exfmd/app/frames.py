"""Pure data and plotting helpers for the dashboard. No Streamlit import here.

Every value shown comes from files on disk: the receiver view (through
``exfmd.contract.io.load_receiver_view``) and detector outputs written by
``exfmd.detect.run``. Simulator truth is never read in this module.
"""

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Polygon as PolygonPatch  # noqa: E402
from matplotlib.patches import Wedge  # noqa: E402
from shapely.geometry import shape  # noqa: E402

from exfmd.contract.schemas import REPORT_KEY  # noqa: E402
from exfmd.detect.run import dataset_identity  # noqa: E402

OUTPUT_FILES = ("scores.parquet", "trust.parquet", "drop_scores.parquet", "run.json")
LAYER_STYLE = {
    "drivable": dict(facecolor="#d9d9d9", edgecolor="none", zorder=0),
    "walkable": dict(facecolor="#ece6d6", edgecolor="none", zorder=0),
    "buildings": dict(facecolor="#6e6e6e", edgecolor="#4a4a4a", zorder=1),
}
SCORE_CMAP = "RdYlGn_r"  # green = low score, red = high score


@dataclass(frozen=True)
class OutputRun:
    method: str
    split: str
    run_id: str
    path: Path


@dataclass
class Frame:
    t_ms: int
    pose: dict | None
    sensors: list[dict]
    objects: pd.DataFrame
    map_features: list[dict] = field(default_factory=list)


def file_hash(path: Path) -> str:
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dataset_hash(dataset) -> tuple[str, str]:
    """(source file name, SHA-256) exactly as exfmd.detect.run identifies the dataset."""
    return dataset_identity(dataset)


def outputs_hash(run_dir: Path) -> str:
    """SHA-256 over the per-file hashes of one run's detector outputs."""
    digest = hashlib.sha256()
    for name in OUTPUT_FILES:
        path = Path(run_dir) / name
        if path.is_file():
            digest.update(f"{name}:{file_hash(path)}\n".encode())
    return digest.hexdigest()


def discover_outputs(dataset, outputs) -> list[OutputRun]:
    """Output runs written for this dataset: outputs/<method>/<digest>/<split>/<run>/."""
    outputs = Path(outputs)
    if not outputs.is_dir():
        return []
    _, digest = dataset_hash(dataset)
    found = []
    for method_dir in sorted(p for p in outputs.iterdir() if p.is_dir()):
        root = method_dir / digest
        if not root.is_dir():
            continue
        for split_dir in sorted(p for p in root.iterdir() if p.is_dir()):
            for run_dir in sorted(p for p in split_dir.iterdir() if p.is_dir()):
                if (run_dir / "scores.parquet").is_file() and (run_dir / "run.json").is_file():
                    found.append(OutputRun(method_dir.name, split_dir.name, run_dir.name, run_dir))
    return found


def load_outputs(run_dir: Path, receiver_id: int) -> dict:
    """Scores, trust and drop candidates of one receiver, plus the run metadata."""
    tables = {}
    for name in ("scores", "trust", "drop_scores"):
        path = Path(run_dir) / f"{name}.parquet"
        frame = pq.read_table(path).to_pandas() if path.is_file() else pd.DataFrame()
        if len(frame):
            frame = frame[frame.receiver_id == receiver_id].reset_index(drop=True)
        tables[name] = frame
    tables["meta"] = json.loads((Path(run_dir) / "run.json").read_text(encoding="utf8"))
    return tables


def time_bounds(view) -> tuple[int, int]:
    times = [
        *view.ego_pose["t_ms"].to_pylist(),
        *view.rx_cpm_messages["t_rx_ms"].to_pylist(),
        *view.rx_cams["t_rx_ms"].to_pylist(),
    ]
    if not times:
        return 0, 0
    return int(min(times)), int(max(times))


def received_objects(view, scores: pd.DataFrame) -> pd.DataFrame:
    """Every received object report in W (x = ref_x + dx), joined to its score row."""
    headers = view.rx_cpm_messages.to_pandas()[["msg_id", "ref_x", "ref_y"]]
    objects = view.rx_cpm_objects.to_pandas().merge(headers, on="msg_id", validate="many_to_one")
    objects["x"] = objects.ref_x + objects.dx
    objects["y"] = objects.ref_y + objects.dy
    columns = [*REPORT_KEY, "sender_id", "t_rx_ms", "t_meas_ms", "x", "y", "cls"]
    objects = objects[columns]
    if len(scores):
        objects = objects.merge(
            scores[[*REPORT_KEY, "score", "decision"]], on=list(REPORT_KEY), how="left"
        )
    else:
        objects["score"] = np.nan
        objects["decision"] = pd.NA
    return objects


def build_frame(view, objects: pd.DataFrame, t_ms: int, window_ms: int = 500) -> Frame:
    """Receiver picture at t: latest pose, its sensors, and each object's latest report.

    A report is shown when it was received in (t - window_ms, t]; for each
    (sender, local object) only the most recent report is kept.
    """
    poses = view.ego_pose.to_pandas()
    poses = poses[poses.t_ms <= t_ms]
    pose = poses.sort_values("t_ms").iloc[-1].to_dict() if len(poses) else None
    recent = objects[(objects.t_rx_ms <= t_ms) & (objects.t_rx_ms > t_ms - window_ms)]
    if len(recent):
        recent = (
            recent.sort_values(["t_rx_ms", "t_meas_ms"])
            .groupby(["sender_id", "local_object_id"], as_index=False)
            .tail(1)
            .sort_values(["sender_id", "local_object_id"])
            .reset_index(drop=True)
        )
    return Frame(
        t_ms=int(t_ms),
        pose=pose,
        sensors=view.ego_sensors.to_pylist(),
        objects=recent,
        map_features=list(view.static_map.get("features", [])),
    )


def _rings(geometry):
    geom = shape(geometry)
    parts = getattr(geom, "geoms", [geom])
    return [np.asarray(part.exterior.coords) for part in parts if hasattr(part, "exterior")]


def sensor_wedges(pose: dict, sensors: list[dict]) -> list[Wedge]:
    """One wedge per declared sensor, oriented by the receiver heading (W frame)."""
    wedges = []
    for sensor in sensors:
        width = sensor["fov_width_rad"]
        if width >= 2 * math.pi - 1e-9:
            theta1, theta2 = 0.0, 360.0
        else:
            centre = pose["heading"] + sensor["fov_center_rad"]
            theta1 = math.degrees(centre - width / 2)
            theta2 = math.degrees(centre + width / 2)
        wedges.append(
            Wedge(
                (pose["x"], pose["y"]),
                sensor["range_m"],
                theta1,
                theta2,
                facecolor="#4c9be8",
                edgecolor="#2f6fb0",
                alpha=0.12,
                zorder=2,
            )
        )
    return wedges


def render(frame: Frame, title: str = "", extent_m: float | None = None):
    """Bird's-eye matplotlib figure of one frame. Returns the Figure."""
    fig, ax = plt.subplots(figsize=(10, 6))
    for feature in frame.map_features:
        layer = feature.get("properties", {}).get("layer")
        style = LAYER_STYLE.get(layer)
        if style is None:
            continue
        for ring in _rings(feature["geometry"]):
            ax.add_patch(PolygonPatch(ring, closed=True, **style))
    if frame.pose is not None:
        for wedge in sensor_wedges(frame.pose, frame.sensors):
            ax.add_patch(wedge)
        p = frame.pose
        ax.plot(p["x"], p["y"], marker="^", color="#1f4e8c", markersize=12, zorder=5)
        ax.annotate("receiver", (p["x"], p["y"]), textcoords="offset points", xytext=(6, 6))
    cmap = plt.get_cmap(SCORE_CMAP)
    objs = frame.objects
    if len(objs):
        scored = objs[objs.score.notna()]
        unscored = objs[objs.score.isna()]
        points = ax.scatter(
            scored.x, scored.y, c=scored.score, cmap=cmap, vmin=0, vmax=1, s=70,
            edgecolors="black", linewidths=0.5, zorder=6,
        )  # fmt: skip
        fig.colorbar(points, ax=ax, label="score (0 green, 1 red)", shrink=0.8)
        if len(unscored):
            ax.scatter(unscored.x, unscored.y, c="#9e9e9e", s=50, zorder=6)
        flagged = objs[objs.decision.fillna(False).astype(bool)]
        if len(flagged):
            ax.scatter(flagged.x, flagged.y, marker="x", c="black", s=160, linewidths=2.5, zorder=7)
    xs = [*objs.x] if len(objs) else []
    ys = [*objs.y] if len(objs) else []
    if frame.pose is not None:
        xs.append(frame.pose["x"])
        ys.append(frame.pose["y"])
    if xs:
        half = extent_m or max(30.0, 1.2 * max(np.ptp(xs), np.ptp(ys)) / 2 + 10)
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        ax.set_xlim(cx - half, cx + half)
        ax.set_ylim(cy - half * 0.6, cy + half * 0.6)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x (m, world frame W)")
    ax.set_ylabel("y (m)")
    ax.set_title(title or f"t = {frame.t_ms} ms")
    ax.legend(
        handles=[
            Line2D([], [], marker="^", ls="", color="#1f4e8c", label="receiver pose"),
            Line2D([], [], marker="o", ls="", mfc="#9e9e9e", mec="black", label="received object"),
            Line2D([], [], marker="x", ls="", color="black", mew=2.5, label="decision = flagged"),
        ],
        loc="upper left",
        fontsize=8,
    )
    fig.tight_layout()
    return fig
