import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, fields
from hashlib import sha256

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from exfmd.contract.io import (
    ReceiverView,
    list_receivers,
    list_runs,
    load_labels,
    load_receiver_view,
    load_truth,
    write_run,
)
from exfmd.contract.schemas import FORBIDDEN_FEATURE_COLUMNS, RECEIVER_TABLES, SCHEMAS

from .samples import MAP, RUN, table


def sample_run(run_id=RUN, split="test_id"):
    tables = {}
    for name in SCHEMAS.keys() - {"static_map"}:
        values = {"run_id": run_id}
        if name == "runs":
            values["split"] = split
        tiny = table(name, **values)
        if "receiver_id" in tiny.column_names:
            tiny = pa.concat_tables([tiny, table(name, **values, receiver_id=65)])
        tables[name] = tiny
    return tables


def file_hashes(directory):
    return {
        p.relative_to(directory): sha256(p.read_bytes()).hexdigest()
        for p in directory.rglob("*")
        if p.is_file() and not p.name.startswith(".")
    }


def test_receiver_discovery_includes_ego_only_and_never_opens_private_tables(tmp_path):
    target = tmp_path / "runs" / RUN
    tables = sample_run()
    tables["ego_pose"] = table("ego_pose", receiver_id=72)
    write_run(target, tables, MAP)
    (target / "labels.parquet").write_bytes(b"private")
    assert list_receivers(tmp_path, RUN) == [64, 65, 72]


def test_round_trip_access_and_determinism(tmp_path):
    target = tmp_path / "runs" / RUN
    tables = sample_run()
    write_run(target, tables, MAP)
    hashes = file_hashes(tmp_path)
    write_run(target, tables, MAP)
    assert file_hashes(tmp_path) == hashes
    other = tmp_path / "copy"
    write_run(other / "runs" / RUN, tables, MAP)
    assert file_hashes(other) == hashes
    for name, original in tables.items():
        path = target / f"{name}.parquet"
        assert pq.read_table(path).equals(original)
        assert pq.ParquetFile(path).metadata.row_group(0).column(0).compression == "ZSTD"
    view = load_receiver_view(tmp_path, RUN, np.uint32(64))
    assert {f.name for f in fields(ReceiverView)} == {
        "rx_cpm_messages",
        "rx_cpm_objects",
        "rx_cams",
        "ego_pose",
        "ego_tracks",
        "ego_sensors",
        "static_map",
        "run_meta",
    }
    assert view.run_meta == tables["runs"].to_pylist()[0]
    assert view.static_map == MAP
    for name in set(RECEIVER_TABLES) - {"static_map"}:
        observed = getattr(view, name)
        assert observed["receiver_id"].to_pylist() == [64]
        assert FORBIDDEN_FEATURE_COLUMNS.isdisjoint(observed.column_names)
    assert load_receiver_view(tmp_path, RUN, 999).rx_cams.num_rows == 0
    with pytest.raises(FrozenInstanceError):
        view.ego_pose = None
    assert set(load_truth(tmp_path, RUN)) == {
        "truth_actors",
        "sensor_detections",
        "observer_tracks",
        "injection_log",
    }
    annotations = load_labels(tmp_path, RUN, 65)
    assert annotations.keys() == {"labels", "drop_labels"}
    assert annotations["labels"]["receiver_id"].to_pylist() == [65]
    assert len(load_labels(tmp_path, RUN)["labels"]) == 2


def test_receiver_reader_never_opens_private_or_output_files(tmp_path):
    target = tmp_path / "runs" / RUN
    tables = sample_run()
    write_run(target, tables, MAP)
    for name in tables.keys() - set(RECEIVER_TABLES) - {"runs"}:
        (target / f"{name}.parquet").write_bytes(b"this file must never be opened")
    assert load_receiver_view(tmp_path, RUN, 64).ego_pose.num_rows == 1


