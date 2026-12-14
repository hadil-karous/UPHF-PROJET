"""Keep the receiver-side detector independent of the simulator and evaluation loaders."""

import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

from exfmd.contract.schemas import FORBIDDEN_FEATURE_COLUMNS

PACKAGE = Path(__file__).resolve().parents[2] / "exfmd"
PRIVATE_LOADERS = {"load_truth", "load_labels"}


def _is_sim(module):
    return module == "exfmd.sim" or module.startswith("exfmd.sim.")


def _violations(source, package):
    nodes = list(ast.walk(ast.parse(source)))
    loader_names = PRIVATE_LOADERS.copy()
    errors = []
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _is_sim(alias.name):
                    errors.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                qualified = f"{module}.{alias.name}"
                if _is_sim(qualified):
                    errors.append((node.lineno, qualified))
                if alias.name in PRIVATE_LOADERS:
                    loader_names.add(alias.asname or alias.name)

    for node in nodes:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value in FORBIDDEN_FEATURE_COLUMNS:
                errors.append((node.lineno, node.value))
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in loader_names:
                errors.append((node.lineno, func.id))
            elif isinstance(func, ast.Attribute) and func.attr in PRIVATE_LOADERS:
                errors.append((node.lineno, func.attr))
    return errors


def test_detector_truth_wall():
    violations = []
    for path in sorted((PACKAGE / "detect").rglob("*.py")):
        module = ".".join(path.parent.relative_to(PACKAGE.parent).parts)
        for line, reason in _violations(path.read_text(encoding="utf-8-sig"), module):
            violations.append(f"{path.relative_to(PACKAGE.parent)}:{line} {reason}")
    assert not violations, "\n".join(violations)


@pytest.mark.parametrize(
    "source",
    [
        "import exfmd.sim.tracking as tracking",
        "from exfmd import sim",
        "from ...sim import sensing",
        "from ... import sim",
        "load_truth(dataset, run)",
        "io.load_labels(dataset, run)",
        "from exfmd.contract.io import load_labels as read\nread(dataset, run)",
    ],
)
def test_guard_flags_private_access(source):
    assert _violations(source, "exfmd.detect.baselines")


def test_guard_allows_receiver_loader():
    source = "from exfmd.contract.io import load_receiver_view as read\nread(dataset, run, station)"
    assert _violations(source, "exfmd.detect") == []


@pytest.mark.parametrize("column", sorted(FORBIDDEN_FEATURE_COLUMNS))
def test_guard_flags_literal(column):
    assert _violations(f"features[{column!r}]", "exfmd.detect") == [(1, column)]


def test_guard_allows_routing_keys():
    assert _violations("join(keys=['run_id', 'sender_id', 't_ms'])", "exfmd.detect") == []
