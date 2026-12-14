# ExFMD-CP shared data contract

**Version 1.0.0** · For review at CP0

The SUMO producer, receiver-side detectors, evaluation and dashboard exchange the
tables below. The version in `exfmd.contract.version.CONTRACT_VERSION` identifies
the interface. The contract runs on CPU. Checks operate on Arrow tables, so fixtures
and simulation output follow the same rules.

## Coordinates, units and identifiers

World frame W is the SUMO network Cartesian frame in metres, with x east and y north.
Object centres and ego positions use W. CPM offsets `dx, dy` start at the sender's
reference position and have axes parallel to W. Reconstruct an object centre as
`(ref_x + dx, ref_y + dy)`. Ground velocities use m/s and accelerations use m/s².
Lengths, widths and ranges use metres. Geodetic conversion belongs to optional ASN.1 export.

W headings count counterclockwise from east in radians in **(−π, π]**. North is π/2
and west is +π. `sumo_angle_to_heading(a)` wraps `radians(90 − a)`.
`heading_to_sumo_angle(h)` returns degrees in [0, 360). Sensor FoV centres are relative
to station heading. [SUMO navigation angles](https://sumo.dlr.de/docs/TraCI/Change_Vehicle_State.html)

| Transmitted quantity | Grid | Helper |
| --- | --- | --- |
| Position | 0.01 m | `quantise_position` |
| Velocity | 0.01 m/s | `quantise_velocity` |
| Standard deviation | 0.01 m or 0.01 m/s | `quantise_sigma` |
| Heading | 0.1° with input and output in radians | `quantise_heading` |

Sigmas are standard deviations. `ref_sigma` describes the declared sender reference
position. `rho_xy` is the x/y correlation. `visible_frac` is the fraction of the
target outline visible from the sensor. All `*_ms` fields use integer milliseconds.
The simulation step is 100 ms. `t_ms` is time since run start, `t_meas_ms` is
measurement time, `t_gen_ms` is generation time and `t_rx_ms` includes channel delay.
Reception can fall between simulation steps.

| Identifier | Meaning and scope |
| --- | --- |
| `run_id` | Producer convention `{network}-{config_hash[:8]}-s{seed}`. One directory and one split per run. |
| `actor_id` | SUMO identity, confined to truth. Actor associations appear only in truth or annotations. |
| `station_id` | Random per-run pseudonym for an equipped station, drawn independently of SUMO IDs. `receiver_id`, `sender_id` and `attacker_station_id` use the same namespace. |
| `msg_id` | `{station_id}-{seq}`, with a per-sender sequence counter. |
| `local_object_id` | Tracker ID scoped to the sender. Reuse after deletion is valid. |
| Report key | `(run_id, receiver_id, msg_id, local_object_id)`. Evaluation joins labels to scores on these columns for one method at a time. |

## Table dictionary

The key and payload together specify the full field set. A trailing `?` marks an
Arrow-nullable field. Keys and unmarked fields require a value. `SCHEMAS`,
`KEY_COLUMNS` and `TABLE_ACCESS` in `exfmd.contract.schemas` expose the dictionary.

| Table | Access | Unique key | Payload |
| --- | --- | --- | --- |
| `runs` | PUBLIC | `run_id` | `network, seed, config_hash, density, vru_share, penetration, perception_level, attacker_share, split` |
| `truth_actors` | TRUTH | `run_id, t_ms, actor_id` | `cls, x, y, heading, speed, vx, vy, ax, ay, length, width, station_id?, role, is_attacker` |
| `sensors` | TX | `run_id, station_id, sensor_id` | `sensor_type, range_m, fov_center_rad, fov_width_rad` |
| `sensor_detections` | TRUTH | `run_id, t_ms, station_id, det_id` | `sensor_id, x, y, cls_reported, sigma_x, sigma_y, rho_xy, visible_frac, source_actor_id?` |
| `observer_tracks` | TRUTH | `run_id, t_ms, station_id, local_object_id` | `x, y, vx?, vy?, sigma_x, sigma_y, rho_xy, sigma_vx?, sigma_vy?, cls, cls_conf, age_ms, source_actor_id?` |
| `cpm_messages_tx` | TX | `run_id, msg_id` | `station_id, t_gen_ms, ref_x, ref_y, ref_heading, ref_sigma, n_objects, sensor_info_json?` |
| `cpm_objects_tx` | TX | `run_id, msg_id, local_object_id` | `t_meas_ms, dx, dy, vx?, vy?, sigma_x, sigma_y, rho_xy, sigma_vx?, sigma_vy?, cls, cls_conf, ax?, ay?, length?, width?, age_ms` |
| `cams_tx` | TX | `run_id, station_id, t_gen_ms` | `x, y, heading, speed, sigma_pos, length, width, cls` |
| `injection_log` | TRUTH | `run_id, edit_id` | `episode_id, attacker_station_id, attack_type, variant, op, msg_id, local_object_id, target_actor_id?, params_json, t_start_ms, t_end_ms` |
| `rx_cpm_messages` | RECEIVER | `run_id, receiver_id, msg_id` | `sender_id, t_rx_ms, station_id, t_gen_ms, ref_x, ref_y, ref_heading, ref_sigma, n_objects, sensor_info_json?` |
| `rx_cpm_objects` | RECEIVER | `run_id, receiver_id, msg_id, local_object_id` | `sender_id, t_rx_ms, t_meas_ms, dx, dy, vx?, vy?, sigma_x, sigma_y, rho_xy, sigma_vx?, sigma_vy?, cls, cls_conf, ax?, ay?, length?, width?, age_ms` |
| `rx_cams` | RECEIVER | `run_id, receiver_id, sender_id, t_gen_ms` | `t_rx_ms, station_id, x, y, heading, speed, sigma_pos, length, width, cls` |
| `ego_tracks` | RECEIVER | `run_id, t_ms, receiver_id, local_object_id` | `x, y, vx?, vy?, sigma_x, sigma_y, rho_xy, sigma_vx?, sigma_vy?, cls, cls_conf, age_ms` |
| `ego_sensors` | RECEIVER | `run_id, receiver_id, sensor_id` | `sensor_type, range_m, fov_center_rad, fov_width_rad` |
| `ego_pose` | RECEIVER | `run_id, t_ms, receiver_id` | `x, y, heading, speed, length, width` |
| `static_map` | RECEIVER | `network` | `geojson` |
| `labels` | LABEL | `run_id, receiver_id, msg_id, local_object_id` | `sender_id, label, subtype?, attack_type?, variant?, episode_id?, verifiability, truth_actor_id?` |
| `drop_labels` | LABEL | `run_id, receiver_id, msg_id, dropped_actor_id` | `attack_type, variant, episode_id, verifiability, x, y` |
| `scores` | OUTPUT | `run_id, receiver_id, msg_id, local_object_id, method` | `score, decision` |
| `trust` | OUTPUT | `run_id, receiver_id, sender_id, t_ms, method` | `alpha, beta, trust` |
| `drop_scores` | OUTPUT | `run_id, receiver_id, msg_id, method, cand_id` | `x, y, score, decision` |

| Arrow type | Fields |
| --- | --- |
| `int64` | All times and durations ending in `_ms`, and `seed` |
| `uint32` | Station pseudonyms, including sender/receiver/attacker IDs, and `n_objects` |
| `uint16` | `local_object_id` |
| `uint8` | `cls`, `cls_reported`, `verifiability` |
| `bool` | `is_attacker`, `decision` |
| `string` | All remaining IDs, `network`, `config_hash`, `perception_level`, `split`, `role`, `sensor_type`, `op`, `label`, `subtype`, `attack_type`, `variant`, `method`, the two `*_json` fields and logical `geojson` |
| `float64` | All other base fields, including positions, dimensions, motion, uncertainties, continuous run axes, score and trust |

`scores` also permits method-specific `ev_*` columns. Each suffix contains one or
more ASCII letters, digits or underscores. Values can be Boolean, integer, float32,
float64 or string and may be null. The writer preserves evidence types.

## Enumerations and label semantics

| Field | Stored values |
| --- | --- |
| Object class | 0 unknown, 1 pedestrian, 2 cyclist, 3 car, 4 truck_bus |
| Station role | `none`, `cpm_sender`, `cam_only`, `rsu` |
| Sensor type | `front_radar`, `front_camera`, `lidar_360`, `rsu_360` |
| Label | `genuine`, `benign_error`, `malicious`, `ambiguous` |
| Benign subtype | `clutter`, `loc_outlier` (outside 3σ), `misclass`, `id_switch` (within 1 s), `stale` (age greater than 500 ms) |
| Attack type | `ghost`, `drop`, `pos_offset`, `vel_tamper`, `class_flip`, `replay`; optional study values `conf_inflation`, `collusion` |
| Variant | `naive`, `stealthy` |
| Injection operation | `add`, `modify`, `drop` |

An injected change smaller than one declared σ is ambiguous. Verifiability counts
independent sources that could observe the object at measurement time, capped at two.
The receiver's sensors, other CPM senders and the object's own CAM can contribute.
Truth and the injection log supply annotations. The detector consumes observations.
The x/y on a drop label is the dropped actor's truth position. A drop score carries
the candidate position estimated by the detector.

## Storage and validation

```text
datasets/<name>/<version>/
  runs.parquet
  manifest.json
  runs/<run_id>/
    <table>.parquet
    static_map.geojson
```

`validate_table(name, table)` returns a list of diagnostics. An empty list means the
table passed. Checks include field names and types, required values, composite key
uniqueness, enum membership, finite base measurements, positive sigmas, bounded
probabilities, valid correlation and verifiability, receiver access and reception
time ordering. A CPM object inherits generation time from its matching received
header. The run writer and receiver loader check that both records agree on delivery.

`write_run(run_dir, tables, static_map)` validates every supplied table and the map
before publishing Zstandard Parquet. Typed empty tables represent zero observations.
Early pipeline stages may supply a subset. A supplied `runs` table has one row.
Writing under `<version>/runs/<run_id>` also updates the version-root index with
that row. The per-run copy records the public metadata of the snapshot. The
dataset freeze task (M1-8) owns `manifest.json`, file digests and split independence.
Identical retries succeed. A conflicting snapshot or split for an existing ID raises
an error. With the same ordered input, dependency versions and config, Parquet bytes
are reproducible. Producers pass an explicit `numpy.random.Generator` for every draw.

Store the network map as a GeoJSON FeatureCollection in W. Each Feature has
`properties.layer` equal to `buildings`, `drivable` or `walkable`, and a Polygon
or MultiPolygon of closed two-dimensional rings. Empty layers need no features.
`write_run` accepts this dict separately and persists one copy per run. The logical
Arrow schema also allows validation of a `(network, geojson)` row. The JSON sensor
descriptor is an array of objects with exactly `sensor_id`, `sensor_type`, `range_m`,
`fov_center_rad` and `fov_width_rad`. Omitted periodic sensor information is null.

## Readers and the truth wall

| API | Result and permitted use |
| --- | --- |
| `list_runs(dataset_dir, split=None)` | Sorted run IDs from the validated index, optionally filtered by the stored split. |
| `list_receivers(dataset_dir, run_id)` | Sorted receiver IDs from the six receiver Parquets. Only routing columns are scanned, including stations present solely in ego observations. |
| `load_receiver_view(dataset_dir, run_id, receiver_id)` | Frozen `ReceiverView` with six receiver-filtered Arrow tables, `static_map` and `run_meta`. All six files must exist. A receiver with no matching rows gets typed empty tables. |
| `load_labels(dataset_dir, run_id, receiver_id=None)` | Mapping of available LABEL tables, optionally filtered to one receiver. Used in evaluation. |
| `load_truth(dataset_dir, run_id)` | Mapping of available TRUTH tables. The dashboard may use these for a display overlay. |

Detectors load data only through `load_receiver_view`. The loader opens an explicit
allowlist, validates the on-disk schema and removes producer schema metadata.
`run_meta` contains exactly the public `runs` fields for the selected run.
The public experimental axes describe the dataset. Feature construction uses
receiver observations. Station pseudonyms, run IDs and absolute simulation time
may be used for routing, joining and ordering and must stay out of feature matrices.

The AST test scans every Python file below `exfmd/detect/`. Simulator imports, calls
to `load_truth` or `load_labels`, and exact string literals naming any of
`actor_id`, `source_actor_id`, `truth_actor_id`, `is_attacker`, `label`,
`attack_type`, `episode_id` or `verifiability` fail the guard. Evaluation and display
code keep their separate access paths.

## Configuration, integration and changes

`load_config(path, cls)` reads safe UTF-8 YAML into a frozen dataclass, including
nested dataclass sections and constructor defaults. `config_hash(obj)` returns
the lowercase SHA-256 hex digest of fully resolved values encoded as canonical JSON.
The decision record specifies rounding, hashing, storage and optional-field choices.
[Contract decisions](decisions/0001contract-v1.md)

Member 1's `generate_run(cfg, out_dir)` produces contract tables. Member 2's
`run_detector(view, method, params)` consumes a receiver view and emits validated
output tables. Fixtures and detectors can develop against the same interface.
Every future change needs a reviewed contract PR, updated validators, documentation
and fixtures. Adding a nullable column increments the minor version. Other schema
changes increment the major version.

On the tested Windows Python 3.12 installation, import `exfmd.contract.io` before
`libsumo` in a process that uses both. Importing libsumo first caused a native Arrow
DLL load error with the pinned wheels. The full test suite exercises both libraries.

## Changelog

- **1.0.0** — Initial shared contract covering all 21 logical tables, receiver access,
  labels, output evidence, SI conventions, configuration hashes and run storage.
