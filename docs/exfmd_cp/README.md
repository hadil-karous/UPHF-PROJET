# ExFMD-CP v1 observation dataset pipeline

This implementation passively records observations and generates tabular and directed graph views from one preserved stream. It does not import CARLA, start containers, change vehicle controls, modify CPM bytes, change F2MD decisions, generate security events, or train models. The Windows offline path needs only Python 3.10 or later and its standard library.

## Windows CMD: reproduce the delivered pilot

Run these commands in **CMD**, from the repository root:

```bat
cd /d C:\Users\karou\UPHF-PROJET
python -m unittest discover -s tests\exfmd_cp -v
python -m scripts.exfmd_cp pilot
python -m scripts.exfmd_cp validate
start "" "datasets\exfmd_cp_v1\reports\explorer.html"
```

`pilot` imports the existing `results/integrated/demo-003` perception recording and the separate `results/f2md-native-probe` native logs. Completed raw captures are reused on repeated invocation; derived files are regenerated. An incomplete prior capture is rejected. To retain an interrupted capture and start fresh, use a different dataset root:

```bat
python -m scripts.exfmd_cp --root datasets\exfmd_cp_v1_retry pilot
```

The pilot provides 146 rows, 146 corresponding edges, and 74 acquisition graphs, including one empty perception frame. It preserves 225 simulator trajectory rows, 38 ROS CPM copies, six native CPM log containers and 38 native F2MD alerts. Three native CPM containers contain malformed JSON; their original bytes are archived and their parse failures are recorded separately. Native logs and ROS copies are not interchangeable radio-reception counts.

The legacy observations have no simulation timestamps or declared coordinate frames. Consequently, these are **acquisition-order graphs**, not synchronized simulation timesteps. No independent labels are available. This pilot demonstrates preservation and correspondence, and is not a labelled temporal benchmark.

## Architecture inspected before implementation

| Existing component | Observed interface and reuse |
|---|---|
| `cosimulation/carla_multi_agent/fusion_detector.py` | Semantic LiDAR/camera clustering and Kalman tracking. Existing `EXFMD_FUSION_TRACE_DIR` emits one JSON per CARLA frame: `contract`, `tracked_world`, raw detections and diagnostic georeferences. The importer supports these archives. |
| `cosimulation/carla_multi_agent/perception_contract.py` | Contract v2 has relative ENU positions, ground ENU velocity, explicit `measurement_time_s`, `time_base`, `frame_id` and observer georeference. `FrameAlignedWriter` matches actual CARLA frames to SUMO time; the dataset does not replace this join. |
| `cosimulation/carla_multi_agent/vehicle_agent.py` | Publishes perception as `std_msgs/String` on `/carla/hero/perceived_objects`; also publishes GNSS, IMU, odometry and vehicle status. The added recorder subscribes independently. |
| `perception/perception_shm_bridge.py` | Overwrites its latest shared-memory/file payload. Polling this cannot reconstruct observation history. No change was made to this bridge. |
| `scripts/run_integrated_demo.py` | Existing `ros-messages.jsonl` records topics, messages and recorder monotonic time. `positions.csv` records CARLA coordinates with SUMO speed/time and CARLA frame ID. Newer code also archives joined perception and `frame-times.jsonl`; those files are absent from the delivered legacy recordings. |
| `artery-services/CarlaPerceptionService.cc` | Existing `EXFMD_CPM_TRACE_DIR` emits original input, station ID, reference time, OMNeT simulation time and encoded CPM hex. Input is archived; CPM transmit times are not substituted for perception measurement times. |
| `artery-services/F2MD/F2MD_CPService.cc`, `F2MD_CPFacility.cc` | Existing native TX/RX JSON containers and alert/check outputs. The importer preserves these. `GENUINE` directory names and `checkfailed` predictions never become labels. |
| `scripts/a4_data.py`, `scripts/visual_capture.py` | Established `fusion/`, `cpm-tx/`, `f2md-events/`, `visual-states.jsonl` conventions. Supported as offline source archives/native sidecars. The locally present phase4 directories contain summaries/images, but no corresponding raw streams. |

The source configuration `cosimulation/configs/gyrovia.yaml` describes present code defaults, including a 40 m LiDAR range. It does not establish which configuration produced a historical recording, so that range is not filled into the pilot. Weather and traffic density likewise remain unknown. A vehicle count is not a density without an area or road-length definition.

## Files and commands

All subcommands accept `--root` **before** the subcommand. Default: `datasets/exfmd_cp_v1`.

