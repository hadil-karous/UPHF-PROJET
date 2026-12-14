import hashlib
from dataclasses import FrozenInstanceError, dataclass

import pytest
import yaml

from exfmd.contract.config import config_hash, load_config
from exfmd.contract.enums import AccessClass
from exfmd.contract.version import CONTRACT_VERSION


@dataclass(frozen=True)
class Settings:
    site: str
    seed: int = 42


def test_version_and_access_classes():
    assert CONTRACT_VERSION == "1.0.0"
    assert set(AccessClass) == {"PUBLIC", "TRUTH", "TX", "RECEIVER", "LABEL", "OUTPUT"}


def test_load_config_and_hash_effective_values(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("site: université\n", encoding="utf-8")
    settings = load_config(path, Settings)
    assert settings == Settings(site="université", seed=42)
    with pytest.raises(FrozenInstanceError):
        settings.site = "another site"
    canonical = '{"seed":42,"site":"université"}'.encode()
    assert config_hash(settings) == hashlib.sha256(canonical).hexdigest()
    path.write_text("seed: 42\nsite: université  # same values\n", encoding="utf-8")
    assert config_hash(load_config(path, Settings)) == config_hash(settings)


def test_hash_nested_values_and_order():
    left = {"sites": (Settings("a"), Settings("b"))}
    right = {"sites": [{"seed": 42, "site": "a"}, {"site": "b", "seed": 42}]}
    assert config_hash(left) == config_hash(right)
    assert config_hash(left) != config_hash({"sites": list(reversed(right["sites"]))})


def test_nested_config_hash_includes_nested_defaults(tmp_path):
    @dataclass(frozen=True)
    class Experiment:
        sites: tuple[Settings, ...]
        reference: Settings | None

    path = tmp_path / "experiment.yaml"
    path.write_text("sites: [{site: a}, {site: b}]\nreference: null", encoding="utf-8")
    resolved = load_config(path, Experiment)
    assert resolved == Experiment((Settings("a"), Settings("b")), None)
    assert config_hash(resolved) == config_hash(
        {
            "sites": [{"seed": 42, "site": "a"}, {"seed": 42, "site": "b"}],
            "reference": None,
        }
    )


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_hash_rejects_nonfinite_numbers(value):
    with pytest.raises(ValueError):
        config_hash({"value": value})


def test_hash_rejects_ambiguous_keys():
    with pytest.raises(TypeError, match="string keys"):
        config_hash({"nested": {1: "value"}})


@pytest.mark.parametrize(
    ("source", "exception"),
    [
        ("[1, 2]", ValueError),
        ("123: value", ValueError),
        ("{}", TypeError),
        ("site: a\nunknown: 42", TypeError),
        ("!!python/tuple [1, 2]", yaml.YAMLError),
    ],
)
def test_load_rejects_invalid_config(tmp_path, source, exception):
    path = tmp_path / "invalid.yaml"
    path.write_text(source, encoding="utf-8")
    with pytest.raises(exception):
        load_config(path, Settings)


def test_load_requires_frozen_dataclass(tmp_path):
    @dataclass
    class MutableSettings:
        seed: int

    for cls in (MutableSettings, dict, Settings("instance")):
        with pytest.raises(TypeError, match="frozen dataclass type"):
            load_config(tmp_path / "unused.yaml", cls)
