"""Parquet run storage and access-scoped readers for contract v1."""

import filecmp
import json
import operator
import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from .enums import AccessClass
from .schemas import RECEIVER_TABLES, SCHEMAS, TABLE_ACCESS
from .validate import validate_table


@dataclass(frozen=True)
class ReceiverView:
    rx_cpm_messages: pa.Table
    rx_cpm_objects: pa.Table
    rx_cams: pa.Table
    ego_tracks: pa.Table
    ego_sensors: pa.Table
    ego_pose: pa.Table
    static_map: dict
    run_meta: dict


def _checked(name: str, table: pa.Table) -> pa.Table:
    errors = validate_table(name, table)
    if errors:
        raise ValueError("\n".join(errors))
    fields = list(SCHEMAS[name])
    if name == "scores":
        for col in sorted(set(table.column_names) - set(SCHEMAS[name].names)):
            fields.append(pa.field(col, table[col].type))
    # Restore canonical field order/nullability and discard producer-supplied metadata.
    return pa.Table.from_arrays([table[field.name] for field in fields], schema=pa.schema(fields))


def _read(path: Path, name: str, filters=None) -> pa.Table:
    dataset = ds.dataset(path, format="parquet")
    table = dataset.to_table(filter=pq.filters_to_expression(filters) if filters else None)
    return _checked(name, table)


def _map_table(network: str, payload: dict) -> pa.Table:
    text = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    table = pa.Table.from_pylist(
        [{"network": network, "geojson": text}], schema=SCHEMAS["static_map"]
    )
    return _checked("static_map", table)


def _check_delivery(headers: pa.Table, objects: pa.Table) -> None:
    if not len(objects):
        return
    keys = ["run_id", "receiver_id", "msg_id"]
    claims = objects.select([*keys, "sender_id", "t_rx_ms"])
    messages = headers.select([*keys, "sender_id", "t_rx_ms", "t_gen_ms"])
    joined = claims.join(messages, keys=keys, join_type="left outer", right_suffix="_header")
    if joined["t_gen_ms"].null_count:
        raise ValueError("rx_cpm_objects: missing received message for report")
    for col in ("sender_id", "t_rx_ms"):
        if pc.any(pc.not_equal(joined[col], joined[col + "_header"])).as_py():
            raise ValueError(f"rx_cpm_objects.{col}: differs from received message")


@contextmanager
def _index_lock(directory: Path):
    # The OS releases the lock if a writer exits. Keep the inode stable for waiting writers.
    with (directory / ".contract-index.lock").open("a+b") as stream:
        if os.name == "nt":
            import msvcrt

            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)


def _index_with_run(index_path: Path, run: pa.Table) -> pa.Table:
    if not index_path.exists():
        return run
    old = _read(index_path, "runs")
    present = old.filter(pc.equal(old["run_id"], run["run_id"][0]))
    if len(present):
        if not present.equals(run):
            raise ValueError("runs: conflicting metadata for existing run_id")
        return old
    return pa.concat_tables([old, run]).sort_by("run_id")


def _publish(staged: Path, target: Path) -> None:
    if target.is_dir() and any(target.iterdir()):
        # Retrying may also encounter downstream sidecars such as run_summary.json.
        expected = {p.name for p in staged.iterdir()}
        known = {"static_map.geojson"} | {f"{n}.parquet" for n in SCHEMAS}
        existing = {p.name for p in target.iterdir()} & known
        if expected != existing or not all(
            filecmp.cmp(staged / name, target / name, shallow=False) for name in expected
        ):
            raise FileExistsError(f"Run already contains different data: {target}")
        return
    if target.is_dir():
        target.rmdir()  # Only an empty, caller-created destination can be replaced.
    staged.rename(target)


def write_run(run_dir: str | Path, tables: dict[str, pa.Table], static_map: dict) -> None:
    """Publish a validated snapshot. An identical retry succeeds. Partial runs are supported."""
    target = Path(run_dir).absolute()
    checked = {name: _checked(name, table) for name, table in tables.items()}
    if "runs" in checked and len(checked["runs"]) != 1:
        raise ValueError("runs: supply exactly one metadata row per run")
    for name, table in checked.items():
        if (
            "run_id" in table.column_names
            and pc.any(pc.not_equal(table["run_id"], target.name)).as_py()
        ):
            raise ValueError(f"{name}.run_id: differs from run directory name")
    network = checked["runs"]["network"][0].as_py() if "runs" in checked else None
    if "static_map" in checked:
        logical = checked.pop("static_map")
        if len(logical) != 1:
            raise ValueError("static_map: expected one network")
        map_network = logical["network"][0].as_py()
        if network is not None and network != map_network:
            raise ValueError("static_map: network differs from runs.network")
        if json.loads(logical["geojson"][0].as_py()) != static_map:
            raise ValueError("static_map: GeoJSON differs from static_map argument")
    # A standalone truth-only run need not have network metadata. Only the geometry is persisted.
    map_text = _map_table(network or target.name, static_map)["geojson"][0].as_py()
    if {"rx_cpm_messages", "rx_cpm_objects"} <= checked.keys():
        _check_delivery(checked["rx_cpm_messages"], checked["rx_cpm_objects"])

    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".s0b-") as work_dir:
        work = Path(work_dir)
        staged = work / "run"
        staged.mkdir()
        for name, table in checked.items():
            pq.write_table(table.combine_chunks(), staged / f"{name}.parquet", compression="zstd")
        (staged / "static_map.geojson").write_bytes(map_text.encode("utf-8"))
        with _index_lock(target.parent):
            indexed = target.parent.name == "runs" and "runs" in checked
            if indexed:
                index = target.parent.parent / "runs.parquet"
                combined = _index_with_run(index, checked["runs"])
                pq.write_table(combined, work / "index.parquet", compression="zstd")
            _publish(staged, target)
            if indexed:
                os.replace(work / "index.parquet", index)


