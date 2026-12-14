"""Shared contract enumerations."""

from enum import IntEnum, StrEnum


class ObjectClass(IntEnum):
    UNKNOWN = 0
    PEDESTRIAN = 1
    CYCLIST = 2
    CAR = 3
    TRUCK_BUS = 4


class StationRole(StrEnum):
    NONE = "none"
    CPM_SENDER = "cpm_sender"
    CAM_ONLY = "cam_only"
    RSU = "rsu"


class SensorType(StrEnum):
    FRONT_RADAR = "front_radar"
    FRONT_CAMERA = "front_camera"
    LIDAR_360 = "lidar_360"
    RSU_360 = "rsu_360"


class Label(StrEnum):
    GENUINE = "genuine"
    BENIGN_ERROR = "benign_error"
    MALICIOUS = "malicious"
    AMBIGUOUS = "ambiguous"


class BenignSubtype(StrEnum):
    CLUTTER = "clutter"
    LOC_OUTLIER = "loc_outlier"
    MISCLASS = "misclass"
    ID_SWITCH = "id_switch"
    STALE = "stale"


class AttackType(StrEnum):
    GHOST = "ghost"
    DROP = "drop"
    POS_OFFSET = "pos_offset"
    VEL_TAMPER = "vel_tamper"
    CLASS_FLIP = "class_flip"
    REPLAY = "replay"
    CONF_INFLATION = "conf_inflation"
    COLLUSION = "collusion"


class Variant(StrEnum):
    NAIVE = "naive"
    STEALTHY = "stealthy"


class AccessClass(StrEnum):
    PUBLIC = "PUBLIC"
    TRUTH = "TRUTH"
    TX = "TX"
    RECEIVER = "RECEIVER"
    LABEL = "LABEL"
    OUTPUT = "OUTPUT"
