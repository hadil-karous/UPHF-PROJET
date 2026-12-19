"""L3 witness evidence: does the rest of the receiver's picture confirm or contradict a claim?

For every received CPM the claims are compared, at their own measurement time, with an
evidence pool that never contains the claiming sender:

* the receiver's latest ``ego_tracks`` snapshot and its own pose (the receiver is a source);
* the latest report of every object from other CPM senders, kept for ``witness_window_ms``;
* CAMs of other stations received within ``cam_window_ms`` (a station reporting itself).

Every pool object is predicted to the claim time with constant velocity. Association uses the
squared Mahalanobis distance with the summed claim and witness covariances (each including its
reference-position sigma), a chi-square gate and one Hungarian assignment per witness.

A witness is *expected to see* a claim when the claim centre lies in the witness's declared
sensing region (latest ``sensor_info`` for CPM senders, ``ego_sensors`` for the receiver) and
at least ``visible_fraction_min`` of the rays from the witness to the claimed box avoid the
map's buildings and the boxes of other known objects. CAM-only stations are not visual
witnesses. Expected but unassociated witnesses contradict the claim.

Drops: objects confirmed by at least two independent stations other than a sender, that the
sender should see and has not reported for ``drop_absence_ms``, become drop candidates.
"""

import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely
import yaml
from scipy.optimize import linear_sum_assignment
from scipy.stats import chi2
from shapely.geometry import shape
from shapely.ops import unary_union

from exfmd.contract.enums import ObjectClass

from .plausibility import _region_distance

RAY_POINTS = 9  # four corners, four edge midpoints and the centre of the claimed box


@dataclass(frozen=True)
class Obs:
    """One observation of an object in the world frame W, with its source station."""

    src: int
    key: str
    t: int
    x: float
    y: float
    cov: np.ndarray
    vx: float | None = None
    vy: float | None = None
    speed_sigma: float | None = None
    cls: int = 0
    length: float | None = None
    width: float | None = None
    heading: float | None = None


def load_config(params=None):
    params = params or {}
    default = Path(__file__).resolve().parents[2] / "configs/detect/l3.yaml"
    with Path(params.get("l3_config", default)).open(encoding="utf8") as file:
        cfg = yaml.safe_load(file)
    cfg.update({k: params[k] for k in cfg.keys() & params.keys()})
    if not (
        0 < cfg["gate_probability"] < 1
        and 0 < cfg["visible_fraction_min"] <= 1
        and min(cfg["witness_window_ms"], cfg["cam_window_ms"], cfg["drop_absence_ms"]) > 0
        and min(cfg["ego_pose_sigma"], cfg["cam_speed_sigma"], cfg["unknown_speed_sigma"]) > 0
        and cfg["same_object_m"] >= 0
        and cfg["drop_presence_m"] > 0
        and 0 < cfg["overlap_min"] <= 1
    ):
        raise ValueError("Invalid L3 configuration")
    return cfg


def covariance(sx, sy, rho, extra=0.0):
    xy = sx * sy * rho
    return np.array([[sx**2 + extra**2, xy], [xy, sy**2 + extra**2]])


def mahalanobis2(a, b):
    """Squared Mahalanobis distance between two (x, y, cov) estimates."""
    dx, dy = a[0] - b[0], a[1] - b[1]
    s = a[2] + b[2]
    det = s[0, 0] * s[1, 1] - s[0, 1] * s[1, 0]
    if det <= 0:
        return math.inf
    return max(0.0, (s[1, 1] * dx * dx - 2 * s[0, 1] * dx * dy + s[0, 0] * dy * dy) / det)


def box_coords(x, y, heading, length, width):
    """Corners, edge midpoints and centre of an oriented box, shape (9, 2)."""
    c, s = math.cos(heading), math.sin(heading)
    hl, hw = length / 2, width / 2
    local = [
        (hl, hw), (-hl, hw), (-hl, -hw), (hl, -hw),
        (hl, 0), (0, hw), (-hl, 0), (0, -hw), (0, 0),
    ]  # fmt: skip
    return np.array([(x + c * u - s * v, y + s * u + c * v) for u, v in local])


