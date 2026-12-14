"""Read run configuration and compute a stable digest of its effective values."""

import hashlib
import json
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import TypeVar

import yaml

T = TypeVar("T")


def load_config(path: str | Path, cls: type[T]) -> T:
    """Pass a UTF-8 YAML mapping to the requested frozen dataclass constructor."""
    if not isinstance(cls, type) or not is_dataclass(cls) or not cls.__dataclass_params__.frozen:
        raise TypeError("cls must be a frozen dataclass type")
    with Path(path).open(encoding="utf-8") as stream:
        values = yaml.safe_load(stream)
    if not isinstance(values, dict) or not all(isinstance(key, str) for key in values):
        raise ValueError("Expected a YAML mapping with string field names")
    return cls(**values)


def _json_value(obj: object) -> object:
    if is_dataclass(obj) and not isinstance(obj, type):
        return {field.name: _json_value(getattr(obj, field.name)) for field in fields(obj)}
    if isinstance(obj, dict):
        if not all(isinstance(key, str) for key in obj):
            raise TypeError("Canonical JSON requires string keys")
        return {key: _json_value(value) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_value(value) for value in obj]
    return obj


def config_hash(obj: object) -> str:
    """SHA-256 hex digest of sorted, compact UTF-8 JSON, with finite numbers only."""
    canonical = json.dumps(
        _json_value(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
