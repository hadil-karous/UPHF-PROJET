"""Small synthetic unit inputs, constructed directly without a simulator."""

import json

import pyarrow as pa

from exfmd.contract.schemas import SCHEMAS

MAP = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"layer": "drivable"},
            "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [0, 1], [0, 0]]]},
        }
    ],
}
RUN = "grid-01234567-s1"
SENSOR = {
    "sensor_id": "front",
    "sensor_type": "front_radar",
    "range_m": 100.0,
    "fov_center_rad": 0.0,
    "fov_width_rad": 1.0,
}
_VALUES = {
    **SENSOR,
    "run_id": RUN,
    "network": "grid",
    "config_hash": "01234567" * 8,
    "split": "test_id",
    "seed": 1,
    "sensor_info_json": json.dumps([SENSOR]),
    "role": "cpm_sender",
    "cls": 3,
    "cls_reported": 3,
    "station_id": 32,
    "sender_id": 32,
    "receiver_id": 64,
    "msg_id": "32-1",
    "t_gen_ms": 100,
    "t_rx_ms": 105,
    "t_meas_ms": 100,
    "t_ms": 100,
    "label": "genuine",
    "subtype": None,
    "attack_type": "drop",
    "op": "drop",
    "variant": "naive",
    "geojson": json.dumps(MAP),
    "params_json": "{}",
    "verifiability": 2,
}


def row(name, **changes):
    result = {}
    for field in SCHEMAS[name]:
        if field.name in _VALUES:
            value = _VALUES[field.name]
        elif field.nullable:
            value = None
        elif pa.types.is_string(field.type):
            value = "unit-input"
        elif pa.types.is_boolean(field.type):
            value = False
        elif pa.types.is_integer(field.type):
            value = 1
        else:
            value = 0.5
        result[field.name] = value
    if name == "labels":
        result.update(attack_type=None, variant=None)
    return result | changes


def table(name, **changes):
    return pa.Table.from_pylist([row(name, **changes)], schema=SCHEMAS[name])
