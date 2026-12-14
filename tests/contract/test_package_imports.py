"""S0a scaffold checks: every exfmd subpackage imports; the SUMO toolchain is usable."""

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

SUBPACKAGES = [
    "exfmd",
    "exfmd.contract",
    "exfmd.sim",
    "exfmd.detect",
    "exfmd.detect.baselines",
    "exfmd.eval",
    "exfmd.app",
    "exfmd.fixtures",
]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name: str) -> None:
    module = importlib.import_module(name)
    assert module.__name__ == name


def _sumo_binary() -> Path:
    # Prefer the eclipse-sumo wheel, which ships bin/. Importing libsumo may set the
    # SUMO_HOME env var to the data-only sumo_data package (no bin/) when it was unset.
    import sumo

    exe = "sumo.exe" if sys.platform == "win32" else "sumo"
    candidates = [Path(sumo.SUMO_HOME)]
    if os.environ.get("SUMO_HOME"):
        candidates.append(Path(os.environ["SUMO_HOME"]))
    for home in candidates:
        if (home / "bin" / exe).is_file():
            return home / "bin" / exe
    return candidates[0] / "bin" / exe


@pytest.mark.sumo
def test_sumo_and_libsumo_import() -> None:
    import libsumo  # noqa: F401
    import sumo  # noqa: F401


@pytest.mark.sumo
def test_sumo_binary_runs() -> None:
    binary = _sumo_binary()
    assert binary.is_file(), f"SUMO binary not found at {binary}"
    result = subprocess.run(
        [str(binary), "--version"], capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stderr
    assert "Eclipse SUMO" in result.stdout
