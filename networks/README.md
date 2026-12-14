# SUMO networks for the CPU-only pipeline

Each network directory holds a build script, the generated `<name>.net.xml` and
`static_map.geojson`. The map has three contract layers in world frame W, the SUMO net
Cartesian frame in metres: `buildings`, `drivable` (lane shapes buffered by lane width, plus
junction shapes) and `walkable` (sidewalks, crossings and walking areas, buffered the same
way). Layers may overlap: a crossing is both drivable and walkable.

Rebuild all networks with the project venv (SUMO 1.29.0 from the `eclipse-sumo` wheel):

```bash
python networks/gyrovia/build.py
python networks/intersection/build.py
python networks/highway/build.py
```

Builds are deterministic. Rebuilding gives byte-identical files because the generation
date is stripped from SUMO's XML header. Shared helpers live in `networks/_common.py`.

| Network | Source | Size | Vehicle lanes | Pedestrians | Buildings |
| --- | --- | --- | --- | --- | --- |
| `gyrovia` | Copy of the legacy UPHF track net (`cosimulation/.../uphf_piste/uphf_piste.net.xml`, OpenDRIVE origin), sidewalks and crossings added with netconvert | 150 x 65 m | 0.81 km, 1 lane per edge, no signals | yes (43 crossings) | 8 synthetic 6 x 6 m lots in the track infield |
| `intersection` | netgenerate 3x3 grid, 120 m spacing, 80 m approach arms, 2 lanes per direction, 50 km/h; netconvert `--sidewalks.guess --crossings.guess --tls.guess` | 400 x 400 m | 8.1 km, 9 signalised junctions | yes (36 crossings) | 64 synthetic lots in all blocks |
| `highway` | Plain XML: 2 km, 3 lanes per direction, 120 km/h, 1 on-ramp (80 km/h) with a 250 m acceleration lane | 2000 x 49 m | 12.6 km | no (pedestrians and bicycles disallowed) | 4 sparse 15 x 10 m roadside structures |

Buildings are **synthetic** because none of the networks has real building polygons. They
are deterministic axis-aligned rectangles set back 4 m from the drivable and walkable
surface. In `intersection` they fill every block. In `gyrovia` they go only in blocks
fully enclosed by roads.

## Default scenarios: actor counts and runtime

Scenario configs are in `configs/scenarios/<network>_default.yaml`: 120 s recorded after
a 30 s warmup, 100 ms step. The numbers below were measured on the development laptop
(Windows 11, Python 3.11.9, CPU only) with

```bash
python -m exfmd.sim.truth --config configs/scenarios/<network>_default.yaml \
    --out datasets/dev/truth_only/ --seed <1|2|3>
```

Wall time covers the whole run: demand generation, SUMO, validation and Parquet writing.
"Actors" counts distinct actors present during the recorded 120 s.

| Network | Density (veh / lane-km / h) | Seed | Cars | Trucks | Cyclists | Pedestrians | Mean actors per step | Stopped vehicle rows | Equipped stations | Wall time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gyrovia | 2000 | 1 | 59 | 4 | 6 | 9 | 14.5 | 15 % | 44 | 2.1 s |
| gyrovia | 2000 | 2 | 58 | 3 | 8 | 8 | 20.3 | 36 % | 40 | 2.5 s |
| gyrovia | 2000 | 3 | 59 | 4 | 9 | 9 | 13.8 | 8 % | 47 | 1.8 s |
| intersection | 350 | 1 | 105 | 12 | 26 | 26 | 88.0 | 39 % | 78 | 3.6 s |
| intersection | 350 | 2 | 107 | 12 | 26 | 26 | 83.0 | 39 % | 80 | 2.9 s |
| intersection | 350 | 3 | 106 | 12 | 26 | 26 | 87.7 | 44 % | 83 | 2.9 s |
| highway | 350 | 1 | 157 | 28 | 0 | 0 | 70.6 | 0 % | 122 | 2.9 s |
| highway | 350 | 2 | 156 | 28 | 0 | 0 | 69.2 | 0 % | 128 | 2.5 s |
| highway | 350 | 3 | 157 | 28 | 0 | 0 | 71.6 | 0 % | 130 | 2.5 s |

"Equipped stations" counts CPM senders and CAM-only vehicles plus the one RSU. Notes:

- Gyrovia has only 0.81 km of vehicle lanes and unsignalised priority junctions. At
  density 3000 almost half the vehicle rows were stopped (a jam), so the nominal density
  is 2000. It is still close to the jam threshold: seed 2 has 36 % stopped rows.
- The intersection's roughly 40 % stopped rows barely change between densities 250 and
  500 (42 %, 39 %, 38 %), so they reflect waiting at red lights rather than congestion.
- Per-kind trip counts barely vary between seeds. randomTrips inserts at a fixed period per
  actor kind, and only the departure times within each period are random.
