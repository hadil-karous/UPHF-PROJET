"""Contract v1 Arrow dictionary. A trailing '?' in a declaration marks a nullable field."""

import pyarrow as pa

from .enums import AccessClass

FORBIDDEN_FEATURE_COLUMNS = frozenset(
    {
        "actor_id",
        "source_actor_id",
        "truth_actor_id",
        "is_attacker",
        "label",
        "attack_type",
        "episode_id",
        "verifiability",
    }
)
REPORT_KEY = ("run_id", "receiver_id", "msg_id", "local_object_id")

_TYPES = {
    pa.string(): (
        "run_id network config_hash perception_level split actor_id role sensor_id sensor_type "
        "det_id source_actor_id msg_id sensor_info_json edit_id episode_id attack_type variant op "
        "target_actor_id params_json geojson label subtype truth_actor_id dropped_actor_id "
        "method cand_id"
    ),
    pa.int64(): "seed t_ms t_gen_ms t_rx_ms t_meas_ms age_ms t_start_ms t_end_ms",
    pa.uint32(): "station_id receiver_id sender_id attacker_station_id n_objects",
    pa.uint16(): "local_object_id",
    pa.uint8(): "cls cls_reported verifiability",
    pa.bool_(): "is_attacker decision",
    pa.float64(): (
        "density vru_share penetration attacker_share x y heading speed vx vy ax ay length width "
        "range_m fov_center_rad fov_width_rad sigma_x sigma_y rho_xy visible_frac "
        "sigma_vx sigma_vy cls_conf ref_x ref_y ref_heading ref_sigma dx dy sigma_pos "
        "score alpha beta trust"
    ),
}
_FIELD_TYPES = {name: dtype for dtype, names in _TYPES.items() for name in names.split()}

_POSE = "x y heading speed length width"
_SENSOR = "sensor_type range_m fov_center_rad fov_width_rad"
_ESTIMATE = "vx? vy? sigma_x sigma_y rho_xy sigma_vx? sigma_vy? cls cls_conf"
_TRACK = f"x y {_ESTIMATE} age_ms"
_MESSAGE = "station_id t_gen_ms ref_x ref_y ref_heading ref_sigma n_objects sensor_info_json?"
_OBJECT = f"t_meas_ms dx dy {_ESTIMATE} ax? ay? length? width? age_ms"
_CAM = "x y heading speed sigma_pos length width cls"
_ATTACK = "attack_type variant episode_id"

# The key is part of each schema. Shared payload declarations keep TX and RX in sync.
_DICTIONARY = {
    "runs": (
        AccessClass.PUBLIC,
        "run_id",
        "network seed config_hash density vru_share penetration perception_level "
        "attacker_share split",
    ),
    "truth_actors": (
        AccessClass.TRUTH,
        "run_id t_ms actor_id",
        "cls x y heading speed vx vy ax ay length width station_id? role is_attacker",
    ),
    "sensors": (AccessClass.TX, "run_id station_id sensor_id", _SENSOR),
    "sensor_detections": (
        AccessClass.TRUTH,
        "run_id t_ms station_id det_id",
        "sensor_id x y cls_reported sigma_x sigma_y rho_xy visible_frac source_actor_id?",
    ),
    "observer_tracks": (
        AccessClass.TRUTH,
        "run_id t_ms station_id local_object_id",
        f"{_TRACK} source_actor_id?",
    ),
    "cpm_messages_tx": (AccessClass.TX, "run_id msg_id", _MESSAGE),
    "cpm_objects_tx": (AccessClass.TX, "run_id msg_id local_object_id", _OBJECT),
    "cams_tx": (AccessClass.TX, "run_id station_id t_gen_ms", _CAM),
    "injection_log": (
        AccessClass.TRUTH,
        "run_id edit_id",
        "episode_id attacker_station_id attack_type variant op msg_id local_object_id "
        "target_actor_id? params_json t_start_ms t_end_ms",
    ),
    "rx_cpm_messages": (
        AccessClass.RECEIVER,
        "run_id receiver_id msg_id",
        f"sender_id t_rx_ms {_MESSAGE}",
    ),
    "rx_cpm_objects": (AccessClass.RECEIVER, " ".join(REPORT_KEY), f"sender_id t_rx_ms {_OBJECT}"),
    "rx_cams": (
        AccessClass.RECEIVER,
        "run_id receiver_id sender_id t_gen_ms",
        f"t_rx_ms station_id {_CAM}",
    ),
    "ego_tracks": (AccessClass.RECEIVER, "run_id t_ms receiver_id local_object_id", _TRACK),
    "ego_sensors": (AccessClass.RECEIVER, "run_id receiver_id sensor_id", _SENSOR),
    "ego_pose": (AccessClass.RECEIVER, "run_id t_ms receiver_id", _POSE),
    "static_map": (AccessClass.RECEIVER, "network", "geojson"),
    "labels": (
        AccessClass.LABEL,
        " ".join(REPORT_KEY),
        "sender_id label subtype? attack_type? variant? episode_id? verifiability truth_actor_id?",
    ),
    "drop_labels": (
        AccessClass.LABEL,
        "run_id receiver_id msg_id dropped_actor_id",
        f"{_ATTACK} verifiability x y",
    ),
    "scores": (AccessClass.OUTPUT, " ".join((*REPORT_KEY, "method")), "score decision"),
    "trust": (AccessClass.OUTPUT, "run_id receiver_id sender_id t_ms method", "alpha beta trust"),
    "drop_scores": (
        AccessClass.OUTPUT,
        "run_id receiver_id msg_id method cand_id",
        "x y score decision",
    ),
}


def _field(token: str) -> pa.Field:
    name = token.removesuffix("?")
    return pa.field(name, _FIELD_TYPES[name], nullable=token.endswith("?"))


SCHEMAS = {
    name: pa.schema([_field(token) for token in (key + " " + payload).split()])
    for name, (_, key, payload) in _DICTIONARY.items()
}
KEY_COLUMNS = {name: tuple(key.split()) for name, (_, key, _) in _DICTIONARY.items()}
TABLE_ACCESS = {name: access for name, (access, _, _) in _DICTIONARY.items()}
RECEIVER_TABLES = tuple(
    name for name, access in TABLE_ACCESS.items() if access == AccessClass.RECEIVER
)
