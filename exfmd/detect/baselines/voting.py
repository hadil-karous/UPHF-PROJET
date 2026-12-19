"""B3 voting baseline: L1 plausibility, L2 temporal consistency and L3 witness evidence.

decision = L1 violation
        OR L2 p < alpha OR CUSUM > h
        OR (contra >= 1 AND support == 0 AND n_vis >= 1)
        OR claimed box overlaps a building or the receiver by >= overlap_min
        OR the claim covers a CAM station's box without matching its CAM.

score = clip(max_k weight_k * component_k, 0, 1). Each component equals 0.5 at its own
decision boundary:
  l1      = expit(max L1 margin)                          (the plaus score)
  l2      = s / (1 + s), s = max(cusum / h, log10 p / log10 alpha)
  l3      = contra / (contra + support + 1)
  overlap = o / (o + overlap_min), o = max(overlap_static, overlap_receiver),
            and 1.0 when cam_conflict >= 1.
The L3 component ranks claims; its decision follows the stricter rule above.
"""

import math

import pyarrow as pa

from exfmd.contract.schemas import SCHEMAS

from ..evidence import Evidence
from ..plausibility import L1_SCHEMA, Plausibility
from ..replay import replay
from ..temporal import Temporal

L2_FIELDS = [
    pa.field("ev_l2_nis", pa.float64()),
    pa.field("ev_l2_nis_logp", pa.float64()),
    pa.field("ev_l2_cusum", pa.float64()),
    pa.field("ev_l2_n_updates", pa.int64()),
]
L3_FIELDS = [
    pa.field("ev_l3_" + name, dtype)
    for name, dtype in (
        ("n_vis", pa.int64()),
        ("support", pa.int64()),
        ("contra", pa.int64()),
        ("contra_frac", pa.float64()),
        ("min_d2", pa.float64()),
        ("med_d2", pa.float64()),
        ("cam_d2", pa.float64()),
        ("cam_conflict", pa.int64()),
        ("overlap_static", pa.float64()),
        ("overlap_receiver", pa.float64()),
    )
]
VOTING_SCHEMA = pa.schema([*L1_SCHEMA, *L2_FIELDS, *L3_FIELDS])


def run_voting(view, params=None):
    """Return (scores, trust, drop_scores) for one receiver view."""
    plaus = Plausibility(view, params)
    temporal = Temporal(params)
    evidence = Evidence(view, params)
    cfg = evidence.cfg
    weights = cfg["voting_weights"]
    rows, drops = [], []
    for event in replay(view):
        evidence.observe(event)
        if event.kind != "cpm":
            continue
        l3 = evidence.score(event)
        for claim, ev in zip(event.objects, l3, strict=True):
            l1 = plaus.evaluate(event, claim)
            nis, p, g, updates = temporal.update(claim, event.header["ref_sigma"])
            logp = None if p is None else math.log10(max(p, 1e-300))
            severity = max(
                g / temporal.h, 0.0 if logp is None else logp / math.log10(temporal.alpha)
            )
            overlap = max(ev["overlap_static"], ev["overlap_receiver"])
            components = dict(
                l1=l1["score"],
                l2=severity / (1 + severity),
                l3=ev["contra"] / (ev["contra"] + ev["support"] + 1),
                overlap=1.0 if ev["cam_conflict"] else overlap / (overlap + cfg["overlap_min"]),
            )
            decision = (
                l1["decision"]
                or (p is not None and p < temporal.alpha)
                or g > temporal.h
                or (ev["contra"] >= 1 and ev["support"] == 0 and ev["n_vis"] >= 1)
                or overlap >= cfg["overlap_min"]
                or ev["cam_conflict"] >= 1
            )
            score = max(weights[k] * v for k, v in components.items())
            rows.append(
                l1
                | dict(
                    method="voting",
                    score=min(1.0, max(0.0, float(score))),
                    decision=bool(decision),
                    ev_l2_nis=nis,
                    ev_l2_nis_logp=logp,
                    ev_l2_cusum=g,
                    ev_l2_n_updates=updates,
                )
                | {"ev_l3_" + k: v for k, v in ev.items()}
            )
        evidence.ingest(event)
        h = event.header
        for cand in evidence.drops(event):
            drops.append(
                dict(
                    run_id=h["run_id"],
                    receiver_id=h["receiver_id"],
                    msg_id=h["msg_id"],
                    method="voting",
                    **cand,
                )
            )
    scores = pa.Table.from_pylist(rows, schema=VOTING_SCHEMA)
    drop_table = pa.Table.from_pylist(drops, schema=SCHEMAS["drop_scores"])
    return scores, SCHEMAS["trust"].empty_table(), drop_table