@pytest.mark.parametrize("location", ["ego_pose", "runs", "static_map", "sensor_info_json"])
def test_foreign_fields_rejected_even_after_publication(tmp_path, location):
    target = tmp_path / "runs" / RUN
    tables = sample_run()
    write_run(target, tables, MAP)
    if location == "static_map":
        (target / "static_map.geojson").write_text(json.dumps(MAP | {"label": "private"}))
    elif location == "sensor_info_json":
        pq.write_table(
            table("rx_cpm_messages", sensor_info_json='[{"label":"private"}]'),
            target / "rx_cpm_messages.parquet",
        )
    else:
        original = tables[location]
        poisoned = original.append_column("truth_actor_id", pa.array(["SECRET"] * len(original)))
        path = (tmp_path if location == "runs" else target) / f"{location}.parquet"
        pq.write_table(poisoned, path)
    with pytest.raises(ValueError, match="unexpected|forbidden|invalid JSON"):
        load_receiver_view(tmp_path, RUN, 64)


def test_index_is_sorted_and_split_by_run_with_concurrent_writers(tmp_path):
    def write(seed):
        run_id = f"grid-01234567-s{seed}"
        split = "train" if seed < 2 else "validation"
        write_run(
            tmp_path / "runs" / run_id,
            {"runs": table("runs", run_id=run_id, split=split, seed=seed)},
            MAP,
        )
        return run_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(write, (2, 1)))
    assert list_runs(tmp_path) == sorted(ids)
    assert list_runs(tmp_path, "train") == [ids[1]]
    assert list_runs(tmp_path, "validation") == [ids[0]]
    assert list_runs(tmp_path, "other") == []
    path = tmp_path / "runs.parquet"
    runs = pq.read_table(path)
    pq.write_table(pa.concat_tables([runs, runs]), path)
    with pytest.raises(ValueError, match="duplicate key"):
        list_runs(tmp_path, "train")


def test_invalid_or_conflicting_snapshots_do_not_change_publication(tmp_path):
    target = tmp_path / "runs" / RUN
    tables = sample_run()
    with pytest.raises(ValueError, match="positive"):
        write_run(target, tables | {"cams_tx": table("cams_tx", sigma_pos=0)}, MAP)
    assert not target.exists() and not (tmp_path / "runs.parquet").exists()
    with pytest.raises(ValueError, match="run directory"):
        write_run(target, {"truth_actors": table("truth_actors", run_id="foreign")}, MAP)
    with pytest.raises(ValueError, match="received message"):
        write_run(target, tables | {"rx_cpm_objects": table("rx_cpm_objects", t_rx_ms=90)}, MAP)
    write_run(target, tables, MAP)
    hashes = file_hashes(tmp_path)
    with pytest.raises(FileExistsError):
        write_run(target, tables | {"sensors": table("sensors", range_m=400)}, MAP)
    with pytest.raises(ValueError, match="conflicting metadata"):
        write_run(target, tables | {"runs": table("runs", split="train")}, MAP)
    assert file_hashes(tmp_path) == hashes


def test_partial_run_and_missing_receiver_table(tmp_path):
    target = tmp_path / "runs" / RUN
    target.mkdir(parents=True)
    write_run(target, {"runs": table("runs"), "truth_actors": table("truth_actors")}, MAP)
    assert set(load_truth(tmp_path, RUN)) == {"truth_actors"}
    assert load_labels(tmp_path, RUN) == {}
    with pytest.raises(FileNotFoundError):
        load_receiver_view(tmp_path, RUN, 64)
    with pytest.raises(ValueError, match="directory name"):
        load_truth(tmp_path, "../outside")


def test_retry_after_index_publication_error(tmp_path, monkeypatch):
    from exfmd.contract import io

    target = tmp_path / "runs" / RUN
    tables = {"runs": table("runs"), "ego_pose": table("ego_pose")}

    def fail_index_publish(source, destination):
        raise OSError("Index publication interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(io.os, "replace", fail_index_publish)
        with pytest.raises(OSError, match="interrupted"):
            write_run(target, tables, MAP)
    assert not (tmp_path / "runs.parquet").exists()
    write_run(target, tables, MAP)
    assert list_runs(tmp_path) == [RUN]


def test_map_logical_table_and_producer_metadata(tmp_path):
    target = tmp_path / "runs" / RUN
    tables = sample_run()
    tables["ego_pose"] = tables["ego_pose"].replace_schema_metadata({"label": "SECRET"})
    write_run(target, tables | {"static_map": table("static_map")}, MAP)
    assert load_receiver_view(tmp_path, RUN, 64).ego_pose.schema.metadata is None
    assert not (target / "static_map.parquet").exists()
    with pytest.raises(ValueError, match="network differs"):
        write_run(target, tables | {"static_map": table("static_map", network="other")}, MAP)
