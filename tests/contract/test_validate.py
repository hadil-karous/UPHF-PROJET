import math

import pyarrow as pa
import pytest

from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table

from .samples import table


@pytest.mark.parametrize("name", SCHEMAS)
def test_valid_empty_and_nonempty_and_duplicate_key(name):
    tiny = table(name)
    assert validate_table(name, tiny) == []
    assert validate_table(name, tiny.slice(0, 0)) == []
    assert "duplicate key" in str(validate_table(name, pa.concat_tables([tiny, tiny])))


@pytest.mark.parametrize(
    ("name", "column", "invalid"),
    [
        ("truth_actors", "cls", 5),
        ("truth_actors", "role", "car"),
        ("sensors", "sensor_type", "sensor"),
        ("sensor_detections", "cls_reported", 15),
        ("labels", "label", "bad"),
        ("labels", "subtype", "bad"),
        ("labels", "attack_type", "bad"),
        ("labels", "variant", "bad"),
        ("injection_log", "op", "bad"),
        ("labels", "verifiability", 3),
        ("sensor_detections", "visible_frac", 1.01),
        ("sensor_detections", "visible_frac", -0.1),
        ("rx_cpm_objects", "cls_conf", -0.001),
        ("rx_cpm_objects", "cls_conf", 1.001),
        ("rx_cpm_messages", "ref_sigma", 0),
        ("rx_cams", "sigma_pos", -1.0),
        ("observer_tracks", "sigma_vx", 0.0),
        ("rx_cpm_objects", "sigma_x", math.nan),
        ("rx_cams", "t_rx_ms", 99),
        ("rx_cpm_messages", "t_rx_ms", 99),
        ("rx_cpm_messages", "station_id", 0),
        ("ego_tracks", "rho_xy", -1.1),
        ("scores", "score", math.inf),
        ("drop_scores", "score", 1.01),
        ("trust", "trust", -0.1),
        ("runs", "run_id", None),
        ("ego_tracks", "cls", None),
        ("rx_cpm_messages", "sensor_info_json", '[{"truth_actor_id":"private"}]'),
        ("static_map", "geojson", '{"type":"FeatureCollection","features":[],"labels":[]}'),
    ],
)
def test_invalid_values(name, column, invalid):
    errors = validate_table(name, table(name, **{column: invalid}))
    assert any(f"{name}.{column}" in error for error in errors)


def test_columns_types_and_required_values():
    tiny = table("ego_pose")
    assert "missing column" in str(validate_table("ego_pose", tiny.drop(["y"])))
    extra = pa.array([0])
    assert "unexpected column" in str(validate_table("ego_pose", tiny.append_column("z", extra)))
    assert "duplicate column" in str(validate_table("ego_pose", tiny.append_column("x", extra)))
    changed = tiny.set_column(tiny.column_names.index("x"), "x", pa.array([1], pa.float32()))
    assert "expected double" in str(validate_table("ego_pose", changed))
    leaking = tiny.append_column("source_actor_id", pa.array(["private"]))
    assert "forbidden receiver column" in str(validate_table("ego_pose", leaking))
    assert validate_table("fake", tiny)
    assert validate_table("ego_pose", [])


def test_boundaries_and_column_order():
    assert validate_table("rx_cams", table("rx_cams", t_rx_ms=100)) == []
    for endpoint in (0.0, 1.0):
        tiny = table("sensor_detections", visible_frac=endpoint)
        assert validate_table("sensor_detections", tiny.select(tiny.column_names[::-1])) == []
        assert validate_table("rx_cpm_objects", table("rx_cpm_objects", cls_conf=endpoint)) == []


def test_scores_allow_only_declared_evidence_namespace_and_scalar_types():
    scores = table("scores")
    evidence = pa.array([0.25])
    assert validate_table("scores", scores.append_column("ev_l1_speed", evidence)) == []
    assert validate_table("scores", scores.append_column("ev_l1_speed", pa.array([[0.25]])))
    assert validate_table("scores", scores.append_column("extra", evidence))
    assert validate_table("scores", scores.append_column("ev_", evidence))
