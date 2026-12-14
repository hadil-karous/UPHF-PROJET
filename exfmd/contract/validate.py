"""Validation shared by producers, readers and detector output writers."""

import json
import math
import re
from collections import Counter

import pyarrow as pa
import pyarrow.compute as pc

from .enums import AttackType, BenignSubtype, Label, ObjectClass, SensorType, StationRole, Variant
from .schemas import FORBIDDEN_FEATURE_COLUMNS, KEY_COLUMNS, RECEIVER_TABLES, SCHEMAS

_ENUMS = {
    "cls": ObjectClass,
    "cls_reported": ObjectClass,
    "role": StationRole,
    "sensor_type": SensorType,
    "label": Label,
    "subtype": BenignSubtype,
    "attack_type": AttackType,
    "variant": Variant,
    "op": ("add", "modify", "drop"),
}
_PROBABILITIES = {
    "visible_frac",
    "cls_conf",
    "score",
    "trust",
    "vru_share",
    "penetration",
    "attacker_share",
}
_SENSOR_KEYS = {"sensor_id", "sensor_type", "range_m", "fov_center_rad", "fov_width_rad"}


def _number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _sensor_info(value: object) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, dict)
        and item.keys() == _SENSOR_KEYS
        and isinstance(item["sensor_id"], str)
        and item["sensor_type"] in tuple(SensorType)
        and all(_number(item[key]) for key in ("range_m", "fov_center_rad", "fov_width_rad"))
        for item in value
    )


def _polygon(value: object) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(
            isinstance(ring, list)
            and len(ring) >= 4
            and ring[0] == ring[-1]
            and all(isinstance(pt, list) and len(pt) == 2 and all(map(_number, pt)) for pt in ring)
            for ring in value
        )
    )


def _static_map(value: object) -> bool:
    if not isinstance(value, dict) or set(value) != {"type", "features"}:
        return False
    if value["type"] != "FeatureCollection" or not isinstance(value["features"], list):
        return False
    for item in value["features"]:
        if not isinstance(item, dict) or set(item) != {"type", "geometry", "properties"}:
            return False
        props, geometry = item["properties"], item["geometry"]
        if (
            item["type"] != "Feature"
            or not isinstance(props, dict)
            or set(props) != {"layer"}
            or props["layer"] not in ("buildings", "drivable", "walkable")
        ):
            return False
        if not isinstance(geometry, dict) or set(geometry) != {"type", "coordinates"}:
            return False
        coords = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            if not _polygon(coords):
                return False
        elif (
            geometry["type"] != "MultiPolygon"
            or not isinstance(coords, list)
            or not coords
            or not all(map(_polygon, coords))
        ):
            return False
    return True


def _unique_json_keys(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return value


def _valid_json(column: str, text: str) -> bool:
    try:
        value = json.loads(text, object_pairs_hook=_unique_json_keys)
        if column == "geojson":
            return _static_map(value)
        if column == "sensor_info_json":
            return _sensor_info(value)
        return isinstance(value, dict)
    except (ValueError, OverflowError, RecursionError):
        return False


def _any(mask) -> bool:
    return bool(pc.any(mask).as_py())


def validate_table(name: str, table: pa.Table) -> list[str]:
    """Return errors without casting or repairing the input. Empty tables are valid."""
    if name not in SCHEMAS:
        return [f"Unknown table: {name}"]
    if not isinstance(table, pa.Table):
        return [f"{name}: expected a pyarrow.Table"]
    expected = SCHEMAS[name]
    counts = Counter(table.column_names)
    errors = []
    if name in RECEIVER_TABLES:
        for col in sorted(FORBIDDEN_FEATURE_COLUMNS.intersection(counts)):
            errors.append(f"{name}.{col}: forbidden receiver column")
    for col, count in counts.items():
        if count != 1:
            errors.append(f"{name}.{col}: duplicate column")
        if col not in expected.names:
            dtype = table.schema.field(col).type if count == 1 else None
            if (
                name != "scores"
                or not re.fullmatch(r"ev_[A-Za-z0-9_]+", col)
                or dtype not in _EVIDENCE_TYPES
            ):
                errors.append(f"{name}.{col}: unexpected column or evidence type")
    for field in expected:
        if field.name not in counts:
            errors.append(f"{name}.{field.name}: missing column")
        elif counts[field.name] == 1 and table[field.name].type != field.type:
            actual = table[field.name].type
            errors.append(f"{name}.{field.name}: expected {field.type}, got {actual}")
    if errors:
        return errors

    for field in expected:
        col = field.name
        values = table[col]
        if not field.nullable and values.null_count:
            errors.append(f"{name}.{col}: required value is null")
        if col in _ENUMS:
            allowed = pa.array(list(_ENUMS[col]), type=field.type)
            if _any(pc.invert(pc.is_in(values.drop_null(), value_set=allowed))):
                errors.append(f"{name}.{col}: unknown enum value")
        if pa.types.is_floating(field.type) and _any(pc.invert(pc.is_finite(values))):
            errors.append(f"{name}.{col}: expected finite values")
        if "sigma" in col and _any(pc.less_equal(values, 0)):
            errors.append(f"{name}.{col}: sigma must be positive")
        bounds = None
        if col in _PROBABILITIES:
            bounds = (0, 1)
        elif col == "rho_xy":
            bounds = (-1, 1)
        elif col == "verifiability":
            bounds = (0, 2)
        if bounds and (_any(pc.less(values, bounds[0])) or _any(pc.greater(values, bounds[1]))):
            errors.append(f"{name}.{col}: outside [{bounds[0]}, {bounds[1]}]")
        if col in ("geojson", "sensor_info_json", "params_json"):
            if any(not _valid_json(col, v) for v in values.drop_null().unique().to_pylist()):
                errors.append(f"{name}.{col}: invalid JSON payload or undeclared fields")

    if "t_rx_ms" in counts and "t_gen_ms" in counts:
        if _any(pc.less(table["t_rx_ms"], table["t_gen_ms"])):
            errors.append(f"{name}.t_rx_ms: earlier than t_gen_ms")
    if "sender_id" in counts and "station_id" in counts:
        if _any(pc.not_equal(table["sender_id"], table["station_id"])):
            errors.append(f"{name}.sender_id differs from {name}.station_id")
    keys = list(KEY_COLUMNS[name])
    if table.num_rows > 1 and table.select(keys).group_by(keys).aggregate([]).num_rows < len(table):
        errors.append(f"{name}: duplicate key {keys}")
    return errors


_EVIDENCE_TYPES = {
    pa.bool_(),
    pa.int8(),
    pa.int16(),
    pa.int32(),
    pa.int64(),
    pa.uint8(),
    pa.uint16(),
    pa.uint32(),
    pa.uint64(),
    pa.float32(),
    pa.float64(),
    pa.string(),
}
