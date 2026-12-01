# ExFMD-CP v1 implementation report

Completed on 30 November 2026, using existing local recordings and offline execution only.

The executable package is `scripts/exfmd_cp/`. It provides append-only passive recording, ROS subscription and native sidecar capture, byte-preserving offline import, canonical observation normalization, CSV/JSONL export, directed temporal graph generation, annotation/reference isolation, independent-run partition preparation, on-disk quality control and an offline graph explorer. Reproduction commands and architecture findings are in [README.md](README.md).

## Delivered pilot

| Output/evidence | Count/result |
|---|---:|
| Recorded perception callbacks, integrated demo-003 | 74 |
| Empty perception frames retained | 1 |
| Individual tabular observations | 146 |
| Directed observation graph edges | 146 |
| Graphs in acquisition order | 74 |
| Nodes per graph | 1 for the empty frame, 3 for the 73 nonempty frames |
| Independent simulator trajectory records | 225 |
| ROS CPM byte copies, integrated demo-003 | 38 |
| Native CPM TX/RX log containers, separate probe | 6 |
| Native F2MD alerts, separate probe | 38 |
| Native CPM containers with malformed JSON | 3 TX containers; archived unchanged |
| Repeated observation values | 12; all retained |
| Verified normal / independently validated annotations | 0 / 0 |
| Unknown annotation entries | 146 |
| Per-observation simulator reference matches | 0; frame/time/object correspondence unavailable |
| Structural preservation and correspondence checks | Passed |
| Temporal/coordinate readiness | Both false for the legacy pilot |

The six native containers are files, not a count of transmitted/received CPM events. Their metadata and contained records remain intact. F2MD probe records belong to another run and are never joined to perception observations from the integrated run. Neither `GENUINE` paths nor `checkfailed` results create labels.

Available for all 146 observations: x/y/z, vx/vy, native speed, distance, score, category, class ID and hits. Unavailable for all observations: simulation measurement time, CARLA measurement frame, coordinate/velocity-frame declarations, object heading, supported acceleration, per-observation sensor type and range. All score values are 1.0 and should not be interpreted as calibrated confidence. Legacy zero initialization velocities are retained with validity context.

Weather, traffic density, recorded sensor configuration, native observer ITS station mapping, approved research annotations and verified normal recordings are unavailable. Current source-code defaults are not substituted for historical measurements. The 225 simulator reference samples have their own SUMO times/CARLA frames, but the perception observations have no common measurement key; no nearest-wall-time or object-position match is invented.

## Validation evidence

The 28 dataset-specific offline tests pass. They cover byte-exact preservation, duplicate/multiple observer cases, local identifier scoping, empty-frame coverage and variable graph sizes, causal acceleration, distinct clocks, tracker reset, invalid identifiers/units/times, frame-time consistency, raw corruption, graph correspondence/connectivity and observer identity, annotation/prediction separation, annotation tampering, malformed native logs, append-log revisions, independent-run partition checks, CLI execution and safe standalone HTML generation. Unit fixtures are temporary inputs and are never included in the recorded pilot.

The explorer also has a Node-based offline script/interaction check: first/next/previous/last frames, graph edge counts and timeline generation. It uses no network or external JavaScript library. The browser connector timed out during this task, so rendered browser appearance was not visually verified.

The existing `tests/cpm` suite was additionally checked: 17 discovered cases, 11 passed and six errors. Five errors require NumPy, absent from the active Python environment; one existing `test_core_archive_allows_only_verified_line_endings` case conflicts with the unchanged strict byte-hash check in `scripts/cpm/runtime.py`. No existing simulation, perception, CPM or F2MD source was modified. These broader failures are not dataset-test failures and were not hidden or bypassed.

PyTorch/PyTorch Geometric are absent locally, so the optional adapter has not been exercised against those runtimes. It follows the [official PyG Data shape conventions](https://pytorch-geometric.readthedocs.io/en/latest/generated/torch_geometric.data.Data.html), includes explicit node counts/masks and retains observation IDs and independent annotation/reference pointers. Live ROS subscription is implemented but not executed in this offline phase. No CARLA process or container was started and no model was trained.

## Scientific and operational limits

The legacy pilot validates record preservation and view correspondence. It is not a synchronized, physically aligned or labelled temporal research dataset. For timestamped contract-v2 inputs, the same implementation groups exact declared simulation timestamps, preserves per-observer ENU origins and clock domains, emits temporal sequence manifests and derives acceleration only from supported causal ground-speed measurements.

Object hypotheses are observer-scoped tracks, not established global identities. Decreasing hits starts an inferred tracker epoch; identifier reuse without a signal cannot be resolved. Repeated measurements at the same instant receive separate state-instance nodes and retain all edges. No physical objects are merged, and no spatial neighbor edges are fabricated. An exact reference-frame pointer denotes matching time/frame availability only, not matching object identity.

Recorder flushing and clean close protect the captured files but cannot guarantee lossless ROS delivery. Native sidecar polling cannot recover revisions overwritten between polls or incomplete logs not finalized by the producer. Preserve full native history directories and import finalized outputs. Malformed legacy logs remain raw evidence with explicit parse failures. The build is currently in memory and should be streamed/partitioned for large-scale runs.

The annotation interface enforces declared evidence provenance and isolation but cannot establish whether a human-approved label is scientifically correct. Split checking catches exact recording reuse; researchers must still verify scenario/seed independence and rule out overlapping excerpts. No train/validation/test allocation was made because three independent observation-bearing recordings are not available in this pilot.

## Next recording requirements

1. Full contract-v2 perception histories for every observer, preserving frame IDs, simulation measurement times, coordinate origins, ground velocity frame, tracker epoch and native object measurements.
2. Exact CARLA-frame/SUMO-time mapping and same-run independent physical reference telemetry; actor identity mappings must stay in reference storage.
3. Complete native CPM TX/RX traces and F2MD decision/evaluation event histories, with their actual clocks and station IDs.
4. Recorded scenario/seed, weather, sensor attributes/mounts/ranges, georeference, units, time conventions, run ID and observer/station mapping.
5. Independently reviewed annotation evidence and at least three independent observation-bearing runs before assigning train/validation/test partitions.

The required `raw`, `tabular`, `graphs`, `reference`, `annotations`, `metadata` and `reports` directories exist under `datasets/exfmd_cp_v1`. Original source recordings remain untouched; generated artifacts follow the repository's existing dataset ignore rule.
