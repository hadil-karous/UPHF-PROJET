"""B1 port of artery-services/cpm/TemporalPlausibility.h for a receiver view.

Offsets have axes parallel to W. Adding each sample's own sender reference before
subtracting yields displacement in the common tangent plane. The C++ path builds
this plane via WGS84/ECEF because it receives different geographic origins.
The 500 m reference-separation guard and both quantisation allowances are retained.
Timing rejections are non-evaluable in A3. They are visible in the evidence and
do not by themselves contribute to the anomaly score.
"""

import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pyarrow as pa

from exfmd.contract.config import load_config
from exfmd.contract.io import ReceiverView
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table


@dataclass(frozen=True)
class A3Policy:
    speed_limit_m_s: float = 70.0
    acceleration_m_s2: float = 3.0
    deceleration_m_s2: float = 4.5
    angular_rate_deg_s: float = 90.0
    excess_speed_m_s: float = 4.0
    maximum_age_ms: int = 5000
    expiration_ms: int = 15000
    velocity_quantisation_m_s: float = math.sqrt(2) * 0.005
    position_quantisation_m: float = 0.05
    direction_floor_m_s: float = 0.2
    origin_limit_m: float = 500.0

    def __post_init__(self):
        if (
            self.maximum_age_ms <= 0
            or self.expiration_ms <= 0
            or any(not math.isfinite(value) or value < 0 for value in vars(self).values())
        ):
            raise ValueError("Invalid A3 policy")


@dataclass(frozen=True)
class Sample:
    local_id: int | None
    t_meas_ms: int
    offset: tuple[float, float] | None
    reference: tuple[float, float] | None
    velocity: tuple[float, float] | None


PHYSICAL = (
    "speed_plausibility",
    "speed_consistency",
    "direction_consistency",
    "position_speed_consistency",
)
CHECKS = (*PHYSICAL, "temporal_order", "distance_plausibility", "kalman_consistency")


@dataclass
class Assessment:
    flags: dict = field(default_factory=lambda: dict.fromkeys(CHECKS))
    margins: dict = field(default_factory=dict)
    action: str = "rejected"
    reason: str = ""
    dt_s: float | None = None
    timing_rejected: bool = False

    def check(self, name, observed, limit):
        self.margins[name] = observed - limit
        self.flags[name] = observed > limit

    @property
    def decision(self):
        return any(self.flags.values())

    def score_fields(self):
        applicable = sum(flag is not None for flag in self.flags.values())
        failed = sum(flag is True for flag in self.flags.values())
        return {
            "score": failed / applicable if applicable else 0.0,
            "decision": self.decision,
            **{f"ev_a3_{name}": flag for name, flag in self.flags.items()},
            **{f"ev_a3_{name}_margin": value for name, value in self.margins.items()},
            "ev_a3_n_applicable": applicable,
            "ev_a3_timing_rejected": self.timing_rejected,
            "ev_a3_dt_s": self.dt_s,
            "ev_a3_history_action": self.action,
            "ev_a3_reason": self.reason,
        }


def _kinematics(prior, sample, dt, policy, result):
    if prior.velocity is None or sample.velocity is None:
        result.reason = "current/previous velocity unavailable"
        return
    before, after = math.hypot(*prior.velocity), math.hypot(*sample.velocity)
    change = after - before
    rate = policy.acceleration_m_s2 if change >= 0 else policy.deceleration_m_s2
    q = policy.velocity_quantisation_m_s
    result.check("speed_consistency", abs(change), rate * dt + 2 * q)
    if min(before, after) > policy.direction_floor_m_s:
        old_angle = math.atan2(prior.velocity[1], prior.velocity[0])
        new_angle = math.atan2(sample.velocity[1], sample.velocity[0])
        turn = abs(math.degrees(math.remainder(new_angle - old_angle, math.tau)))
        slack = math.degrees(math.asin(min(1, q / before)) + math.asin(min(1, q / after)))
        result.check("direction_consistency", turn, policy.angular_rate_deg_s * dt + slack)
    if (
        prior.offset is None
        or sample.offset is None
        or prior.reference is None
        or sample.reference is None
    ):
        return
    if math.dist(prior.reference, sample.reference) > policy.origin_limit_m:
        return
    # Difference the references first to retain precision on large translated maps.
    dx, dy = (
        sample.reference[i] - prior.reference[i] + sample.offset[i] - prior.offset[i]
        for i in (0, 1)
    )
    limit = (max(before, after) + policy.excess_speed_m_s) * dt + policy.position_quantisation_m
    result.check("position_speed_consistency", math.hypot(dx, dy), limit)