def _directory(dataset_dir: str | Path, run_id: str) -> Path:
    if not run_id or run_id in (".", "..") or any(c in run_id for c in "/\\:\0"):
        raise ValueError("run_id must be a single directory name")
    return Path(dataset_dir) / "runs" / run_id


def list_runs(dataset_dir: str | Path, split: str | None = None) -> list[str]:
    """Return run IDs in lexical order from the validated version-root index."""
    runs = _read(Path(dataset_dir) / "runs.parquet", "runs")
    if split is not None:
        runs = runs.filter(pc.equal(runs["split"], split))
    return sorted(runs["run_id"].to_pylist())


def list_receivers(dataset_dir: str | Path, run_id: str) -> list[int]:
    """List routing IDs present in any receiver table, including ego-only receivers."""
    directory = _directory(dataset_dir, run_id)
    ids = set()
    for name in RECEIVER_TABLES:
        if name == "static_map":
            continue
        data = ds.dataset(directory / f"{name}.parquet", format="parquet")
        if data.schema.field("receiver_id").type != pa.uint32():
            raise ValueError(f"{name}.receiver_id must be uint32")
        for batch in data.to_batches(columns=["receiver_id"], filter=ds.field("run_id") == run_id):
            column = batch.column(0)
            if column.null_count:
                raise ValueError(f"{name}.receiver_id is null")
            ids.update(column.unique().to_pylist())
    return sorted(ids)


def _station_id(value: int) -> int:
    try:
        number = operator.index(value)
    except TypeError as error:
        raise ValueError("receiver_id must be a uint32") from error
    if isinstance(value, bool) or not 0 <= number < 2**32:
        raise ValueError("receiver_id must be a uint32")
    return number


def load_receiver_view(dataset_dir: str | Path, run_id: str, receiver_id: int) -> ReceiverView:
    """Read only public metadata, receiver observations and the static polygon map."""
    receiver_id = _station_id(receiver_id)
    directory = _directory(dataset_dir, run_id)
    runs = _read(Path(dataset_dir) / "runs.parquet", "runs", [("run_id", "=", run_id)])
    if len(runs) != 1:
        raise KeyError(f"Run missing from index: {run_id}")
    meta = runs.to_pylist()[0]
    filters = [("run_id", "=", run_id), ("receiver_id", "=", receiver_id)]
    tables = {
        name: _read(directory / f"{name}.parquet", name, filters)
        for name in RECEIVER_TABLES
        if name != "static_map"
    }
    _check_delivery(tables["rx_cpm_messages"], tables["rx_cpm_objects"])
    geometry = json.loads((directory / "static_map.geojson").read_bytes())
    _map_table(meta["network"], geometry)
    return ReceiverView(**tables, static_map=geometry, run_meta=meta)


def _load_class(dataset_dir, run_id, access, receiver_id=None):
    directory = _directory(dataset_dir, run_id)
    if not directory.is_dir():
        raise FileNotFoundError(directory)
    filters = [("run_id", "=", run_id)]
    if receiver_id is not None:
        filters.append(("receiver_id", "=", _station_id(receiver_id)))
    result = {}
    for name, table_access in TABLE_ACCESS.items():
        path = directory / f"{name}.parquet"
        if table_access == access and path.is_file():
            result[name] = _read(path, name, filters)
    return result


def load_labels(
    dataset_dir: str | Path, run_id: str, receiver_id: int | None = None
) -> dict[str, pa.Table]:
    """Return available LABEL tables, optionally filtered to one receiver."""
    return _load_class(dataset_dir, run_id, AccessClass.LABEL, receiver_id)


def load_truth(dataset_dir: str | Path, run_id: str) -> dict[str, pa.Table]:
    """Return available TRUTH tables for evaluation or a display overlay."""
    return _load_class(dataset_dir, run_id, AccessClass.TRUTH)
