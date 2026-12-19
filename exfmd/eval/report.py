"""Evaluate complete method outputs from exfmd.detect.run against independent labels."""

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from exfmd.contract.io import load_labels
from exfmd.contract.validate import validate_table
from exfmd.contract.version import CONTRACT_VERSION

from .bootstrap import interval, run_weights
from .figures import write_figures
from .metrics import (
    AXES,
    KEY,
    ReportMetrics,
    episode_delays,
    join_reports,
    match_drops,
    station_outcomes,
    validation_threshold,
)
from .splits import assert_output_split, check_split_index, runs_for_split


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _outputs(method_dir, digest, split, ids, hashes, source):
    root = method_dir / digest / split
    if not root.is_dir():
        raise FileNotFoundError(f"Missing {method_dir.name} outputs for {split} at {root}")
    assert_output_split([p.name for p in root.iterdir() if p.is_dir()], ids, split)
    for run in ids:
        base = root / run
        meta_path = base / "run.json"
        meta = json.loads(meta_path.read_bytes())
        required = dict(
            run_id=run,
            split=split,
            method=method_dir.name,
            dataset_hash=digest,
            contract_version=CONTRACT_VERSION,
            dataset_hash_source=source,
        )
        if any(meta.get(k) != v for k, v in required.items()):
            raise ValueError(f"Output provenance mismatch: {meta_path}")
        tables = {}
        for name in ("scores", "trust", "drop_scores"):
            path = base / f"{name}.parquet"
            table = pq.read_table(path)
            errors = validate_table(name, table)
            if errors:
                raise ValueError("\n".join(errors))
            if set(table["run_id"].to_pylist()) - {run} or set(table["method"].to_pylist()) - {
                method_dir.name
            }:
                raise ValueError(f"Output rows belong to another run/method: {path}")
            tables[name] = (
                table.select(["method", "score", "decision", *KEY]).to_pandas()
                if name == "scores"
                else table.to_pandas()
            )
            hashes[str(path.relative_to(method_dir.parent).as_posix())] = file_hash(path)
        hashes[str(meta_path.relative_to(method_dir.parent).as_posix())] = file_hash(meta_path)
        yield run, tables


def _read_run(dataset, run, tables, meta, auxiliary):
    labels = load_labels(dataset, run)
    frame = join_reports(tables["scores"], labels["labels"].to_pandas())
    frame["split"] = meta.split
    frame["network"] = meta.network
    frame["perception_level"] = meta.perception_level
    # [0,.25), [.25,.50), [.50,.75), [.75,1] penetration.
    frame["penetration_bin"] = ("0-.25", ".25-.50", ".50-.75", ".75-1")[
        min(3, int(meta.penetration * 4))
    ]
    if not auxiliary:
        return frame, None
    root = dataset / "runs" / run
    headers = pq.read_table(
        root / "rx_cpm_messages.parquet",
        columns=["run_id", "receiver_id", "sender_id", "msg_id", "t_rx_ms"],
    ).to_pandas()
    msg_key = ["run_id", "receiver_id", "msg_id", "sender_id"]
    frame = frame.merge(headers, on=msg_key, how="left", validate="many_to_one")
    if frame.t_rx_ms.isna().any():
        raise ValueError("Label has no received CPM")
    injections = pq.read_table(
        root / "injection_log.parquet",
        columns=["run_id", "episode_id", "attacker_station_id", "t_start_ms"],
    ).to_pandas()
    drops, counts = match_drops(tables["drop_scores"], labels["drop_labels"].to_pandas(), headers)
    return frame, (tables["trust"], injections, drops, counts)


def _summarize_aux(outcomes, weights):
    latency, station, accused = [], [], []
    tp = fp = fn = 0
    for (episodes, stations, honest, counts), w in zip(outcomes, weights, strict=True):
        latency.extend(episodes * int(w))
        station.extend(stations * int(w))
        accused.extend(honest * int(w))
        tp += counts[0] * w
        fp += counts[1] * w
        fn += counts[2] * w

    def delays(values):
        finite = np.asarray(values, dtype=float)
        finite = finite[np.isfinite(finite)]
        return np.percentile(finite, [50, 90]) if len(finite) else (np.nan, np.nan)

    p50, p90 = delays(latency)
    s50, _ = delays(station)
    return dict(
        episodes=len(latency),
        episode_delay_p50_ms=p50,
        episode_delay_p90_ms=p90,
        missed_episode_share=np.mean(pd.isna(latency)) if latency else np.nan,
        station_delay_p50_ms=s50,
        station_missed_share=np.mean(pd.isna(station)) if station else np.nan,
        honest_false_accusation_rate=np.mean(accused) if accused else np.nan,
        drop_precision=tp / (tp + fp) if tp + fp else np.nan,
        drop_recall=tp / (tp + fn) if tp + fn else np.nan,
    )


def _summary(rows, method, axis, group, compute, weights):
    point = compute(np.ones(len(weights[0]), dtype=int))
    draws = [compute(w) for w in weights]
    for metric, value in point.items():
        lo, hi = interval([d[metric] for d in draws])
        rows.append(
            dict(
                method=method,
                axis=axis,
                group=str(group),
                metric=metric,
                value=value,
                ci_low=lo,
                ci_high=hi,
            )
        )


