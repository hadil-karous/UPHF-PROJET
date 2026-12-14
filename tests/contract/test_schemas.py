from pathlib import Path

import pyarrow as pa
import pytest

from exfmd.contract.schemas import (
    FORBIDDEN_FEATURE_COLUMNS,
    KEY_COLUMNS,
    RECEIVER_TABLES,
    SCHEMAS,
    TABLE_ACCESS,
)

REPORT = "run_id receiver_id msg_id local_object_id"
TABLES = {
    "runs": ("PUBLIC", "run_id"),
    "truth_actors": ("TRUTH", "run_id t_ms actor_id"),
    "sensors": ("TX", "run_id station_id sensor_id"),
    "sensor_detections": ("TRUTH", "run_id t_ms station_id det_id"),
    "observer_tracks": ("TRUTH", "run_id t_ms station_id local_object_id"),
    "cpm_messages_tx": ("TX", "run_id msg_id"),
    "cpm_objects_tx": ("TX", "run_id msg_id local_object_id"),
    "cams_tx": ("TX", "run_id station_id t_gen_ms"),
    "injection_log": ("TRUTH", "run_id edit_id"),
    "rx_cpm_messages": ("RECEIVER", "run_id receiver_id msg_id"),
    "rx_cpm_objects": ("RECEIVER", REPORT),
    "rx_cams": ("RECEIVER", "run_id receiver_id sender_id t_gen_ms"),
    "ego_tracks": ("RECEIVER", "run_id t_ms receiver_id local_object_id"),
    "ego_sensors": ("RECEIVER", "run_id receiver_id sensor_id"),
    "ego_pose": ("RECEIVER", "run_id t_ms receiver_id"),
    "static_map": ("RECEIVER", "network"),
    "labels": ("LABEL", REPORT),
    "drop_labels": ("LABEL", "run_id receiver_id msg_id dropped_actor_id"),
    "scores": ("OUTPUT", REPORT + " method"),
    "trust": ("OUTPUT", "run_id receiver_id sender_id t_ms method"),
    "drop_scores": ("OUTPUT", "run_id receiver_id msg_id method cand_id"),
}


def test_every_table_accounted_for():
    assert SCHEMAS.keys() == TABLE_ACCESS.keys() == KEY_COLUMNS.keys() == TABLES.keys()
    assert set(RECEIVER_TABLES) == {
        name for name, (access, _) in TABLES.items() if access == "RECEIVER"
    }
    assert FORBIDDEN_FEATURE_COLUMNS == {
        "actor_id",
        "source_actor_id",
        "truth_actor_id",
        "is_attacker",
        "label",
        "attack_type",
        "episode_id",
        "verifiability",
    }


def test_published_dictionary_matches_all_fields_and_nullable_flags():
    documentation = (Path(__file__).resolve().parents[2] / "docs/contract.md").read_text("utf-8")
    for name, schema in SCHEMAS.items():
        key = KEY_COLUMNS[name]
        payload = ", ".join(
            f.name + ("?" if f.nullable else "") for f in schema if f.name not in key
        )
        expected = f"| `{name}` | {TABLE_ACCESS[name]} | `{', '.join(key)}` | `{payload}` |"
        assert expected in documentation.splitlines()


@pytest.mark.parametrize("name", TABLES)
def test_schema_keys_access_and_types(name):
    schema = SCHEMAS[name]
    access, keys = TABLES[name]
    assert isinstance(schema, pa.Schema)
    assert TABLE_ACCESS[name].value == access
    assert KEY_COLUMNS[name] == tuple(keys.split())
    assert all(not schema.field(key).nullable for key in keys.split())
    assert len(set(schema.names)) == len(schema)
    if access == "RECEIVER":
        assert FORBIDDEN_FEATURE_COLUMNS.isdisjoint(schema.names)
    for field in schema:
        if field.name.endswith("_ms"):
            assert field.type == pa.int64()
        elif field.name == "local_object_id":
            assert field.type == pa.uint16()
        elif field.name in ("receiver_id", "sender_id", "station_id", "attacker_station_id"):
            assert field.type == pa.uint32()
        elif field.name.endswith("_id"):
            assert field.type == pa.string()
        elif field.name in ("x", "y", "dx", "dy", "ref_x", "ref_y"):
            assert field.type == pa.float64()


def test_receiver_payloads_preserve_tx_fields():
    for tx, rx in [
        ("cpm_messages_tx", "rx_cpm_messages"),
        ("cpm_objects_tx", "rx_cpm_objects"),
        ("cams_tx", "rx_cams"),
    ]:
        for field in SCHEMAS[tx]:
            assert field == SCHEMAS[rx].field(field.name)
    expected = set(SCHEMAS["observer_tracks"].names) - {"source_actor_id", "station_id"}
    assert set(SCHEMAS["ego_tracks"].names) == expected | {"receiver_id"}