```text
datasets/exfmd_cp_v1/
  raw/<run_id>/
    perception.jsonl       append-only callback envelopes
    cpm.jsonl              unchanged payloads, ROS copies or native containers
    f2md.jsonl             predictions and evaluation statuses
    reference.jsonl        independent simulator measurements
    original/              byte-exact copies of imported recordings
    native/                byte-exact revisions from the optional sidecar watcher
    finalized/             finalized native channels and source artifacts with their own manifest
  tabular/
    observations.csv       one individual observation per row
    observations.jsonl     same canonical rows, preserving nulls/types
    sequences.jsonl        ordered observation IDs by run/observer-scoped track/clock
  graphs/
    graphs.jsonl           directed graph records, one edge per observation
    sequences.jsonl        ordered graph IDs by run and clock domain
  reference/
    records.jsonl          simulator reference channel, separate from features
    observation_links.jsonl exact frame links only; no guessed object matching
  annotations/
    approved.jsonl         optional independently verified input, never auto-created
    observations.jsonl     shared annotation IDs; unknown labels are null
    verified_normal.jsonl  verified-normal storage (empty in this pilot)
    independently_validated.jsonl independent validated storage (empty in pilot)
    unknown.jsonl          unverified observations, with null labels
  metadata/
    <run_id>.json          configuration, capture status and channel counts
    <run_id>.manifest.json SHA-256 for every preserved raw file
    <run_id>.sources.json  imported source inventory and byte hashes
    schema.json            feature allowlists, graph shapes, units and null policy
    data_dictionary.md     native feature definitions and source fields
    frames.jsonl           includes empty perception events
    partitions.json        optional explicit independent-run assignments
  reports/
    quality.json           full on-disk validation and availability results
    normalization_issues.jsonl
    counts_over_time.csv   node/edge counts; unknown simulation times left empty
    pilot_summary.json
    explorer.html          standalone offline graph slider and statistics
```

Generated datasets remain under the repository's existing `datasets/` ignore rule. Executable code, tests and documentation are regular source files. An interrupted initial import encountered malformed legacy CPM JSON; that failed build was preserved separately under `datasets/exfmd_cp_v1_incomplete`. The completed pilot is `datasets/exfmd_cp_v1`.

To import a different existing recording, rebuild and inspect it:

```bat
python -m scripts.exfmd_cp --root datasets\exfmd_cp_other import-run --source results\integrated\demo-002 --run-id integrated-demo-002
python -m scripts.exfmd_cp --root datasets\exfmd_cp_other build
python -m scripts.exfmd_cp --root datasets\exfmd_cp_other validate
python -m scripts.exfmd_cp --root datasets\exfmd_cp_other visualize
```

This specific alternate recording has empty detections; it does not create labelled examples. An importer selects ROS perception callbacks if present, otherwise Fusion traces, otherwise joined-perception files. Other representations remain in `original/` rather than being counted again. Standalone final snapshots are preserved but excluded from observation history. Every original object within the chosen stream is kept; repeated observations are reported, never dropped.

## Continuous passive recording

The `Recorder` API accepts separate perception/CPM/F2MD/reference channels, serializes concurrent callbacks and flushes every append. Each envelope has a run ID, monotonic per-channel record ID, capture wall time, optional acquisition monotonic time, observer identity, source and the unchanged parsed payload. Imported original files are also byte-exact. Observation IDs append the original object index to the perception record ID. Callback repeats receive different IDs.

The stdin interface is usable on Windows without ROS. It expects real upstream JSONL envelopes with `channel`, `payload`, and, for perception, an `observer_id`. The payload must contain the producer's original `objects` list. This is an interface, not a command that generates measurements:

```bat
python -m scripts.exfmd_cp record-stdin --run-id recorded-session-001 --metadata docs\exfmd_cp\run_metadata.template.json < recorded-events.jsonl
python -m scripts.exfmd_cp build
```

`recorded-events.jsonl` must exist and contain actual upstream measurements. The metadata template has null unavailable values and documented expected units; replace values only with recorded run information. A run ID cannot be reused or contain path separators. After an interruption, retain the incomplete capture and use a new run ID.

The optional ROS subscriber requires an **already configured and running** ROS2 environment. It uses `std_msgs/String` perception topics and `std_msgs/ByteMultiArray` CPM topics. It does not launch the simulator. From Windows CMD, when the existing `exfmd-ros` container is already running and `/repo` is mounted:

```bat
docker exec -it exfmd-ros bash -lc "source /opt/ros/humble/setup.bash && cd /repo && python3 -m scripts.exfmd_cp --root datasets/exfmd_cp_capture record-ros --run-id capture-001 --topic /carla/hero/perceived_objects=/carla/hero --cpm-topic /simulator/vehicle1/cpm --cpm-topic /simulator/vehicle2/cpm --cpm-topic /simulator/vehicle3/cpm"
```

