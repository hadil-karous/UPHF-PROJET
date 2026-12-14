# 0001 — Contract v1 representation choices

**Status** Proposed for CP0 review by both members.

Section 2 defines the scientific interface. The following choices fix representation
details that two independent producers and readers must agree on.

| Topic | v1 decision |
| --- | --- |
| Codes and scalar types | Object classes use the specified codes 0–4 in uint8. Other domain enums use the lowercase strings from sections 2, M1-1 and M1-2. Access classes use uppercase names. Counts use uint32, verifiability uint8 and seeds int64. Sensor, detection, edit and candidate IDs are strings. Continuous axes and measurements use float64. Split and perception-level names are strings to support sweep datasets. |
| Rounding | The CPM builder calls the scalar helpers. Nearest grid point, ties to even, using the decimal spelling of the input. A strictly positive sigma smaller than half a grid step is encoded as 0.01. Zero or negative sigma is invalid. Heading follows the specified (−π, π] range. |
| Missing estimates | Track and CPM velocities and their sigmas may be null before a velocity estimate exists. CPM acceleration and dimensions may be null. Periodic sensor information, unequipped station IDs, unmatched actor associations and inapplicable annotation fields use Arrow nulls. Other fields are required. Producers decide semantic label assignments. |
| Received fields | Retain every TX payload field on reception. Where both occur, sender_id equals the original station_id. Ego tables use receiver_id as the station key. CPM object generation time comes from the header keyed by run, receiver and message. |
| Schema matching | Match columns by name and exact Arrow type, accept any input field order, check required data for nulls, then write canonical field order and nullability. This accepts standard Arrow-inferred nullability declarations on non-null data. Empty tables carry their schema. |
| Method evidence | The shared scores schema defines its fixed fields. Only scores may add scalar `ev_*` fields. Additional columns are sorted on write and can have method-specific nulls. The suffix alphabet and supported types are specified in the dictionary. |
| Static map and embedded JSON | Keep a logical static_map schema for validation. Persist a GeoJSON FeatureCollection at `runs/<run_id>/static_map.geojson`, using only the layer property plus 2-D Polygon or MultiPolygon coordinates. Each run carries its network geometry. The sensor JSON has a fixed five-field allowlist. These choices keep auxiliary private fields out of detector inputs. |
| Metadata and feature rules | All declared runs fields are public, including the aggregate attacker_share and split. Use them for experiment selection. Route by station IDs, run IDs and timestamps. The eight truth/label names are forbidden even as detector string literals. IDs and absolute times are separately forbidden as model inputs because the replay engine needs their names. |
| Dataset publication | Accept partial stage snapshots. A complete receiver view requires all six receiver Parquets and the map. Missing private tables are absent from their class mapping. A supplied public runs row is stored in the run directory and indexed at the version root for the standard layout. Identical retries are allowed and conflicting data is rejected. Concurrent writers serialise index publication. After an interrupted index update, retry the same inputs. The freeze task owns the final manifest and cross-run checks. |
| Run selection | Read the explicit split from the root index. The legacy independent-run principle and schema allowlist apply. The legacy three-way split names and file layout are specific to its dataset. Producers construct IDs using section 2.3. Validation treats them as opaque identifiers and rejects mixed-run writes. |
| Configuration | Safe YAML mappings initialise frozen dataclasses. Resolve nested dataclasses, optional sections and typed lists, tuples and dictionaries. Defaults participate in the hash. Use sorted string keys, compact Python JSON number formatting, literal Unicode encoded as UTF-8, finite numbers only and no trailing newline. Lists and tuples hash as ordered arrays. |
| Decision record path | Use `docs/decisions/0001contract-v1.md`, the spelling in the task's explicit file allowlist. |

## Points for both members to sign off

1. Can the planned generator emit the specified string IDs and nulls, especially pre-velocity tracks and object dimensions?
2. Can the map exporter and sensor JSON builder emit the restricted layer and metadata formats, and can each receiver preserve the original sender fields?
3. Do method-specific scalar evidence columns, public run axes and the split/index publication rules meet the detector, fixture and sweep consumers' needs?
