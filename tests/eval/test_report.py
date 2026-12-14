"""Small independent validation/test replay of the evaluator's public CLI inputs."""

import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from exfmd.contract.io import write_run
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.version import CONTRACT_VERSION
from exfmd.eval.report import file_hash, make_report


def table(name, rows=()):
    return pa.Table.from_pylist(list(rows), schema=SCHEMAS[name])


def test_end_to_end_validation_threshold_provenance_and_figures(tmp_path):
    ds = tmp_path / "dataset"
    out = tmp_path / "methods"
    splits = ("validation", "test_id")
    ds.mkdir()
    (ds / "manifest.json").write_text('{"test":"independent"}')
    digest = file_hash(ds / "manifest.json")
    for seed, split in enumerate(splits):
        run = f"test-{seed}"
        meta = dict(
            run_id=run,
            network="tiny",
            seed=seed,
            config_hash=str(seed) * 64,
            density=0.5,
            vru_share=0.1,
            penetration=0.5,
            perception_level="nominal",
            attacker_share=0.2,
            split=split,
        )
        labels, headers, scores = [], [], []
        for i in (0, 1):
            msg = dict(run_id=run, receiver_id=1, msg_id=f"2-{i}")
            key = msg | dict(local_object_id=0)
            labels.append(
                key
                | dict(
                    sender_id=2,
                    label="malicious" if i else "genuine",
                    episode_id="e" if i else None,
                    attack_type="ghost" if i else None,
                    variant="naive" if i else None,
                    verifiability=i,
                )
            )
            headers.append(
                msg
                | dict(
                    sender_id=2,
                    station_id=2,
                    t_gen_ms=i * 100,
                    t_rx_ms=i * 100 + 2,
                    ref_x=0.0,
                    ref_y=0.0,
                    ref_sigma=0.1,
                    ref_heading=0.0,
                    n_objects=1,
                )
            )
            # Validation negative .6, test negative .7: a real held-out false positive.
            scores.append(
                key | dict(method="example", score=0.9 if i else [0.6, 0.7][seed], decision=False)
            )
        edit = dict(
            run_id=run,
            edit_id="e1",
            episode_id="e",
            attacker_station_id=2,
            attack_type="ghost",
            variant="naive",
            op="add",
            msg_id="2-1",
            local_object_id=0,
            params_json="{}",
            t_start_ms=100,
            t_end_ms=200,
        )
        tables = {
            n: table(n, rows)
            for n, rows in (
                ("runs", [meta]),
                ("labels", labels),
                ("drop_labels", []),
                ("rx_cpm_messages", headers),
                ("injection_log", [edit]),
            )
        }
        write_run(ds / "runs" / run, tables, {"type": "FeatureCollection", "features": []})
        base = out / "example" / digest / split / run
        base.mkdir(parents=True)
        for name in ("scores", "drop_scores", "trust"):
            pq.write_table(
                table(name, scores if name == "scores" else []), base / f"{name}.parquet"
            )
        (base / "run.json").write_text(
            json.dumps(
                dict(
                    run_id=run,
                    method="example",
                    split=split,
                    dataset_hash=digest,
                    dataset_hash_source="manifest.json",
                    contract_version=CONTRACT_VERSION,
                )
            )
        )
    dest = tmp_path / "report"
    report = make_report(ds, out, "test_id", dest, n=10)
    all_values = report[report.axis == "all"].set_index("metric").value
    assert all_values["recall"] == all_values["fpr"] == 1
    assert all_values["episode_delay_p50_ms"] == 2
    assert digest in (dest / "results.md").read_text()
    assert {p.suffix for p in dest.iterdir()} == {".png", ".pdf", ".csv", ".md"}
    bad = base / "run.json"
    bad.write_text(bad.read_text().replace("test_id", "validation"))
    with pytest.raises(ValueError, match="provenance"):
        make_report(ds, out, "test_id", dest, n=2)