Stop this subscriber with Ctrl+C. Multiple `--topic TOPIC=OBSERVER` arguments preserve different observers separately; observer identity is a recorded namespace, not an inferred ITS station number. Exact original perception `String.data` is additionally retained in `ros-perception-strings.jsonl`. CPM copies retain original bytes as hex. Best-effort QoS accepts both best-effort and reliable publishers; network/queue losses remain possible. A clean shutdown means the captured files closed correctly, not that every publisher message was delivered.

Use `--watch CHANNEL=DIRECTORY` to preserve native `cpm`, `f2md` or `reference` histories during an acquisition. The watcher archives each observed byte revision and consumes each appended JSONL event once. A truncated log or incomplete final record fails capture. Some native sources finalize their logs only at shutdown.

After the recorder closes and the simulator finishes, attach the finalized attempt to the **same** run ID:

```bat
python -m scripts.exfmd_cp --root datasets\exfmd_cp_capture finalize-run --run-id capture-001 --source path\to\attempt-01
python -m scripts.exfmd_cp --root datasets\exfmd_cp_capture build
python -m scripts.exfmd_cp --root datasets\exfmd_cp_capture validate
```

The finalizer retains its own SHA-256 manifest, imports simulator reference data and native communication records, and preserves the original ROS log bytes. It uses the passive recorder as the observation stream. A single-observer live capture can supplement a missing score when a same-frame archived Fusion contract exactly equals the recorded ROS payload. The native Fusion trace remains the provenance for this score.

`python -m scripts.exfmd_cp.acquire --help` lists the integrated launcher options for a dedicated Docker environment. The launcher starts the passive subscriber, waits for its subscriptions, runs the existing simulation, closes the subscriber and attaches native artifacts under the same run ID.

## Feature and graph semantics

Native numerical inputs are x/y/z, vx/vy, speed, optional acceleration/heading, observation distance, score, sensor range, hits and native class ID. Category and sensor type remain strings, separate from numerical arrays. Missing values use JSON null / empty CSV fields. `schema.json` and `data_dictionary.md` specify order, definitions, units and availability statistics in `quality.json`. No fitting, scaling, imputation or class discovery is performed.

Speed is the native scalar when recorded; otherwise it is derived from declared ground ENU components. Distance is the native recorded distance; otherwise it is a planar norm for declared relative ENU positions. Scalar acceleration may use only a previous valid speed from the same observer-scoped track, clock and declared ground frame, with a positive interval no longer than one second. First-hit initialization, missing time, clock changes and longer gaps cannot create temporal acceleration. Legacy zeros are preserved and flagged with `velocity_status`; masks distinguish missingness, not reliability. Native score 1.0 is a producer constant, not calibrated confidence.

Positions in contract v2 are ENU offsets from a moving observer reference; their origin is retained per node. Ground velocity is labelled separately. Stations have a type flag and missing kinematics because reference trajectories are held out from model features. Legacy local/world axes and velocity meaning cannot be recovered from the unversioned payload, so no retrospective coordinate conversion is performed. Geospatial proximity edges are never invented.

For timestamped contract v2, a graph groups exact `(run_id, time_base, measurement_time_s)` events. Different clocks never merge. A graph contains observing stations and observer-scoped track hypotheses, directed station-to-track edges, original observation IDs, `x`, `edge_index`, `edge_attr`, masks, categories, per-edge provenance/validity, and graph-level run context. Several observers of a physical object remain separate hypotheses unless an independent association is supplied in future work. Local track numbers are scoped by run, observer and tracker epoch; decreasing hits starts a fresh inferred epoch. ID reuse without a reset signal remains unresolved.

If several measurements of the same local track occur at one timestamp, separate state-instance nodes preserve every measurement; `track_keys` retains their common track scope. No value is averaged, selected as authoritative or coalesced. Temporal consumers align by track keys and remain within one run/clock; node order is not a persistent identity. Empty perception events produce station-only graphs.

For legacy recordings, `timestamp` and `time_base` are null, graphs are grouped by callback record ID, and sequence manifests set `temporal_ready=false`. Recorder monotonic time is useful acquisition provenance but is not simulator time, and is not comparable across runs or processes.

