import json
import math

import pyarrow as pa
import pytest

from exfmd.contract.io import ReceiverView
from exfmd.contract.schemas import SCHEMAS
from exfmd.detect.plausibility import _region_distance, run_plaus
from exfmd.detect.replay import replay
from exfmd.detect.run import run_dataset, run_detector


def tiny_view():
    tables = {
        n: SCHEMAS[n].empty_table()
        for n in (
            "rx_cpm_messages",
            "rx_cpm_objects",
            "rx_cams",
            "ego_tracks",
            "ego_sensors",
            "ego_pose",
        )
    }
    headers, objects = [], []
    sensor = dict(
        fov_center_rad=0,
        fov_width_rad=math.pi / 2,
        range_m=10,
        sensor_type="front_radar",
        sensor_id="main",
    )
    for k, (rx, gen, meas) in enumerate([(20, 20, 20), (10, 10, 10), (30, 10, 10)]):
        common = dict(receiver_id=1, sender_id=2, run_id="r", msg_id=str(k), t_rx_ms=rx)
        headers.append(
            dict(
                **common,
                station_id=2,
                t_gen_ms=gen,
                ref_x=5,
                ref_y=10,
                ref_heading=0,
                ref_sigma=0.1,
                n_objects=1,
                sensor_info_json=json.dumps([sensor]) if k == 1 else None,
            )
        )
        objects.append(
            dict(
                **common,
                local_object_id=7,
                t_meas_ms=meas,
                dx=3,
                dy=0,
                vx=1,
                vy=0,
                sigma_x=0.1,
                sigma_y=0.1,
                rho_xy=0,
                sigma_vx=0.1,
                sigma_vy=0.1,
                cls=3,
                cls_conf=1,
                age_ms=10,
            )
        )
    for n, data in (("rx_cpm_messages", headers), ("rx_cpm_objects", objects)):
        tables[n] = pa.Table.from_pylist(data, schema=SCHEMAS[n])
    return ReceiverView(**tables, static_map={"features": []}, run_meta={"run_id": "r"})


def test_replay_and_l1_are_causal():
    view = tiny_view()
    events = list(replay(view))
    assert [e.time_ms for e in events] == [10, 20, 30]
    assert all(e.objects[0]["x"] == 8 and e.objects[0]["y"] == 10 for e in events)
    assert all(e.sensors[0]["range_m"] == 10 for e in events)
    scores, trust, drops = run_detector(view, "plaus", {})
    assert scores["decision"].to_pylist() == [False, False, True]
    assert scores["ev_l1_dup"].to_pylist() == [0, 0, 1]
    assert scores["ev_l1_out_of_order"].to_pylist() == [0, 0, 1]
    assert scores["ev_l1_dims"].null_count == 3 and len(trust) == len(drops) == 0


def test_region_distance_respects_heading_arc_and_range():
    sensors = [{"range_m": 10, "fov_width_rad": math.pi / 2, "fov_center_rad": 0}]
    assert _region_distance(0, 12, math.pi / 2, sensors) == pytest.approx(2)
    assert _region_distance(-2, 0, 0, sensors) == pytest.approx(2)
    assert _region_distance(1, 1, 0, sensors) == pytest.approx(0)
    assert _region_distance(0, 1, 0, sensors) == pytest.approx(math.sqrt(0.5))
    assert _region_distance(0, 1, 0, None) is None


def test_speed_dimensions_and_map_margins():
    view = tiny_view()
    rows = view.rx_cpm_objects.to_pylist()
    rows[1].update(vx=130, length=15, ax=24, ay=0)
    from dataclasses import replace

    modified = replace(
        view,
        rx_cpm_objects=pa.Table.from_pylist(rows, schema=view.rx_cpm_objects.schema),
        static_map={
            "features": [
                {
                    "properties": {"layer": "drivable"},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[0, 0], [5, 0], [5, 11], [0, 11], [0, 0]]],
                    },
                }
            ]
        },
    )
    r = run_plaus(modified).to_pylist()[0]
    assert r["ev_l1_speed"] == r["ev_l1_accel"] == 1
    assert r["ev_l1_dims"] > 1 and r["ev_l1_map"] == 3 and r["decision"]


def test_dataset_runner_writes_valid_outputs_and_retries(tmp_path):
    import pyarrow.parquet as pq

    from exfmd.contract import io
    from exfmd.contract.validate import validate_table

    view = tiny_view()
    meta = dict(
        run_id="r",
        network="toy",
        seed=4,
        config_hash="a" * 64,
        density=1.0,
        vru_share=0.0,
        penetration=1.0,
        perception_level="nominal",
        attacker_share=0.0,
        split="fixture",
    )
    tables = {
        name: getattr(view, name)
        for name in vars(view)
        if isinstance(getattr(view, name), pa.Table)
    }
    tables["runs"] = pa.Table.from_pylist([meta], schema=SCHEMAS["runs"])
    io.write_run(tmp_path / "runs/r", tables, {"type": "FeatureCollection", "features": []})
    args = (tmp_path, "plaus", "fixture", tmp_path / "outputs", [1])
    root = run_dataset(*args)
    assert run_dataset(*args) == root
    for name, count in [("scores", 3), ("trust", 0), ("drop_scores", 0)]:
        result = pq.read_table(root / "r" / (name + ".parquet"))
        assert len(result) == count and not validate_table(name, result)
