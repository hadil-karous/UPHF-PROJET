import math

import numpy as np
import pytest
import shapely
from scipy.stats import chi2

from exfmd.contract.io import ReceiverView
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table
from exfmd.detect.evidence import Evidence, Obs, box_coords, mahalanobis2, visible_fraction
from exfmd.detect.run import available_methods, run_detector

from .test_replay_l1 import tiny_view

FRONT = ({"range_m": 30.0, "fov_center_rad": 0.0, "fov_width_rad": math.pi / 2},)


def empty_view(features=()):
    tables = {
        n: SCHEMAS[n].empty_table()
        for n in (
            "rx_cpm_messages",
            "rx_cpm_objects",
            "rx_cams",
            "ego_tracks",
            "ego_sensors",
            "ego_pose",
        )
    }
    return ReceiverView(**tables, static_map={"features": list(features)}, run_meta={})


def building(x0, y0, x1, y1):
    ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
    geometry = {"type": "Polygon", "coordinates": [ring]}
    return {"properties": {"layer": "buildings"}, "geometry": geometry}


def no_blockers():
    return np.zeros((0, 2)), np.array([], dtype=object)


def blockers(*centres, length=4.5, width=1.8):
    boxes = [
        shapely.polygons(box_coords(x, y, 0.0, length, width)[[0, 1, 2, 3, 0]]) for x, y in centres
    ]
    return np.array(centres, dtype=float).reshape(-1, 2), np.array(boxes, dtype=object)


def expected(ev, target_xy, blocking=None, sensors=FRONT):
    target = box_coords(*target_xy, 0.0, 4.5, 1.8)
    return ev.expected((0.0, 0.0), 0.0, sensors, target, target_xy, blocking or no_blockers())


def obs(x, y, sigma=0.1, t=0, vx=None, vy=None):
    return Obs(
        src=9,
        key=f"{x},{y}",
        t=t,
        x=x,
        y=y,
        cov=np.eye(2) * sigma**2,
        vx=vx,
        vy=vy,
        speed_sigma=None if vx is None else 0.1,
        cls=3,
    )


def test_visibility_follows_declared_region():
    ev = Evidence(empty_view())
    assert expected(ev, (20.0, 0.0))
    assert not expected(ev, (-20.0, 0.0))  # behind a front sensor
    assert not expected(ev, (40.0, 0.0))  # beyond range
    assert not expected(ev, (5.0, 10.0))  # outside the 90 degree field of view
    assert not expected(ev, (20.0, 0.0), sensors=None)  # undeclared region: not a witness


def test_buildings_occlude_claims():
    ev = Evidence(empty_view([building(8.0, -5.0, 10.0, 5.0)]))
    assert not expected(ev, (20.0, 0.0))
    # A wall covering only one side leaves fewer than half of the rays free.
    ev = Evidence(empty_view([building(8.0, -5.0, 10.0, 0.2)]))
    assert not expected(ev, (20.0, 0.0))
    ev = Evidence(empty_view([building(8.0, 3.0, 10.0, 5.0)]))
    assert expected(ev, (20.0, 0.0))


def test_other_objects_occlude_but_not_the_claim_or_the_witness():
    ev = Evidence(empty_view())
    assert not expected(ev, (20.0, 0.0), blockers((10.0, 0.0)))
    assert expected(ev, (20.0, 0.0), blockers((10.0, 6.0)))
    # A report of the claimed object itself and the witness's own box are not occluders.
    assert expected(ev, (20.0, 0.0), blockers((20.3, 0.0), (0.0, 0.0)))


def test_visible_fraction_counts_free_rays():
    target = box_coords(10.0, 0.0, 0.0, 2.0, 2.0)
    assert visible_fraction(np.zeros(2), target, []) == 1.0
    # The wall stops the three rays aimed at the y = +1 edge of the box.
    wall = shapely.box(5.0, 0.4, 6.0, 5.0)
    assert visible_fraction(np.zeros(2), target, [wall]) == pytest.approx(6 / 9)


def test_mahalanobis_and_gate():
    a = (0.0, 0.0, np.diag([1.0, 4.0]))
    b = (1.0, 2.0, np.diag([1.0, 4.0]))
    assert mahalanobis2(a, b) == pytest.approx(1 / 2 + 4 / 8)
    ev = Evidence(empty_view())
    assert ev.gate == pytest.approx(chi2.ppf(0.99, 2))


def test_association_gates_and_assigns_one_to_one():
    ev = Evidence(empty_view())
    claims = [obs(0.0, 0.0), obs(0.25, 0.0)]
    # One witness object between both claims: only one claim can be supported.
    links = ev.associate(claims, [obs(0.2, 0.0)])
    assert sum(d2 is not None for d2, _, _ in links) == 1
    assert links[1][1] == 0 and links[0][0] is None and links[0][2] > 0
    far = ev.associate(claims, [obs(5.0, 0.0)])
    assert all(d2 is None and nearest > ev.gate for d2, _, nearest in far)
    assert ev.associate(claims, []) == [(None, None, None)] * 2


def test_prediction_moves_witnesses_to_claim_time():
    ev = Evidence(empty_view())
    moving = obs(0.0, 0.0, t=0, vx=10.0, vy=0.0)
    ((assigned, _, _),) = ev.associate([obs(5.0, 0.0, t=500)], [moving])
    assert assigned is not None and assigned < 1
    unknown = obs(0.0, 0.0, t=0)
    x, y, cov = ev.predict(unknown, 1000)
    assert (x, y) == (0.0, 0.0) and cov[0, 0] == pytest.approx(0.01 + 15.0**2)


def test_voting_returns_valid_outputs():
    assert "voting" in available_methods()
    scores, trust, drops = run_detector(tiny_view(), "voting")
    assert len(scores) == 3 and not validate_table("scores", scores)
    assert not validate_table("trust", trust) and not validate_table("drop_scores", drops)
    # No witness at all: L3 stays neutral and the decision comes from L1 alone.
    assert scores["ev_l3_n_vis"].to_pylist() == [0, 0, 0]
    assert scores["decision"].to_pylist() == [False, False, True]
    assert set(scores["method"].to_pylist()) == {"voting"}


def test_invalid_configuration_is_rejected():
    with pytest.raises(ValueError):
        Evidence(empty_view(), {"gate_probability": 1.5})
