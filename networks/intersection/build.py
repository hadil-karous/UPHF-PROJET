"""Build the signalised urban grid network.

Run from anywhere:  python networks/intersection/build.py

1. netgenerate: a 3x3 grid of junctions, 120 m spacing, 2 lanes per direction at 50 km/h,
   with 80 m approach arms on the outer junctions so that all nine junctions are 4-way.
2. netconvert: --sidewalks.guess, --crossings.guess and --tls.guess (signals).
3. Synthetic buildings: rectangular lots in every block between roads (the four inner
   blocks and the outer quadrants between the approach arms), set back 4 m from drivable
   and walkable surface.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from _common import (  # noqa: E402
    block_buildings,
    run,
    strip_generated_date,
    summary,
    sumo_bin,
    surface_layers,
    write_static_map,
)


def main() -> None:
    raw = HERE / "_raw.net.xml"
    run(
        [
            sumo_bin("netgenerate"),
            "--grid", "true",
            "--grid.number", "3",
            "--grid.length", "120",
            "--grid.attach-length", "80",
            "--default.lanenumber", "2",
            "--default.speed", "13.89",
            "--no-turnarounds", "true",
            "--output-file", raw.name,
        ],
        cwd=HERE,
    )  # fmt: skip
    run(
        [
            sumo_bin("netconvert"),
            "--sumo-net-file", raw.name,
            "--sidewalks.guess", "true",
            "--crossings.guess", "true",
            "--tls.guess", "true",
            "--no-turnarounds", "true",
            "--output-file", "intersection.net.xml",
        ],
        cwd=HERE,
    )  # fmt: skip
    raw.unlink()
    net_path = HERE / "intersection.net.xml"
    strip_generated_date(net_path)

    from shapely.geometry import box

    drivable, walkable, net = surface_layers(net_path)
    (xmin, ymin), (xmax, ymax) = net.getBBoxXY()
    frame = box(xmin, ymin, xmax, ymax)
    buildings = block_buildings(frame, drivable.union(walkable), enclosed_only=False)
    collection = write_static_map(HERE / "static_map.geojson", buildings, drivable, walkable)
    print("static_map:", summary(collection))
    print("traffic lights:", len(net.getTrafficLights()))


if __name__ == "__main__":
    main()
