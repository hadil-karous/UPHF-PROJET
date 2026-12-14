"""Build the Gyrovia (UPHF test track) network for the CPU-only pipeline.

Run from anywhere:  python networks/gyrovia/build.py

1. COPY the legacy net (converted from the CARLA OpenDRIVE map) into source/. The original
   file under cosimulation/ is never modified.
2. netconvert adds sidewalks and crossings so pedestrians can walk. Most track edges are
   17.88 m/s, above netconvert's default 13.89 m/s limits for guessing sidewalks and
   crossings, so both limits are raised to 25 m/s.
3. Synthetic buildings: the net has no polygons. Rectangular lots are placed only in blocks
   fully enclosed by roads (the track infield), set back 4 m from drivable and walkable surface.
"""

import shutil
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

ORIGINAL = (
    HERE.parents[1]
    / "cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples"
    / "uphf_piste/uphf_piste.net.xml"
)


def main() -> None:
    source = HERE / "source" / "uphf_piste.net.xml"
    source.parent.mkdir(exist_ok=True)
    shutil.copyfile(ORIGINAL, source)
    run(
        [
            sumo_bin("netconvert"),
            "--sumo-net-file", "source/uphf_piste.net.xml",
            "--sidewalks.guess", "true",
            "--sidewalks.guess.max-speed", "25",
            "--crossings.guess", "true",
            "--crossings.guess.speed-threshold", "25",
            "--output-file", "gyrovia.net.xml",
        ],
        cwd=HERE,
    )  # fmt: skip
    net_path = HERE / "gyrovia.net.xml"
    strip_generated_date(net_path)

    from shapely.geometry import box

    drivable, walkable, net = surface_layers(net_path)
    (xmin, ymin), (xmax, ymax) = net.getBBoxXY()
    frame = box(xmin - 30, ymin - 30, xmax + 30, ymax + 30)
    buildings = block_buildings(
        frame, drivable.union(walkable), enclosed_only=True, lot_m=20.0, gap_m=4.0, min_m=6.0
    )
    collection = write_static_map(HERE / "static_map.geojson", buildings, drivable, walkable)
    print("static_map:", summary(collection))


if __name__ == "__main__":
    main()
