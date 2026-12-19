import numpy as np
import pytest
from scipy.stats import chi2

from exfmd.detect.temporal import Temporal, measurement


def claim(t=0):
    return dict(
        x=0.0,
        y=0.0,
        vx=None,
        vy=None,
        sigma_x=1.0,
        sigma_y=1.0,
        rho_xy=0.0,
        sigma_vx=None,
        sigma_vy=None,
        receiver_id=1,
        sender_id=2,
        local_object_id=3,
        cls=3,
        t_meas_ms=t,
    )


def test_covariance_and_history():
    model = Temporal()
    row = claim() | dict(sigma_y=2, rho_xy=0.5, vx=5.0, vy=-2.0, sigma_vx=0.2, sigma_vy=0.3)
    z, noise = measurement(row, 0.5)
    assert z.tolist() == [0, 0, 5, -2]
    assert noise[0, 1] == noise[1, 0] == 1.0
    assert np.diag(noise) == pytest.approx([1.25, 4.25, 0.04, 0.09])
    assert model.update(row, 0.5) == (None, None, 0, 0)
    assert model.update(row | dict(x=0.5, y=-0.2, t_meas_ms=100), 0.5) == (0, 1, 0, 1)
    assert model.update(row, 0.5) == (None, None, 0, 1)
    assert model.update(row | dict(sender_id=3), 0.5)[3] == 0
    assert model.update(row | dict(t_meas_ms=2101), 0.5)[3] == 0


def test_independent_two_observation_tracks_stratified_gaussian_noise():
    # Independent constant-position targets. Two positions with sigma=1 give innovation
    # covariance 2I + dt² P_velocity + Q. Stratify the Gaussian radius across 10,000
    # quantiles to exercise the rare 0.001 tail without seed-dependent tail counts.
    rng = np.random.default_rng(2026)
    n = 10_000
    radius = np.sqrt(chi2.ppf((rng.permutation(n) + 0.5) / n, 2))
    angles = rng.uniform(-np.pi, np.pi, n)
    standardized = radius[:, None] * np.column_stack([np.cos(angles), np.sin(angles)])
    model = Temporal(dict(initial_velocity_sigma=0.01))
    row = claim()
    scale = np.sqrt(2 + (0.1 * 0.01) ** 2 + (2.5 * 0.1**2 / 2) ** 2)
    values = []
    for k, (x, y) in enumerate(scale * standardized):
        first = row | dict(local_object_id=k)
        model.update(first, 0.0)
        values.append(model.update(first | dict(t_meas_ms=100, x=x, y=y), 0.0)[:2])
    nis, p = np.array(values).T
    assert np.mean(nis) == pytest.approx(2.0, rel=0.05)
    assert np.mean(p < 0.001) == pytest.approx(0.001, rel=0.20)
    print(f"stratified 2-D updates={n}, mean NIS={nis.mean():.6f}, alarms={(p < 0.001).sum()}")


def test_halving_sigmas_and_repeated_four_dimensional_updates():
    rng = np.random.default_rng(42)
    samples = rng.normal(size=(10001, 4))
    totals = []
    for sigma in (1.0, 0.5):
        model = Temporal(
            dict(
                accel_sigma={
                    c: 0.0 for c in ("unknown", "pedestrian", "cyclist", "car", "truck_bus")
                }
            )
        )
        rows = []
        for i, z in enumerate(samples):
            row = claim(i * 100) | dict(
                x=z[0],
                y=z[1],
                vx=z[2],
                vy=z[3],
                sigma_x=sigma,
                sigma_y=sigma,
                sigma_vx=sigma,
                sigma_vy=sigma,
            )
            nis, p, *_ = model.update(row, 0.0)
            if nis is not None:
                rows.append((nis, p))
        values, probabilities = np.asarray(rows).T
        totals.append(np.mean(values))
        if sigma == 1.0:
            assert np.mean(probabilities < .001) == pytest.approx(.001, rel=.20)
            print(f"4-D IID updates={len(values)}, alarms={(probabilities < 0.001).sum()}")
    assert totals[0] == pytest.approx(4, rel=0.05)
    assert totals[1] / totals[0] == pytest.approx(4)
    print(f"4-D IID observations, mean NIS={totals[0]:.6f}, halved={totals[1]:.6f}")
