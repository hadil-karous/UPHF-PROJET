"""Score chronological receiver views and write contract-validated method outputs."""

import argparse
import hashlib
import json
import os
import tempfile
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from exfmd.contract import io
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table
from exfmd.contract.version import CONTRACT_VERSION

# Methods ship in separate PRs. Only installed implementations are advertised.
_MODULES = {
    "a3": "exfmd.detect.baselines.a3",
    "plaus": "exfmd.detect.plausibility",
    "plaus_nis": "exfmd.detect.temporal",
    "voting": "exfmd.detect.baselines.voting",
}


def available_methods():
    return [name for name, module in _MODULES.items() if find_spec(module) is not None]


def run_detector(view, method: str, params=None) -> tuple[pa.Table, pa.Table, pa.Table]:
    if method not in available_methods():
        raise ValueError(f"Unavailable method {method!r}; installed: {available_methods()}")
    implementation = getattr(import_module(_MODULES[method]), "run_" + method)
    result = implementation(view, params)
    # A method returns its scores table, or (scores, trust, drop_scores).
    if isinstance(result, pa.Table):
        result = result, SCHEMAS["trust"].empty_table(), SCHEMAS["drop_scores"].empty_table()
    for name, table in zip(("scores", "trust", "drop_scores"), result, strict=True):
        errors = validate_table(name, table)
        if errors:
            raise ValueError("\n".join(errors))
    return tuple(result)


def dataset_identity(dataset):
    """Use the frozen manifest when available; fixtures use their public run index."""
    root = Path(dataset)
    source = root / "manifest.json"
    if not source.is_file():
        source = root / "runs.parquet"
    with source.open("rb") as stream:
        return source.name, hashlib.file_digest(stream, "sha256").hexdigest()


def run_dataset(dataset, method, split, out, receivers=None, params=None):
    dataset, out = Path(dataset), Path(out)
    if not split or Path(split).name != split or split in (".", ".."):
        raise ValueError("Expected a single split name")
    source, digest = dataset_identity(dataset)
    root = (out if out.name == method else out / method) / digest / split
    runs = io.list_runs(dataset, split)
    if not runs:
        raise ValueError(f"No runs for split {split!r}")
    for run in runs:
        ids = sorted(set(receivers)) if receivers is not None else io.list_receivers(dataset, run)
        outputs = [
            run_detector(io.load_receiver_view(dataset, run, sid), method, params) for sid in ids
        ]
        # An empty receiver set still produces typed outputs with method-specific evidence.
        if not outputs:
            outputs = [run_detector(io.load_receiver_view(dataset, run, 0), method, params)]
        meta = dict(
            run_id=run,
            split=split,
            method=method,
            dataset_hash=digest,
            dataset_hash_source=source,
            contract_version=CONTRACT_VERSION,
            receivers=ids,
            params=params or {},
        )
        root.mkdir(parents=True, exist_ok=True)
        target = root / run
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "run"
            stage.mkdir()
            for name, tables in zip(
                ("scores", "trust", "drop_scores"), zip(*outputs, strict=True), strict=True
            ):
                table = pa.concat_tables(tables)
                errors = validate_table(name, table)
                if errors:
                    raise ValueError("\n".join(errors))
                pq.write_table(table, stage / (name + ".parquet"), compression="zstd")
            (stage / "run.json").write_text(json.dumps(meta, sort_keys=True), encoding="utf8")
            try:
                os.rename(stage, target)
            except OSError:
                if not target.is_dir():
                    raise
                if any(
                    not (target / p.name).is_file()
                    or (target / p.name).read_bytes() != p.read_bytes()
                    for p in stage.iterdir()
                ):
                    raise FileExistsError(f"Different output already exists at {target}") from None
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--method", required=True, choices=available_methods())
    parser.add_argument("--split", required=True)
    parser.add_argument("--out", type=Path, default=Path("outputs"))
    parser.add_argument("--receiver", type=int, action="append", help="Restrict to an explicit ID")
    args = parser.parse_args()
    print(run_dataset(args.dataset, args.method, args.split, args.out, args.receiver))


if __name__ == "__main__":
    main()
