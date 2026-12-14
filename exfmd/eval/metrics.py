"""Evaluation after the truth wall. All report joins use the contract's full report key."""

import math

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_bipartite_matching

from exfmd.contract.schemas import REPORT_KEY

KEY = list(REPORT_KEY)
AXES = ("attack_type", "variant", "verifiability", "network", "perception_level", "penetration_bin")


def join_reports(scores, labels):
    """Join one method at a time. Omitted or extra reports are evaluation errors."""
    if scores.method.nunique() > 1:
        raise ValueError("Join each method independently")
    joined = scores.merge(labels, on=KEY, how="outer", validate="one_to_one", indicator=True)
    if (joined["_merge"] != "both").any():
        raise ValueError("Score and label report keys differ")
    return joined.drop(columns="_merge")


def validation_threshold(frame, target_fpr=0.01):
    if frame.empty or set(frame.split) != {"validation"}:
        raise ValueError("Threshold selection requires validation rows only")
    neg = frame.loc[frame.label.isin(["genuine", "benign_error"]), "score"]
    if not len(neg):
        raise ValueError("No validation negatives")
    if not 0 <= target_fpr < 1:
        raise ValueError("target_fpr must lie in [0,1)")
    # With >= threshold, choose the lowest cutoff that respects the FPR budget,
    # including ties. Scores strictly above the next disallowed negative may pass.
    ordered = np.sort(neg.to_numpy())[::-1]
    return np.nextafter(ordered[math.floor(target_fpr * len(neg))], np.inf)


def _ratio(a, b):
    return float(a / b) if b else np.nan


class ReportMetrics:
    """Sort predictions once; integer run multiplicities apply to all rows in the run."""

    def __init__(self, rows, run_ids, threshold=None):
        self.k = len(run_ids)
        self.codes = {key: i for i, key in enumerate(run_ids)}
        self.ambiguous = np.bincount(
            rows.loc[rows.label == "ambiguous", "run_id"].map(self.codes).to_numpy(dtype=int),
            minlength=self.k,
        )
        data = rows[rows.label.isin(["malicious", "genuine", "benign_error"])].sort_values(
            "score", ascending=False
        )
        self.run = data.run_id.map(self.codes).to_numpy(dtype=int)
        self.s = data.score.to_numpy(dtype=float)
        self.pos = (data.label == "malicious").to_numpy()
        self.benign = (data.label == "benign_error").to_numpy()
        self.alarm = (
            data.decision.to_numpy(dtype=bool) if threshold is None else self.s >= threshold
        )
        self.ends = np.flatnonzero(np.r_[self.s[:-1] != self.s[1:], True]) if len(data) else []
        self.bins = np.minimum(9, (self.s * 10).astype(int))

    def compute(self, weights):
        w = weights[self.run]
        p, neg = w * self.pos, w * ~self.pos
        P, N = p.sum(), neg.sum()
        tp, fp = p[self.alarm].sum(), neg[self.alarm].sum()
        recall, fpr = _ratio(tp, P), _ratio(fp, N)
        ap = auc = np.nan
        if P:
            cum_p, cum_n = np.cumsum(p)[self.ends], np.cumsum(neg)[self.ends]
            tot = cum_p + cum_n
            prec = np.divide(cum_p, tot, out=np.zeros(len(tot)), where=tot > 0)
            ap = np.sum(np.diff(cum_p, prepend=0) * prec) / P
            if N:
                auc = np.trapezoid(np.r_[0, cum_p / P], np.r_[0, cum_n / N])
        bucket = np.bincount(self.bins, weights=w * (self.s - self.pos), minlength=10)
        g = ~self.pos & ~self.benign
        return dict(
            reports=P + N,
            ambiguous=int(self.ambiguous @ weights),
            malicious=P,
            precision=_ratio(tp, tp + fp),
            recall=recall,
            fpr=fpr,
            fpr_genuine=_ratio(w[g & self.alarm].sum(), w[g].sum()),
            fpr_benign=_ratio(w[self.benign & self.alarm].sum(), w[self.benign].sum()),
            f1=_ratio(2 * tp, 2 * tp + fp + P - tp),
            balanced_accuracy=(recall + 1 - fpr) / 2,
            average_precision=ap,
            roc_auc=auc,
            brier=_ratio(w @ ((self.s - self.pos) ** 2), P + N),
            ece=_ratio(np.abs(bucket).sum(), P + N),
        )