The optional adapter follows [PyTorch Geometric's documented Data tensor conventions](https://pytorch-geometric.readthedocs.io/en/latest/generated/torch_geometric.data.Data.html): `x` is N by 11, `edge_index` is 2 by E, and `edge_attr` is E by 13. `num_nodes` is explicit, including station-only graphs. On a separate environment with compatible `torch` and `torch_geometric` installed:

```python
from scripts.exfmd_cp.pyg import iter_pyg

for data in iter_pyg("datasets/exfmd_cp_v1/graphs/graphs.jsonl"):
    print(data.num_nodes, data.edge_index.shape, data.observation_ids)
```

JSON null numerical values become NaN in tensors and carry explicit missingness masks; unknown timestamps become NaN. Future experiments must choose training-only imputation and categorical encoding and an appropriate temporal collation strategy before passing these tensors to GCN/GAT/GRU layers. The optional PyG runtime was not exercised locally because neither package is installed. CSV/JSON generation and all core tests run without it.

## Independent annotations and partitions

`reference/records.jsonl` preserves physical simulator telemetry. An exact run/frame match may create an independent reference pointer, but it does not assert that a local tracker corresponds to a simulator actor. Legacy pilot observations lack frame IDs, so all per-observation reference links are unresolved. The native probe has a different run ID and cannot annotate the Fusion recording.

Every observation gets a shared annotation entry with `status=unknown` and `label=null` unless independently approved evidence is provided in `annotations/approved.jsonl`. An approved record requires an existing unique observation ID, `verified=true`, `validator`, `evidence_ref`, a nonempty label, `source_kind=simulator_reference` or `approved_research_recording`, and a status of `verified_normal` or `independently_validated`. `verified_normal` requires the label `normal`. These provenance declarations must be reviewed by the researcher; software cannot establish their scientific truth. Predictions, directory names and ordinary sensor errors never produce labels. No pilot observation has been marked normal or malicious.

Partition assignments are explicit mappings from run IDs to `train`, `validation` and `test`. At least one independent observation-bearing run is required in each partition. Every imported run must be assigned, and identical perception streams cannot appear in different partitions. Reference-only runs cannot fill an otherwise empty partition. The validator rechecks saved assignments. This detects exact stream copies; the researcher must still verify scenario/seed independence and avoid overlapping excerpts under different run names. No row-level split is generated.

Once enough independent recordings exist, save the real assignments in `run-partitions.json`, then run:

```bat
python -m scripts.exfmd_cp split --assignment run-partitions.json
python -m scripts.exfmd_cp validate
```

Do not fit a scaler, imputer, category vocabulary or sequence window across partitions. No model training is part of this implementation.

## Validation and limitations

`validate` recomputes normalization from preserved raw data, verifies all raw SHA-256 manifests and channel counts, checks CSV/JSON equality, validates identifier scope, numeric values, declared units, timestamps and frame-time consistency, and verifies every graph edge, node feature, mask, categorical value and annotation/reference pointer against its observation. It reports repeated values without removing them, missing feature counts, empty frames, graph counts, recording channel counts, malformed native logs and missing synchronization. Fixed feature allowlists keep independent reference data, source actor IDs, predictions and labels out of model arrays.

Quality `passed=true` means the integrity and correspondence checks passed. Temporal readiness additionally requires recorded simulation timestamps and frame IDs. The validator checks frame/time agreement across observers and checks available independent CARLA and SUMO reference timestamps in their declared clocks. `reference_time_matched_frames` reports the cross-source coverage. Coordinate readiness requires ENU observations, ground ENU velocity declarations and per-frame origins. Annotation status remains independent of these checks.

The core build currently materializes one dataset in memory. Large runs should be partitioned on disk and streamed in a subsequent scalability phase. It uses exact timestamps rather than heuristic nearest-neighbor synchronization. It does not decode arbitrary rosbag2/CDR or ASN.1 binaries, infer physical object associations, recover historical missing clocks, infer station pseudonym mappings, calibrate confidences, or verify annotation evidence scientifically.

The test fixtures are isolated temporary unit inputs, never exported as recordings or included in the pilot. Offline tests cover repeated/multiple observers, missing identifiers, empty frames, temporal causality and clock separation, tracker resets, incompatible units, raw tampering, corrupted graph values/connectivity, annotation leakage/tampering, native malformed logs, byte preservation, sidecar appends, independent splits, CLI execution and HTML escaping.

The browser connector timed out during this task. The standalone explorer's JavaScript and interaction checks are performed offline; rendered browser appearance is not claimed as verified. Live ROS delivery and optional PyG execution also require the corresponding runtime environments and remain integration checks for a future recording session.

If Node.js is available, reproduce the explorer script/navigation check from CMD:

```bat
node tests\exfmd_cp\check_explorer.cjs
```

Required next recordings: contract-v2 perception for all observers; exact `frame-times.jsonl`/joined SUMO mappings; complete native CPM TX/RX and F2MD event/status logs; same-run CARLA/SUMO physical reference telemetry and actor identity mappings kept in reference storage; recorded weather, sensor settings, coordinate/georeference conventions, scenario/seed and station mapping; and independently reviewed annotation evidence. At least three genuinely independent observation-bearing runs are needed before train/validation/test allocation.
