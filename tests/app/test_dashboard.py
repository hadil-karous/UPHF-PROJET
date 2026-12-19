import json
import math
from pathlib import Path
from time import perf_counter

import pytest

from exfmd.app import frames
from exfmd.contract.io import list_receivers, load_receiver_view
from exfmd.detect.run import run_dataset
from exfmd.fixtures import scenes, toy_scene

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "tests/fixtures/toy"
APP = ROOT / "exfmd/app/dashboard.py"


@pytest.fixture(scope="module")
def outputs(tmp_path_factory):
    out = tmp_path_factory.mktemp("outputs")
    run_dataset(DATA, "plaus", "fixture", out)
    return out


def chosen(outputs, scene, method="plaus"):
    run = toy_scene.run_id_for(scene)
    return next(
        o for o in frames.discover_outputs(DATA, outputs) if o.run_id == run and o.method == method
    )


def test_discover_outputs_matches_dataset_hash(outputs, tmp_path):
    found = frames.discover_outputs(DATA, outputs)
    assert {o.method for o in found} == {"plaus"}
    assert {o.split for o in found} == {"fixture"}
    assert len(found) == len(scenes.SCENES)
    # Outputs written for another dataset hash are ignored.
    (tmp_path / "plaus" / ("0" * 64) / "fixture" / "r").mkdir(parents=True)
    assert frames.discover_outputs(DATA, tmp_path) == []
    assert frames.discover_outputs(DATA, tmp_path / "missing") == []


def test_frame_shows_latest_report_per_object_with_scores(outputs):
    out = chosen(outputs, "naive_ghost")
    run = out.run_id
    ghost_seen = 0
    for receiver in list_receivers(DATA, run):
        view = load_receiver_view(DATA, run, receiver)
        data = frames.load_outputs(out.path, receiver)
        assert set(data["scores"].receiver_id) == {receiver}
        objects = frames.received_objects(view, data["scores"])
        assert len(objects) == len(view.rx_cpm_objects) and objects.score.notna().all()
        frame = frames.build_frame(view, objects, 5000)
        assert frame.pose["t_ms"] == 5000 and frame.pose["receiver_id"] == receiver
        assert len(frame.sensors) == len(view.ego_sensors)
        keys = frame.objects[["sender_id", "local_object_id"]]
        assert not keys.duplicated().any()
        assert (frame.objects.t_rx_ms <= 5000).all() and (frame.objects.t_rx_ms > 4500).all()
        # Exact W conversion: x = ref_x + dx for the shown report.
        headers = view.rx_cpm_messages.to_pandas().set_index("msg_id")
        raw = view.rx_cpm_objects.to_pandas().set_index(["msg_id", "local_object_id"])
        for row in frame.objects.itertuples():
            source = raw.loc[(row.msg_id, row.local_object_id)]
            assert row.x == headers.loc[row.msg_id, "ref_x"] + source.dx
        ghost = frame.objects[frame.objects.local_object_id == 501]
        if len(ghost):
            ghost_seen += 1
            assert ghost.decision.all() and (ghost.score > 0.5).all()
    assert ghost_seen == 2


def test_frame_before_first_pose_and_empty_window(outputs):
    out = chosen(outputs, "clean")
    receiver = list_receivers(DATA, out.run_id)[0]
    view = load_receiver_view(DATA, out.run_id, receiver)
    objects = frames.received_objects(view, frames.load_outputs(out.path, receiver)["scores"])
    assert frames.build_frame(view, objects, -1).pose is None
    assert len(frames.build_frame(view, objects, -1).objects) == 0
    assert frames.time_bounds(view) == (0, 9900)


def test_sensor_wedges_follow_heading():
    pose = dict(x=1.0, y=2.0, heading=math.pi / 2)
    front = dict(range_m=50.0, fov_center_rad=0.0, fov_width_rad=math.pi / 2)
    full = dict(range_m=120.0, fov_center_rad=0.0, fov_width_rad=2 * math.pi)
    a, b = frames.sensor_wedges(pose, [front, full])
    assert (a.theta1, a.theta2, a.r, a.center) == (
        pytest.approx(45),
        pytest.approx(135),
        50.0,
        (1.0, 2.0),
    )
    assert (b.theta1, b.theta2, b.r) == (0.0, 360.0, 120.0)


def test_render_draws_map_receiver_and_flagged_objects(outputs):
    out = chosen(outputs, "naive_ghost")
    receiver = next(
        r for r in list_receivers(DATA, out.run_id)
        if (frames.load_outputs(out.path, r)["scores"].local_object_id == 501).any()
    )  # fmt: skip
    view = load_receiver_view(DATA, out.run_id, receiver)
    objects = frames.received_objects(view, frames.load_outputs(out.path, receiver)["scores"])
    frame = frames.build_frame(view, objects, 5000)
    fig = frames.render(frame)
    ax = fig.axes[0]
    n_polygons = sum(len(frames._rings(f["geometry"])) for f in frame.map_features)
    assert len(ax.patches) == n_polygons + len(frame.sensors)
    flagged = int(frame.objects.decision.astype(bool).sum())
    assert flagged >= 1
    scatters = [c for c in ax.collections if len(c.get_offsets())]
    assert len(scatters[0].get_offsets()) == len(frame.objects)
    assert len(scatters[-1].get_offsets()) == flagged


def test_outputs_hash_changes_with_content(outputs, tmp_path):
    out = chosen(outputs, "clean")
    assert frames.outputs_hash(out.path) == frames.outputs_hash(out.path)
    copy = tmp_path / "run"
    copy.mkdir()
    for name in frames.OUTPUT_FILES:
        (copy / name).write_bytes((out.path / name).read_bytes())
    assert frames.outputs_hash(copy) == frames.outputs_hash(out.path)
    meta = json.loads((copy / "run.json").read_text())
    (copy / "run.json").write_text(json.dumps(meta | {"extra": 1}))
    assert frames.outputs_hash(copy) != frames.outputs_hash(out.path)


def test_app_smoke_on_toy_scene(outputs, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("EXFMD_DATASET", str(DATA))
    monkeypatch.setenv("EXFMD_OUTPUTS", str(outputs))
    start = perf_counter()
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    elapsed = perf_counter() - start
    assert not at.exception, [e.value for e in at.exception]
    assert at.sidebar.selectbox[0].label == "Run" and len(at.sidebar.selectbox[0].options) == len(
        scenes.SCENES
    )
    assert at.sidebar.selectbox[1].value == "plaus"
    assert at.sidebar.slider[0].value == 4900
    assert "sha256" in at.caption[0].value
    # Choose another run and time; the app must re-render without errors.
    at.sidebar.selectbox[0].select(toy_scene.run_id_for("naive_ghost")).run()
    at.sidebar.slider[0].set_value(5000).run()
    assert not at.exception, [e.value for e in at.exception]
    print(f"AppTest first run: {elapsed:.2f} s")


def test_app_explains_missing_outputs(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("EXFMD_DATASET", str(DATA))
    monkeypatch.setenv("EXFMD_OUTPUTS", str(tmp_path))
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not at.exception
    assert "python -m exfmd.detect.run" in at.warning[0].value
