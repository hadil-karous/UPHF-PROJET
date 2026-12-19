"""Run-level split checks for contract datasets and supervised training subsets."""

import numpy as np
import pyarrow.parquet as pq

from exfmd.contract.io import list_runs


def runs_for_split(dataset, split):
    runs = list_runs(dataset, split)
    if not runs:
        raise ValueError(f"No runs in split {split!r}")
    return runs


def check_split_index(dataset):
    from pathlib import Path

    index = pq.read_table(Path(dataset) / "runs.parquet").to_pandas()
    if index.run_id.duplicated().any() or (index.groupby("seed").split.nunique() > 1).any():
        raise ValueError("Duplicate run or seed shared across splits")
    return index


def assert_output_split(actual, expected, split, *, complete=True):
    actual, expected = set(actual), set(expected)
    extra, missing = actual - expected, expected - actual
    if extra or (complete and missing):
        raise ValueError(
            f"Outputs for {split}: unexpected={sorted(extra)}, missing={sorted(missing)}"
        )


def leave_one_attack_out(labels, train_run_ids, attack_type):
    """Return retained positions in the TRAIN label table. The target stays outside features."""
    assert_output_split(labels["run_id"].to_pylist(), train_run_ids, "train", complete=False)
    return np.array(
        [value != attack_type for value in labels["attack_type"].to_pylist()], dtype=bool
    )