def make_report(
    dataset, outputs, split, out, *, n=1000, seed=2026, trust_threshold=0.5, command=None
):
    dataset, outputs, out = map(Path, (dataset, outputs, out))
    index = check_split_index(dataset).set_index("run_id")
    ids = runs_for_split(dataset, split)
    fixture = split == "fixture"
    if split == "train":
        raise ValueError("Use a held-out split or the descriptive fixture split")
    val_ids = [] if fixture else runs_for_split(dataset, "validation")
    source = "manifest.json" if (dataset / "manifest.json").exists() else "runs.parquet"
    digest = file_hash(dataset / source)
    methods = sorted(p for p in outputs.iterdir() if p.is_dir() and (p / digest).is_dir())
    if not methods:
        raise ValueError(f"No method outputs for dataset {digest}")
    weights = list(run_weights(len(ids), n, seed))
    rows, hashes, plot_data, thresholds = [], {}, {}, {}
    for method in methods:
        threshold = None
        if not fixture:
            val = [
                _read_run(dataset, r, t, index.loc[r], False)[0]
                for r, t in _outputs(method, digest, "validation", val_ids, hashes, source)
            ]
            threshold = validation_threshold(pd.concat(val, ignore_index=True))
        thresholds[method.name] = threshold
        frames, aux = [], []
        for run, tables in _outputs(method, digest, split, ids, hashes, source):
            frame, (trust, injections, drops, counts) = _read_run(
                dataset, run, tables, index.loc[run], True
            )
            frame["alarm"] = frame.decision if fixture else frame.score >= threshold
            delays = episode_delays(frame, injections, drops)
            station, honest = station_outcomes(frame, trust, trust_threshold)
            frames.append(frame)
            aux.append((delays, station, honest, counts))
        frame = pd.concat(frames, ignore_index=True)
        plot_data[method.name] = frame

        groups = [("all", "all", frame)]
        for axis in AXES:
            for key, part in frame.groupby(axis, dropna=False):
                groups.append((axis, "unspecified" if pd.isna(key) else key, part))
        for axis, group, part in groups:
            metric = ReportMetrics(part, ids, threshold)
            _summary(rows, method.name, axis, group, metric.compute, weights)
        _summary(
            rows, method.name, "all", "all", lambda w, items=aux: _summarize_aux(items, w), weights
        )
    results = pd.DataFrame(rows)
    out.mkdir(parents=True, exist_ok=True)
    results.to_csv(out / "results.csv", index=False, na_rep="NA", lineterminator="\n")
    write_figures(plot_data, results, out)
    summed = hashlib.sha256(
        json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    revision = (
        subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parent,
            capture_output=True,
            text=True,
        ).stdout.strip()
        or "unavailable"
    )
    provenance = dict(
        dataset_hash=digest,
        dataset_hash_source=source,
        outputs_hash=summed,
        git_commit=revision,
        contract_version=CONTRACT_VERSION,
        split=split,
        validation_thresholds=thresholds,
        bootstrap_resamples=n,
        seed=seed,
        trust_threshold=trust_threshold,
        command=command
        or shlex.join(
            [
                "python",
                "-m",
                "exfmd.eval.report",
                "--dataset",
                str(dataset),
                "--outputs",
                str(outputs),
                "--split",
                split,
                "--out",
                str(out),
                "--resamples",
                str(n),
                "--seed",
                str(seed),
                "--trust-threshold",
                str(trust_threshold),
            ]
        ),
    )
    title = "Toy fixture diagnostics" if fixture else f"Evaluation on {split}"
    lines = [
        f"# {title}",
        "",
        "Operating points use native detector decisions on fixtures. These scenes share a seed."
        if fixture
        else "Operating points use validation thresholds with empirical FPR at most 1%.",
        "",
        f"Intervals use {n} bootstrap samples of complete runs. NA denotes an undefined metric. "
        "Metrics by group are in results.csv.",
        "",
        "| Method | Metric | Estimate | 95% interval |",
        "|---|---|---:|---:|",
    ]

    def fmt(x):
        return f"{x:.5g}" if np.isfinite(x) else "NA"

    for r in results[results.axis == "all"].itertuples():
        lines.append(
            f"| {r.method} | {r.metric} | {fmt(r.value)} | {fmt(r.ci_low)} to {fmt(r.ci_high)} |"
        )
    lines.extend(["", "## Provenance", "", "```json", json.dumps(provenance, indent=2), "```", ""])
    (out / "results.md").write_text("\n".join(lines), encoding="utf8")
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("dataset", "outputs", "split", "out"):
        p.add_argument("--" + arg, required=True)
    p.add_argument("--resamples", type=int, default=1000)
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--trust-threshold", type=float, default=0.5)
    args = p.parse_args()
    make_report(
        args.dataset,
        args.outputs,
        args.split,
        args.out,
        n=args.resamples,
        seed=args.seed,
        trust_threshold=args.trust_threshold,
        command=shlex.join(["python", "-m", "exfmd.eval.report", *sys.argv[1:]]),
    )
    print(Path(args.out) / "results.md")


if __name__ == "__main__":
    main()
