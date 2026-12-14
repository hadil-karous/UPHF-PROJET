import hashlib
import json
import math
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from exfmd.contract.io import list_runs, load_labels, load_receiver_view
from exfmd.contract.schemas import REPORT_KEY, SCHEMAS
from exfmd.contract.validate import validate_table
from exfmd.fixtures.scenes import CAR_A, CAR_B, RSU, SCENES, TARGET, visible
from exfmd.fixtures.toy_scene import run_id_for

DATASET = Path(__file__).resolve().parents[1] / "fixtures" / "toy"
# Six reports per tick, each received twice. The four-second episodes span 40 CPMs.
# Each tuple is genuine, benign_error, malicious, drop_labels.
COUNTS = {
    "clean": (1200, 0, 0, 0),
    "benign_noise": (1196, 6, 0, 0),
    "naive_ghost": (1200, 0, 80, 0),
    "stealthy_ghost_witnessed": (1200, 0, 80, 0),
    "stealthy_ghost_unwitnessed": (1200, 0, 80, 0),
    "pos_offset_drift": (1120, 0, 80, 0),
    "drop_witnessed": (1120, 0, 0, 80),
    "replay": (1198, 0, 2, 0),
}


@pytest.mark.parametrize("name", COUNTS)
def test_committed_run_and_every_receiver(name):
    run = run_id_for(name)
    directory = DATASET / "runs" / run
    for table in SCHEMAS:
        if table == "static_map":
            data = pa.Table.from_pylist(
                [
                    {
                        "network": "toy",
                        "geojson": (directory / "static_map.geojson").read_text("utf8"),
                    }
                ],
                schema=SCHEMAS[table],
            )
        else:
            data = pq.read_table(directory / f"{table}.parquet")
        assert validate_table(table, data) == []

    poses = pq.read_table(directory / "ego_pose.parquet")
    ids = poses["receiver_id"].unique().to_pylist()
    assert len(ids) == 3
    for receiver in ids:
        view = load_receiver_view(DATASET, run, receiver)
        assert view.ego_pose["t_ms"].to_pylist() == list(range(0, 10_000, 100))
        assert len(view.rx_cpm_messages) == 200
        assert receiver not in view.rx_cpm_messages["sender_id"].to_pylist()
        labels = load_labels(DATASET, run, receiver)["labels"]
        assert labels.select(REPORT_KEY).equals(view.rx_cpm_objects.select(REPORT_KEY))
        counts = Counter(view.rx_cpm_objects["msg_id"].to_pylist())
        assert all(
            counts[row["msg_id"]] == row["n_objects"] for row in view.rx_cpm_messages.to_pylist()
        )
    labels = load_labels(DATASET, run)
    actual = Counter(labels["labels"]["label"].to_pylist())
    genuine, benign, malicious, drops = COUNTS[name]
    assert actual == Counter(genuine=genuine, benign_error=benign, malicious=malicious)
    assert len(labels["drop_labels"]) == drops
    if name == "benign_noise":
        assert Counter(labels["labels"]["subtype"].drop_null().to_pylist()) == {
            "clutter": 2,
            "misclass": 2,
            "loc_outlier": 2,
        }


@pytest.mark.parametrize(
    "name,witnesses",
    [
        ("stealthy_ghost_witnessed", 2),
        ("stealthy_ghost_unwitnessed", 0),
    ],
)
def test_ghost_geometry_matches_labels(name, witnesses):
    directory = DATASET / "runs" / run_id_for(name)
    messages = {
        r["msg_id"]: r for r in pq.read_table(directory / "cpm_messages_tx.parquet").to_pylist()
    }
    ghosts = [
        r
        for r in pq.read_table(directory / "cpm_objects_tx.parquet").to_pylist()
        if r["local_object_id"] == 501
    ]
    assert len(ghosts) == 40
    for obj in ghosts:
        h = messages[obj["msg_id"]]
        point = (h["ref_x"] + obj["dx"], h["ref_y"] + obj["dy"])
        t = obj["t_meas_ms"]
        assert visible(CAR_A, point, t)
        assert sum(visible(s, point, t) for s in (CAR_B, RSU)) == witnesses
        assert math.dist(point, TARGET.position(t)) > 3
    labels = load_labels(DATASET, directory.name)["labels"].to_pylist()
    assert {r["verifiability"] for r in labels if r["label"] == "malicious"} == {witnesses}


def test_drop_drift_and_replay_ground_truth():
    drops = load_labels(DATASET, run_id_for("drop_witnessed"))["drop_labels"].to_pylist()
    assert len(drops) == 80
    for r in drops:
        t = int(r["msg_id"].split("-")[-1]) * 100
        assert 3000 <= t < 7000 and (r["x"], r["y"]) == TARGET.position(t)
        assert r["verifiability"] == 2 and all(
            visible(s, (r["x"], r["y"]), t) for s in (CAR_B, RSU)
        )
    log = pq.read_table(DATASET / "runs" / run_id_for("pos_offset_drift") / "injection_log.parquet")
    deltas = [json.loads(p)["offset_x_m"] for p in log["params_json"].to_pylist()]
    assert deltas == pytest.approx([i * 0.05 for i in range(1, 41)])
    directory = DATASET / "runs" / run_id_for("replay")
    edit = pq.read_table(directory / "injection_log.parquet").to_pylist()[0]
    objects = pq.read_table(directory / "cpm_objects_tx.parquet").to_pylist()
    sender = edit["attacker_station_id"]
    old, repeat = [
        [
            {k: v for k, v in o.items() if k != "msg_id"}
            for o in objects
            if o["msg_id"] == f"{sender}-{seq}"
        ]
        for seq in (30, 60)
    ]
    assert old == repeat and repeat[0]["t_meas_ms"] == 3000


def _hashes(root):
    return {
        p.relative_to(root): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.suffix in {".parquet", ".geojson"}
    }


def test_all_cli_regenerates_committed_bytes_and_fits_budget(tmp_path):
    assert set(list_runs(DATASET, "fixture")) == {run_id_for(name) for name in SCENES}
    subprocess.run(
        [
            sys.executable,
            "-m",
            "exfmd.fixtures.toy_scene",
            "--scene",
            "all",
            "--out",
            str(tmp_path),
        ],
        check=True,
    )
    assert _hashes(tmp_path) == _hashes(DATASET)
    assert sum(p.stat().st_size for p in DATASET.parent.rglob("*") if p.is_file()) < 5_000_000
