"""Build the highway network: about 2 km, 3 lanes per direction, one on-ramp.

Run from anywhere:  python networks/highway/build.py

Plain XML (nodes, edges, explicit lane connections) is written next to this script and
converted with netconvert without offset normalisation, so W equals the coordinates below.
Geometry in W (x east, y north):
- Eastbound carriageway along y = 0 (lanes extend south of the node line):
  w(0,0) -> m(1000,0), 3 lanes; m -> a(1250,0), 4 lanes (acceleration lane on the right);
  a -> e(2000,0), 3 lanes. The acceleration lane ends at a, so ramp traffic must merge.
- On-ramp r(600,-45) -> m, 1 lane, 80 km/h; its shape runs parallel to the mainline over
  the last 110 m, at the acceleration lane centre (y = -11.2), keeping junction m compact.
- Westbound carriageway e2(2000,4) -> wm(1000,4) -> w2(0,4), 3 lanes (lanes extend north).
  It is split at wm so randomTrips can form westbound trips (it never routes an edge to itself).
Mainline speed 120 km/h. Pedestrians and bicycles are not allowed. There are no sidewalks.
Sparse roadside structures (4 small rectangles) stand at least 4 m from the road surface.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from _common import (  # noqa: E402
    SETBACK_M,
    run,
    strip_generated_date,
    summary,
    sumo_bin,
    surface_layers,
    write_static_map,
)

NODES = """<?xml version="1.0" encoding="UTF-8"?>
<nodes>
    <node id="w" x="0" y="0" type="priority"/>
    <node id="r" x="600" y="-45" type="priority"/>
    <node id="m" x="1000" y="0" type="priority"/>
    <node id="a" x="1250" y="0" type="priority"/>
    <node id="e" x="2000" y="0" type="priority"/>
    <node id="e2" x="2000" y="4" type="priority"/>
    <node id="wm" x="1000" y="4" type="priority"/>
    <node id="w2" x="0" y="4" type="priority"/>
</nodes>
"""

_DISALLOW = 'disallow="pedestrian bicycle"'
EDGES = f"""<?xml version="1.0" encoding="UTF-8"?>
<edges>
    <edge id="eb_in" from="w" to="m" numLanes="3" speed="33.33" priority="3" {_DISALLOW}/>
    <edge id="ramp" from="r" to="m" numLanes="1" speed="22.22" priority="1" {_DISALLOW}
          spreadType="center" shape="600,-45 880,-14 990,-11.2"/>
    <edge id="eb_merge" from="m" to="a" numLanes="4" speed="33.33" priority="3" {_DISALLOW}/>
    <edge id="eb_out" from="a" to="e" numLanes="3" speed="33.33" priority="3" {_DISALLOW}/>
    <edge id="wb_in" from="e2" to="wm" numLanes="3" speed="33.33" priority="3" {_DISALLOW}/>
    <edge id="wb_out" from="wm" to="w2" numLanes="3" speed="33.33" priority="3" {_DISALLOW}/>
</edges>
"""

CONNECTIONS = """<?xml version="1.0" encoding="UTF-8"?>
<connections>
    <connection from="eb_in" to="eb_merge" fromLane="0" toLane="1"/>
    <connection from="eb_in" to="eb_merge" fromLane="1" toLane="2"/>
    <connection from="eb_in" to="eb_merge" fromLane="2" toLane="3"/>
    <connection from="ramp" to="eb_merge" fromLane="0" toLane="0"/>
    <connection from="eb_merge" to="eb_out" fromLane="1" toLane="0"/>
    <connection from="eb_merge" to="eb_out" fromLane="2" toLane="1"/>
    <connection from="eb_merge" to="eb_out" fromLane="3" toLane="2"/>
</connections>
"""

# Roadside structures: (x centre, side) with side +1 north of westbound, -1 south of eastbound.
STRUCTURES = ((250.0, 1), (750.0, -1), (1400.0, 1), (1800.0, -1))
STRUCT_W, STRUCT_D = 15.0, 10.0


def roadside_structures(surfaces) -> list:
    from shapely.geometry import box

    clearance = surfaces.buffer(SETBACK_M, join_style="mitre")
    out = []
    for xc, side in STRUCTURES:
        # Start next to the carriageway and step outward until clear of the setback zone.
        for k in range(200):
            offset = 10.0 + 0.5 * k
            y0 = 4.0 + offset if side > 0 else -offset - STRUCT_D
            rect = box(xc - STRUCT_W / 2, y0, xc + STRUCT_W / 2, y0 + STRUCT_D)
            if not rect.intersects(clearance):
                out.append(rect)
                break
        else:
            raise RuntimeError(f"No clear position for structure at x={xc}")
    return out


def main() -> None:
    (HERE / "highway.nod.xml").write_text(NODES, encoding="utf-8")
    (HERE / "highway.edg.xml").write_text(EDGES, encoding="utf-8")
    (HERE / "highway.con.xml").write_text(CONNECTIONS, encoding="utf-8")
    run(
        [
            sumo_bin("netconvert"),
            "--node-files", "highway.nod.xml",
            "--edge-files", "highway.edg.xml",
            "--connection-files", "highway.con.xml",
            "--no-turnarounds", "true",
            "--offset.disable-normalization", "true",
            "--output-file", "highway.net.xml",
        ],
        cwd=HERE,
    )  # fmt: skip
    net_path = HERE / "highway.net.xml"
    strip_generated_date(net_path)

    drivable, walkable, _ = surface_layers(net_path)
    buildings = roadside_structures(drivable.union(walkable))
    collection = write_static_map(HERE / "static_map.geojson", buildings, drivable, walkable)
    print("static_map:", summary(collection))


if __name__ == "__main__":
    main()