def visible_fraction(origin, target_points, blockers):
    """Share of rays from origin to target points that cross no blocker geometry."""
    rays = shapely.linestrings(
        np.stack([np.broadcast_to(origin, target_points.shape), target_points], axis=1)
    )
    if len(blockers) == 0:
        return 1.0
    hit = shapely.intersects(rays[:, None], np.asarray(blockers, dtype=object)[None, :])
    return float(1.0 - hit.any(axis=1).mean())


class Evidence:
    """Causal receiver-side state. Feed every replay event in order via ``observe``."""

    def __init__(self, view, params=None):
        cfg = load_config(params)
        self.cfg = cfg
        self.gate = float(chi2.ppf(cfg["gate_probability"], 2))
        self.accel = {c.value: cfg["predict_accel_sigma"][c.name.lower()] for c in ObjectClass}
        self.dims = {c.value: tuple(cfg["default_dims"][c.name.lower()]) for c in ObjectClass}
        buildings = [
            shape(f["geometry"])
            for f in view.static_map.get("features", [])
            if f.get("properties", {}).get("layer") == "buildings"
        ]
        self.buildings = unary_union(buildings) if buildings else None
        if self.buildings is not None:
            shapely.prepare(self.buildings)
        self.receiver = None
        self.ego_sensors = tuple(view.ego_sensors.to_pylist())
        self.pose = None  # latest ego_pose row
        self.tracks = ()  # latest ego_tracks snapshot
        self.cams = {}  # station -> latest CAM header
        self.reports = defaultdict(dict)  # sender -> local id -> Obs
        self.last_cpm = {}  # sender -> latest CPM header
        self.sensors = {}  # sender -> latest declared sensor list
        self.missing = defaultdict(dict)  # sender -> consensus key -> missing since (ms)

    # ------------------------------------------------------------------ state
    def observe(self, event):
        if event.kind == "ego":
            if event.header:
                self.pose = event.header
                self.receiver = event.header["receiver_id"]
            if event.objects:
                self.tracks = event.objects
                self.receiver = event.objects[0]["receiver_id"]
        elif event.kind == "cam":
            h = event.header
            previous = self.cams.get(h["sender_id"])
            if previous is None or h["t_gen_ms"] >= previous["t_gen_ms"]:
                self.cams[h["sender_id"]] = h
        elif event.kind == "cpm":
            self.receiver = event.header["receiver_id"]

    def ingest(self, event):
        """Remember a scored CPM so that its sender can witness later claims."""
        h = event.header
        sender = h["sender_id"]
        previous = self.last_cpm.get(sender)
        if previous is None or h["t_gen_ms"] >= previous["t_gen_ms"]:
            self.last_cpm[sender] = h
        if event.sensors is not None:
            self.sensors[sender] = event.sensors
        memory = self.reports[sender]
        for r in event.objects:
            old = memory.get(r["local_object_id"])
            if old is None or r["t_meas_ms"] >= old.t:
                memory[r["local_object_id"]] = self.claim_obs(r, h["ref_sigma"])

    # ------------------------------------------------------------- observations
    def claim_obs(self, r, ref_sigma):
        v = r["vx"] is not None and r["vy"] is not None
        sv = None
        if v:
            sv = max(r["sigma_vx"] or 0.0, r["sigma_vy"] or 0.0) or self.cfg["cam_speed_sigma"]
        return Obs(
            src=r["sender_id"],
            key=f"{r['sender_id']}:{r['local_object_id']}",
            t=r["t_meas_ms"],
            x=r["x"],
            y=r["y"],
            cov=covariance(r["sigma_x"], r["sigma_y"], r["rho_xy"], ref_sigma),
            vx=r["vx"] if v else None,
            vy=r["vy"] if v else None,
            speed_sigma=sv,
            cls=r["cls"],
            length=r.get("length"),
            width=r.get("width"),
        )

    def _track_obs(self, r):
        v = r["vx"] is not None and r["vy"] is not None
        sv = max(r["sigma_vx"] or 0.0, r["sigma_vy"] or 0.0) if v else None
        return Obs(
            src=r["receiver_id"],
            key=f"rx:{r['local_object_id']}",
            t=r["t_ms"],
            x=r["x"],
            y=r["y"],
            cov=covariance(r["sigma_x"], r["sigma_y"], r["rho_xy"]),
            vx=r["vx"] if v else None,
            vy=r["vy"] if v else None,
            speed_sigma=sv or self.cfg["cam_speed_sigma"] if v else None,
            cls=r["cls"],
        )

    def _pose_obs(self, src, key, t, x, y, sigma, heading, speed, cls, length, width):
        moving = speed is not None
        return Obs(
            src=src,
            key=key,
            t=t,
            x=x,
            y=y,
            cov=np.eye(2) * sigma**2,
            vx=speed * math.cos(heading) if moving else None,
            vy=speed * math.sin(heading) if moving else None,
            speed_sigma=self.cfg["cam_speed_sigma"] if moving else None,
            cls=cls,
            length=length,
            width=width,
            heading=heading,
        )

    def receiver_self(self):
        p = self.pose
        if p is None:
            return None
        return self._pose_obs(
            p["receiver_id"], f"self:{p['receiver_id']}", p["t_ms"], p["x"], p["y"],
            self.cfg["ego_pose_sigma"], p["heading"], p["speed"],
            ObjectClass.UNKNOWN.value, p["length"], p["width"],
        )  # fmt: skip

    def cam_obs(self, h):
        return self._pose_obs(
            h["sender_id"], f"cam:{h['sender_id']}", h["t_gen_ms"], h["x"], h["y"],
            h["sigma_pos"], h["heading"], h["speed"], h["cls"], h["length"], h["width"],
        )  # fmt: skip

    def predict(self, o, t):
        """Constant-velocity prediction to t (ms): position and covariance."""
        dt = (t - o.t) / 1000.0
        if o.vx is None:
            grow = (self.cfg["unknown_speed_sigma"] * dt) ** 2
            return o.x, o.y, o.cov + np.eye(2) * grow
        grow = (o.speed_sigma * dt) ** 2 + (self.accel.get(o.cls, 3.0) * dt * dt / 2) ** 2
        return o.x + o.vx * dt, o.y + o.vy * dt, o.cov + np.eye(2) * grow

    def footprint(self, o, x, y):
        length, width = self.dims.get(o.cls, self.dims[0])
        length = o.length if o.length else length
        width = o.width if o.width else width
        heading = o.heading
        if heading is None:
            fast = o.vx is not None and math.hypot(o.vx, o.vy) > 0.5
            heading = math.atan2(o.vy, o.vx) if fast else 0.0
        return box_coords(x, y, heading, length, width)

    # ---------------------------------------------------------------- witnesses
    def witnesses(self, now, exclude):
        """Active visual witnesses: (station, origin, heading, sensors, observations, own pose).

        A witness does not perceive itself: a claim matching its own pose is not expected
        to appear among its observations.
        """
        out = []
        tracks = [self._track_obs(r) for r in self.tracks]
        me = self.receiver_self()
        if me is not None and self.receiver != exclude:
            origin = (me.x, me.y)
            out.append((self.receiver, origin, self.pose["heading"], self.ego_sensors, tracks, me))
        window = self.cfg["witness_window_ms"]
        for sender, header in self.last_cpm.items():
            if sender == exclude or now - header["t_rx_ms"] > window:
                continue
            reports = [o for o in self.reports[sender].values() if now - o.t <= window]
            cam = self.cams.get(sender)
            if cam is not None and now - cam["t_rx_ms"] <= self.cfg["cam_window_ms"]:
                own = self.cam_obs(cam)
                x, y, _ = self.predict(own, now)
                origin, heading = (x, y), cam["heading"]
            else:
                origin, heading = (header["ref_x"], header["ref_y"]), header["ref_heading"]
                own = self._pose_obs(
                    sender, f"ref:{sender}", header["t_gen_ms"], *origin,
                    max(header["ref_sigma"], 1e-3), heading, None, 0, None, None,
                )  # fmt: skip
            out.append((sender, origin, heading, self.sensors.get(sender), reports, own))
        return out

    def cam_pool(self, now, exclude):
        return [
            self.cam_obs(h)
            for s, h in self.cams.items()
            if s != exclude and now - h["t_rx_ms"] <= self.cfg["cam_window_ms"]
        ]

    def picture(self, now, exclude):
        """Every known object except the excluded station's reports, predicted to now."""
        objs = [self._track_obs(r) for r in self.tracks]
        me = self.receiver_self()
        if me is not None:
            objs.append(me)
        window = self.cfg["witness_window_ms"]
        for sender, memory in self.reports.items():
            if sender != exclude:
                objs.extend(o for o in memory.values() if now - o.t <= window)
        objs.extend(self.cam_pool(now, exclude))
        return objs

    def _polygon(self, o, now):
        return shapely.polygons(self.footprint(o, *self.predict(o, now)[:2])[[0, 1, 2, 3, 0]])

    def _blocker_set(self, now, picture):
        centres, boxes = [], []
        for o in picture:
            x, y, _ = self.predict(o, now)
            centres.append((x, y))
            boxes.append(shapely.polygons(self.footprint(o, x, y)[[0, 1, 2, 3, 0]]))
        return np.array(centres).reshape(-1, 2), np.array(boxes, dtype=object)

    def expected(self, origin, heading, sensors, target, centre, blockers):
        """Region membership and occlusion test of a target box seen from origin."""
        if not sensors:
            return False
        dx, dy = centre[0] - origin[0], centre[1] - origin[1]
        if _region_distance(dx, dy, heading, sensors) > 1e-9:
            return False
        centres, boxes = blockers
        keep = np.ones(len(boxes), dtype=bool)
        if len(boxes):
            keep &= np.hypot(*(centres - centre).T) > self.cfg["same_object_m"]
            keep &= ~shapely.contains_xy(boxes, *origin)
        geoms = list(boxes[keep])
        if self.buildings is not None:
            geoms.append(self.buildings)
        return (
            visible_fraction(np.asarray(origin), target, geoms) >= self.cfg["visible_fraction_min"]
        )

    def associate(self, claims, observations):
        """Hungarian assignment under the gate.

        Returns per claim (assigned d2 or None, assigned index or None, nearest d2 or None).
        """
        if not observations:
            return [(None, None, None)] * len(claims)
        d2 = np.array(
            [
                [mahalanobis2((c.x, c.y, c.cov), self.predict(o, c.t)) for o in observations]
                for c in claims
            ]
        )
        rows, cols = linear_sum_assignment(np.where(d2 <= self.gate, d2, self.gate * 1e3))
        out = [(None, None, float(d2[i].min())) for i in range(len(claims))]
        for i, j in zip(rows, cols, strict=True):
            if d2[i, j] <= self.gate:
                out[i] = (float(d2[i, j]), int(j), out[i][2])
        return out

    # ------------------------------------------------------------------ scoring
    def score(self, event):
        """Evidence dicts for the objects of one CPM event, in order."""
        h = event.header
        sender, now = h["sender_id"], event.time_ms
        claims = [self.claim_obs(r, h["ref_sigma"]) for r in event.objects]
        if not claims:
            return []
        witnesses = self.witnesses(now, sender)
        blockers = self._blocker_set(now, self.picture(now, sender))
        boxes = [self.footprint(c, c.x, c.y) for c in claims]
        results = [dict(n_vis=0, support=0, contra=0, d2=[]) for _ in claims]
        is_receiver = [False] * len(claims)
        for station, origin, heading, sensors, observations, own in witnesses:
            links = self.associate(claims, observations)
            itself = self.associate(claims, [own])
            for i, (assigned, _, _) in enumerate(links):
                if itself[i][0] is not None:
                    # The claim is the witness itself: neither support nor contradiction.
                    is_receiver[i] |= station == self.receiver
                    continue
                seen = self.expected(
                    origin, heading, sensors, boxes[i], (claims[i].x, claims[i].y), blockers
                )
                if not seen:
                    continue
                res = results[i]
                res["n_vis"] += 1
                if assigned is None:
                    res["contra"] += 1
                else:
                    res["support"] += 1
                    res["d2"].append(assigned)
        cams = self.cam_pool(now, sender)
        cam_links = self.associate(claims, cams)
        me = self.receiver_self()
        my_box = None
        if me is not None:
            my_box = self._polygon(me, now)
        out = []
        for i, claim in enumerate(claims):
            poly = shapely.polygons(boxes[i][[0, 1, 2, 3, 0]])
            area = max(poly.area, 1e-9)
            static = 0.0
            if self.buildings is not None:
                static = poly.intersection(self.buildings).area / area
            mine = 0.0
            if my_box is not None and not is_receiver[i]:
                mine = poly.intersection(my_box).area / area
            assigned, cam_index, _ = cam_links[i]
            conflict = 0
            if cam_index is not None:
                conflict = int(self.cam_conflict(claim, cams[cam_index]))
            res = results[i]
            d2 = res["d2"]
            out.append(
                dict(
                    n_vis=res["n_vis"],
                    support=res["support"],
                    contra=res["contra"],
                    contra_frac=res["contra"] / max(1, res["n_vis"]),
                    min_d2=min(d2) if d2 else None,
                    med_d2=float(np.median(d2)) if d2 else None,
                    cam_d2=assigned,
                    cam_conflict=conflict,
                    overlap_static=static,
                    overlap_receiver=mine,
                )
            )
        return out

    def cam_conflict(self, claim, cam):
        """The CAM station sits at the claimed position but declares another class or velocity."""
        known = ObjectClass.UNKNOWN.value
        if claim.cls != known and cam.cls != known and claim.cls != cam.cls:
            return True
        if claim.vx is None:
            return False
        sigma2 = claim.speed_sigma**2 + cam.speed_sigma**2
        dv2 = ((claim.vx - cam.vx) ** 2 + (claim.vy - cam.vy) ** 2) / sigma2
        return dv2 > self.gate

    # -------------------------------------------------------------------- drops
    def consensus(self, now, exclude):
        """Objects confirmed by at least two independent stations other than ``exclude``."""
        objs = sorted(
            self.picture(now, exclude),
            key=lambda o: (o.src != self.receiver, o.src, o.key),
        )
        clusters = []  # [sources, members, (x, y, cov) of the first member]
        for o in objs:
            est = self.predict(o, now)
            best, best_d2 = None, self.gate
            for cluster in clusters:
                if o.src in cluster[0]:
                    continue
                d2 = mahalanobis2(est, cluster[2])
                if d2 <= best_d2:
                    best, best_d2 = cluster, d2
            if best is None:
                clusters.append([{o.src}, [(o, est)], est])
            else:
                best[0].add(o.src)
                best[1].append((o, est))
        out = []
        for sources, members, _ in clusters:
            if len(sources) >= 2:
                xs = np.array([[e[0], e[1]] for _, e in members])
                lead = members[0][0]
                out.append((lead.key, lead, float(xs[:, 0].mean()), float(xs[:, 1].mean())))
        return out

    def drops(self, event):
        """Drop candidates raised at this CPM of its sender (call after ``ingest``).

        The absence clock starts at the sender's last report near the object, so the report
        memory that tolerates infrequent inclusion does not delay detection.
        """
        sender, now = event.header["sender_id"], event.time_ms
        sensors = self.sensors.get(sender)
        state = self.missing[sender]
        # A replayed or reordered CPM carries a stale reference: use the newest one.
        h = self.last_cpm[sender]
        if not sensors:
            state.clear()
            return []
        origin, heading = (h["ref_x"], h["ref_y"]), h["ref_heading"]
        cam = self.cams.get(sender)
        if cam is not None and now - cam["t_rx_ms"] <= self.cfg["cam_window_ms"]:
            x, y, _ = self.predict(self.cam_obs(cam), now)
            origin, heading = (x, y), cam["heading"]
        window, near = self.cfg["witness_window_ms"], self.cfg["drop_presence_m"]
        mine = [
            (o.t, *self.predict(o, now)[:2])
            for o in self.reports[sender].values()
            if now - o.t <= window
        ]
        blockers = self._blocker_set(now, self.picture(now, sender))
        out, alive = [], set()
        limit = self.cfg["drop_absence_ms"]
        for key, lead, x, y in self.consensus(now, sender):
            if math.hypot(x - origin[0], y - origin[1]) <= near:
                continue  # the sender itself: senders do not report themselves
            seen = [t for t, px, py in mine if math.hypot(px - x, py - y) <= near]
            alive.add(key)
            if seen:
                state[key] = max(seen)
                continue
            target = self.footprint(lead, x, y)
            if not self.expected(origin, heading, sensors, target, (x, y), blockers):
                alive.discard(key)
                continue
            duration = max(0, now - state.setdefault(key, now))
            out.append(
                dict(
                    cand_id=key,
                    x=x,
                    y=y,
                    score=duration / (duration + limit),
                    decision=duration >= limit,
                )
            )
        for key in set(state) - alive:
            del state[key]
        return out
