"""Read run configuration and compute a stable digest of its effective values."""

import hashlib
import json
from dataclasses import fields, is_dataclass
from pathlib import Path
from types import UnionType
from typing import TypeVar, Union, get_args, get_origin, get_type_hints

import yaml

T = TypeVar("T")


def load_config(path: str | Path, cls: type[T]) -> T:
    """Load UTF-8 YAML into the requested frozen configuration and its nested sections."""
    if not isinstance(cls, type) or not is_dataclass(cls) or not cls.__dataclass_params__.frozen:
        raise TypeError("cls must be a frozen dataclass type")
    with Path(path).open(encoding="utf-8") as stream:
        values = yaml.safe_load(stream)
    return _construct(cls, values)


def _construct(cls, values):
    if not cls.__dataclass_params__.frozen:
        raise TypeError("Nested configuration sections must be frozen dataclasses")
    if not isinstance(values, dict) or not all(isinstance(key, str) for key in values):
        raise ValueError("Expected a YAML mapping with string field names")
    hints = get_type_hints(cls)
    return cls(**{key: _resolve(hints.get(key), value) for key, value in values.items()})


def _resolve(hint, value):
    origin, args = get_origin(hint), get_args(hint)
    if origin in (UnionType, Union) and len(args) == 2 and type(None) in args:
        if value is None:
            return None
        return _resolve(next(arg for arg in args if arg is not type(None)), value)
    if isinstance(hint, type) and is_dataclass(hint):
        return _construct(hint, value)
    if origin is list and args and isinstance(value, list):
        return [_resolve(args[0], item) for item in value]
    if origin is tuple and args and isinstance(value, list):
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_resolve(args[0], item) for item in value)
        return tuple(_resolve(t, item) for t, item in zip(args, value, strict=True))
    if origin is dict and args and isinstance(value, dict):
        return {key: _resolve(args[1], item) for key, item in value.items()}
    return value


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
