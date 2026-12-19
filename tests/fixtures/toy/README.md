# Contract v1 toy scenes

These deterministic unit fixtures exercise receiver replay and detection. The rows
describe a hand-built scene. Each run covers 0 through 9,900 ms in 100 ms steps.
Two equipped cars drive east at 3 m/s behind a third, unequipped car. A stationary
RSU overlooks the straight two-lane road. All three stations send a CPM to both
peers at each tick. Both equipped cars also broadcast a CAM. Delivery is lossless.

```sh
python -m exfmd.fixtures.toy_scene --scene all --out tests/fixtures/toy
python -m pytest tests/detect/test_fixtures.py
```

Use a scene name in place of `all` to build one run. Get its opaque run ID with
`exfmd.fixtures.toy_scene.run_id_for(name)`. The default seed is 41. The fixtures
share pseudonyms and baseline noise so pairs can be compared. Their split is
`fixture`. Generate other seeds into a separate dataset root.

| Scene | Genuine | Benign error | Malicious | Drop labels | What to look for |
| --- | ---: | ---: | ---: | ---: | --- |
| clean | 1200 | 0 | 0 | 0 | Stable positions and velocities. Six transmitted object reports per tick. |
| benign_noise | 1196 | 6 | 0 | 0 | Clutter at 2.5 s, a misclassification at 5 s and a 4σ position error at 6.5 s. Each reaches two receivers. |
| naive_ghost | 1200 | 0 | 80 | 0 | An extra object reports 85 m/s. The speed check should flag it. |
| stealthy_ghost_witnessed | 1200 | 0 | 80 | 0 | A smooth extra track in the other lane. The RSU and the second car can both see the empty spot. |
| stealthy_ghost_unwitnessed | 1200 | 0 | 80 | 0 | The building blocks the RSU sightline and the spot is beyond the second car's range. Witness evidence should be neutral. |
| pos_offset_drift | 1120 | 0 | 80 | 0 | One real car's reported position drifts by 0.05 m per tick, reaching 2 m. |
| drop_witnessed | 1120 | 0 | 0 | 80 | Car 1 omits the lead car while the RSU and car 2 keep seeing it. The missing reports have separate drop labels. |
| replay | 1198 | 0 | 2 | 0 | At 6 s car 1 repeats the complete 3 s CPM payload, preserving the original reference pose, generation and measurement times. A fresh message key identifies the second delivery. |

The four-second episodes include ticks from 3.0 through 6.9 s. Counts above are
per reception. A positive transmitted edit normally yields two annotations.
The RSU and cars sense vehicle centres using range, field of view and intersection
with the single building rectangle. Ego tracks follow those observations directly.
Each sensor/target pair has a fixed Gaussian error across its short track
(σ = 0.04 m per position axis and 0.01 m/s per velocity axis). The fixture uses
exact station reference poses with a declared 0.01 m grid-scale uncertainty.
Velocity, offset and reference fields follow the contract's transmitted grids.
The scene definition supplies labels and caps independent witness counts at two.

The version-root `runs.parquet` indexes the eight run directories. Each snapshot
contains all contract tables, including typed empty detector outputs, and the
three-layer GeoJSON map. The test compares SHA-256 hashes of every regenerated
Parquet and GeoJSON file with these committed files.
