"""Chronological receiver observations in the contract's world frame."""

import json
from collections import defaultdict
from dataclasses import dataclass

from exfmd.contract.io import ReceiverView


@dataclass(frozen=True)
class Event:
    kind: str
    time_ms: int
    header: dict
    objects: tuple[dict, ...] = ()
    sensors: tuple[dict, ...] | None = None


def replay(view: ReceiverView):
    """Tie order is ego snapshot, CAM, CPM. File order breaks ties within each kind."""
    objects = defaultdict(list)
    for row in view.rx_cpm_objects.to_pylist():
        objects[row["msg_id"]].append(row)
    tracks = defaultdict(list)
    for row in view.ego_tracks.to_pylist():
        tracks[row["t_ms"]].append(row)
    events = []
    for pose in view.ego_pose.to_pylist():
        t = pose["t_ms"]
        events.append(Event("ego", t, pose, tuple(tracks.pop(t, ()))))
    for t, rows in tracks.items():
        events.append(Event("ego", t, {}, tuple(rows)))
    events.extend(Event("cam", h["t_rx_ms"], h) for h in view.rx_cams.to_pylist())
    events.extend(Event("cpm", h["t_rx_ms"], h) for h in view.rx_cpm_messages.to_pylist())
    regions = {}
    for event in sorted(events, key=lambda e: e.time_ms):
        if event.kind != "cpm":
            yield event
            continue
        h = event.header
        sender, generation = h["sender_id"], h["t_gen_ms"]
        last_generation, sensors = regions.get(sender, (-1, None))
        if h["sensor_info_json"] is not None and generation >= last_generation:
            sensors = tuple(json.loads(h["sensor_info_json"]))
            regions[sender] = generation, sensors
        rows = objects.pop(h["msg_id"], ())
        if len(rows) != h["n_objects"]:
            raise ValueError(f"CPM object count mismatch in {h['msg_id']}")
        world = tuple(r | {"x": h["ref_x"] + r["dx"], "y": h["ref_y"] + r["dy"]} for r in rows)
        yield Event("cpm", event.time_ms, h, world, sensors)
    if objects:
        raise ValueError("Received objects without a matching CPM")