def episode_delays(reports, injections, drops=None):
    """One delay per observed malicious episode/receiver, including missed episodes."""
    keys = ["run_id", "sender_id", "episode_id"]
    attacked = reports.loc[reports.label == "malicious", [*keys, "receiver_id", "t_rx_ms", "alarm"]]
    if drops is not None and len(drops):
        attacked = pd.concat(
            [attacked, drops[[*keys, "receiver_id", "t_rx_ms", "alarm"]]], ignore_index=True
        )
    if attacked.empty:
        return []
    starts = (
        injections.rename(columns={"attacker_station_id": "sender_id"})
        .groupby(keys)
        .t_start_ms.min()
    )
    timed = attacked.join(starts, on=keys)
    if timed.t_start_ms.isna().any():
        raise ValueError("Episode missing from injection log")
    timed["latency"] = (timed.t_rx_ms - timed.t_start_ms).where(
        timed.alarm & (timed.t_rx_ms >= timed.t_start_ms)
    )
    return timed.groupby([*keys, "receiver_id"]).latency.min().tolist()


def station_outcomes(reports, trust, threshold=0.5):
    # The receiver must have observed the sender. Missing trust output is unavailable.
    if trust.empty:
        return [], []
    keys = ["run_id", "receiver_id", "sender_id"]
    starts = reports.loc[reports.label == "malicious"].groupby(keys).t_rx_ms.min().to_dict()
    delays, false_accusations = [], []
    for key, rows in trust.groupby(keys):
        alarms = rows.loc[rows.trust < threshold, "t_ms"]
        if key in starts:
            onset = starts[key]
            delays.append((alarms[alarms >= onset] - onset).min())
        else:
            false_accusations.append(int(not alarms.empty))
    return delays, false_accusations


def match_drops(candidates, labels, headers):
    """Match within sender/receiver/run, each detection and truth at most once.

    Maximize match cardinality via sparse matching over time-gated edges.
    Return matched times (for episode latency) and false-positive/negative counts.
    """
    key = ["run_id", "receiver_id", "msg_id"]
    hdr = headers[[*key, "sender_id", "t_rx_ms"]]

    def timed(frame):
        data = frame.merge(hdr, on=key, how="left", validate="many_to_one")
        if data.t_rx_ms.isna().any():
            raise ValueError("Drop row has no received message")
        return data.reset_index(drop=True)

    pred = timed(candidates[candidates.decision.astype(bool)])
    targets = timed(labels)
    targets["alarm"] = False
    by = ["run_id", "receiver_id", "sender_id"]
    groups = pred.groupby(by)
    count = 0
    for k, truth in targets.groupby(by):
        if k not in groups.groups:
            continue
        det = groups.get_group(k).sort_values("t_rx_ms")
        times = det.t_rx_ms.to_numpy()
        x, y = det.x.to_numpy(), det.y.to_numpy()
        rr, cc = [], []
        for i, row in enumerate(truth.itertuples()):
            lo = times.searchsorted(row.t_rx_ms - 1000, side="left")
            hi = times.searchsorted(row.t_rx_ms + 1000, side="right")
            hits = lo + np.flatnonzero(np.hypot(x[lo:hi] - row.x, y[lo:hi] - row.y) <= 3.0)
            rr.extend([i] * len(hits))
            cc.extend(hits.tolist())
        graph = csr_matrix((np.ones(len(rr)), (rr, cc)), shape=(len(truth), len(det)))
        assigned = maximum_bipartite_matching(graph, perm_type="column")
        valid = assigned >= 0
        idx = truth.index[valid]
        targets.loc[idx, "alarm"] = True
        targets.loc[idx, "t_rx_ms"] = times[assigned[valid]]
        count += int(valid.sum())
    return targets, (count, len(pred) - count, len(targets) - count)