class Engine:
    """State for one run. A message commits only after all its reports succeed."""

    def __init__(self, policy: A3Policy | None = None):
        self.policy = policy or A3Policy()
        self.history = {}
        self.observations = {}
        self.receiver_clock = {}

    def evaluate(self, receiver, sender, generation, now, samples):
        if now < 0 or generation < 0 or now < self.receiver_clock.get(receiver, 0):
            raise ValueError("Invalid or regressive receiver clock")
        samples = tuple(samples)
        ids = [s.local_id for s in samples if s.local_id is not None]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate object ID in CPM")
        cutoff = now - self.policy.expiration_ms
        history = {k: v for k, v in self.history.items() if k[0] != receiver or v[1] >= cutoff}
        observations = {
            k: v for k, v in self.observations.items() if k[0] != receiver or v[1] >= cutoff
        }
        results = [
            self._assess((receiver, sender, s.local_id), s, generation, now, history, observations)
            for s in samples
        ]
        if len(history) > 65536 or len(observations) > 131072:
            raise ValueError("A3 cache capacity exceeded")
        self.history, self.observations = history, observations
        self.receiver_clock[receiver] = now
        return results

    def _assess(self, key, sample, generation, now, history, observations):
        result = Assessment()
        for pair in (sample.velocity, sample.reference, sample.offset):
            if pair is not None and not all(math.isfinite(v) for v in pair):
                raise ValueError("Nonfinite A3 sample")
        if sample.velocity is not None:
            result.check(
                "speed_plausibility", math.hypot(*sample.velocity), self.policy.speed_limit_m_s
            )
        time = sample.t_meas_ms
        seen_key = (*key, time)
        if sample.local_id is None:
            result.reason = "object ID absent"
        elif not 0 <= time <= generation <= now:
            result.reason = "future or invalid message/measurement timestamp"
        elif (
            now - time > self.policy.maximum_age_ms or now - generation > self.policy.maximum_age_ms
        ):
            result.reason = "stale measurement/message"
        elif seen_key in observations:
            same = observations[seen_key][0] == sample
            result.reason = "repeated measurement" if same else "conflicting repeated measurement"
        if result.reason:
            result.timing_rejected = sample.local_id is not None
            return result

        observations[seen_key] = (sample, now)
        previous = history.get(key)
        if previous and time <= previous[0].t_meas_ms:
            result.reason = "out_of_order measurement"
            result.timing_rejected = True
            return result
        result.flags["temporal_order"] = False
        interval = time - previous[0].t_meas_ms if previous else None
        if interval is None or interval > self.policy.maximum_age_ms:
            result.reason = "measurement gap expired" if previous else "initialization"
            action = "initialized"
        else:
            result.dt_s = interval / 1000
            _kinematics(previous[0], sample, result.dt_s, self.policy, result)
            action = "updated"
        if not result.decision:
            result.action = action
            history[key] = (sample, now)
        return result


def _score_schema():
    fields = [
        *SCHEMAS["scores"],
        *(pa.field(f"ev_a3_{name}", pa.bool_()) for name in CHECKS),
        *(pa.field(f"ev_a3_{name}_margin", pa.float64()) for name in PHYSICAL),
        pa.field("ev_a3_n_applicable", pa.uint8()),
        pa.field("ev_a3_timing_rejected", pa.bool_()),
        pa.field("ev_a3_dt_s", pa.float64()),
        pa.field("ev_a3_history_action", pa.string()),
        pa.field("ev_a3_reason", pa.string()),
    ]
    return pa.schema(fields)


def run_a3(view: ReceiverView, params: A3Policy | dict | str | Path | None = None) -> pa.Table:
    """Return one contract score per received report in reception order."""
    if isinstance(params, (str, Path)):
        params = load_config(params, A3Policy)
    policy = params if isinstance(params, A3Policy) else A3Policy(**(params or {}))
    engine = Engine(policy)
    bodies = defaultdict(list)
    for obj in view.rx_cpm_objects.to_pylist():
        bodies[obj["receiver_id"], obj["msg_id"]].append(obj)
    rows = []
    messages = sorted(view.rx_cpm_messages.to_pylist(), key=lambda h: h["t_rx_ms"])
    for msg in messages:
        receiver, mid = msg["receiver_id"], msg["msg_id"]
        objects = bodies.pop((receiver, mid), [])
        if len(objects) != msg["n_objects"]:
            raise ValueError(f"Object count mismatch in {mid}")
        ref = (msg["ref_x"], msg["ref_y"])
        samples = [
            Sample(
                o["local_object_id"],
                o["t_meas_ms"],
                (o["dx"], o["dy"]),
                ref,
                (o["vx"], o["vy"]) if o["vx"] is not None and o["vy"] is not None else None,
            )
            for o in objects
        ]
        results = engine.evaluate(
            receiver, msg["sender_id"], msg["t_gen_ms"], msg["t_rx_ms"], samples
        )
        for sample, result in zip(samples, results, strict=True):
            rows.append(
                dict(
                    run_id=msg["run_id"],
                    receiver_id=receiver,
                    msg_id=mid,
                    local_object_id=sample.local_id,
                    method="a3",
                    **result.score_fields(),
                )
            )
    if bodies:
        raise ValueError("Received CPM objects without headers")
    scores = pa.Table.from_pylist(rows, schema=_score_schema())
    errors = validate_table("scores", scores)
    if errors:
        raise ValueError("\n".join(errors))
    return scores
