# ExFMD-CP shared data contract

**Version 1.0.0 · Incomplete draft for S0b**

This contract connects the SUMO producer in `exfmd.sim` to receiver-side detection and
offline evaluation. Section 2 of the project plan is needed to complete the table
dictionary. The legacy observation dataset has a separate schema.

## Units and identifiers

Times use signed 64-bit integer milliseconds. Station IDs use unsigned 32-bit integers,
local object IDs use unsigned 16-bit integers, and textual identifiers use Arrow strings.
Positions use 64-bit floats in metres. World-frame velocity and acceleration use m/s and
m/s². A table must declare any departure from world frame W.

The draft represents heading as counterclockwise radians from the positive x-axis (east),
wrapped to `[-π, π)`. The conversion helpers handle repeated revolutions.

| Direction | SUMO angle in degrees | World heading in radians |
| --- | ---: | ---: |
| North | 0 | π/2 |
| East | 90 | 0 |
| South | 180 | −π/2 |
| West | 270 | −π |

`sumo_angle_to_heading` and `heading_to_sumo_angle` convert between these conventions.
The inverse returns degrees in `[0, 360)`. SUMO specifies clockwise navigation angles.
[SUMO vehicle state documentation](https://sumo.dlr.de/docs/TraCI/Change_Vehicle_State.html#move_to_xy_0xb4)

## Access and validation requirements

| Access class | Intended contents |
| --- | --- |
| PUBLIC | Run information explicitly available to all consumers |
| TRUTH | Simulator ground truth for evaluation |
| TX | Transmitter-side records |
| RECEIVER | Measurements available to the specified receiver |
| LABEL | Annotations for evaluation |
| OUTPUT | Results produced by the pipeline |

The target detector entry point is `load_receiver_view(dataset_dir, run_id, receiver_id)`.
It must return a frozen `ReceiverView` containing only that receiver's tables and public
run metadata. Evaluation reads truth and labels through separate loaders. The AST test
currently checks detector imports of the simulator and calls to the truth and label loaders.
Checking string literals against the forbidden-column list requires the section 2 dictionary.

Each table must match its Arrow column set and data types. Required columns contain
no nulls. Each declared key identifies at most one row, and categorical values belong
to their declared enum. Sigma values must be positive. The valid interval for
`visible_frac` and `cls_conf` is [0, 1], inclusive. Reception time `t_rx_ms` must be
at least generation time `t_gen_ms`. A receiver table must reject forbidden features.
The writer must validate the supplied tables before publishing Zstandard-compressed
Parquet. Split membership applies to runs.

The Arrow schemas, keys, per-table access assignments, enum codes, quantisation steps,
forbidden columns and run storage API are pending the section 2 specification.

## Configuration

`load_config(path, cls)` reads a UTF-8 YAML mapping using the safe loader and passes the
fields to the frozen dataclass constructor. Omitted fields use constructor defaults.
The constructor handles required fields and unexpected keywords. Nested YAML mappings
and sequences arrive as dictionaries and lists.

`config_hash(obj)` hashes effective configuration values, including dataclass defaults.
It returns a lowercase SHA-256 hex digest of compact, key-sorted UTF-8 JSON. See the
record of representation choices for the byte-level details.
[Contract decisions](decisions/0001contract-v1.md)

## Changelog

- **1.0.0, draft** — Added the version constant, access classes, heading conversions,
  configuration loading and hashing, and detector import and loader-call checks.
