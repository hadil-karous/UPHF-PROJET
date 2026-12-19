"""Percentile confidence intervals, resampling complete runs including paired methods."""

import numpy as np


def run_weights(runs, n=1000, seed=2026):
    if n < 1 or runs < 1:
        raise ValueError("Bootstrap requires runs and resamples")
    rng = np.random.default_rng(seed)
    for _ in range(n):
        yield np.bincount(rng.integers(runs, size=runs), minlength=runs)


def interval(values):
    valid = np.asarray(values, dtype=float)
    valid = valid[np.isfinite(valid)]
    if not len(valid):
        return (np.nan, np.nan)
    return tuple(np.quantile(valid, (0.025, 0.975)))


def paired_difference(left, right, statistic, *, n=1000, seed=2026):
    """Both dictionaries map exactly the same run IDs to observations for one method.

    statistic accepts a list of complete run observations, including repeated runs.
    """
    keys = sorted(left)
    if set(keys) != set(right):
        raise ValueError("Paired comparisons require identical runs")

    def difference(weights):
        sample = np.repeat(keys, weights)
        return statistic([left[k] for k in sample]) - statistic([right[k] for k in sample])

    return difference(np.ones(len(keys), dtype=int)), interval(
        [difference(w) for w in run_weights(len(keys), n, seed)]
    )
