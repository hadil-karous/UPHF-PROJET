"""M2-5 acceptance on the toy scenes. Labels are read here only to check the detector."""

from functools import cache
from pathlib import Path

import pandas as pd
import pytest

from exfmd.contract.io import list_receivers, load_labels, load_receiver_view
from exfmd.contract.schemas import REPORT_KEY
from exfmd.detect.run import run_detector
from exfmd.fixtures import scenes, toy_scene

DATA = Path(__file__).resolve().parents[1] / "fixtures/toy"


@cache
def outputs(scene):
    run = toy_scene.run_id_for(scene)
    result = []
    for receiver in list_receivers(DATA, run):
        view = load_receiver_view(DATA, run, receiver)
        scores, _, drops = run_detector(view, "voting")
        labels = load_labels(DATA, run, receiver)
        headers = view.rx_cpm_messages.to_pandas()[["msg_id", "t_rx_ms", "sender_id"]]
        merged = scores.to_pandas().merge(
            labels["labels"].to_pandas(), on=list(REPORT_KEY), validate="one_to_one"
        )
        drop_labels = labels.get("drop_labels")
        if drop_labels is not None:
            drop_labels = drop_labels.to_pandas().merge(headers, on="msg_id")
        result.append(
            (
                merged,
                drops.to_pandas().merge(headers, on="msg_id", validate="many_to_one"),
                drop_labels,
            )
        )
    return result


@pytest.mark.parametrize("scene", ["stealthy_ghost_witnessed", "naive_ghost"])
def test_witnessed_ghost_is_contradicted(scene):
    checked = 0
    for scores, _, _ in outputs(scene):
        ghost = scores[scores.label == "malicious"]
        if ghost.empty:
            continue
        checked += 1
        assert (ghost.ev_l3_n_vis >= 1).all()
        assert (ghost.ev_l3_contra >= 1).all()
        assert (ghost.ev_l3_support == 0).all()
        assert ghost.decision.all()
        # Real objects reported in the same scene are confirmed by someone.
        assert (scores.loc[scores.label == "genuine", "ev_l3_support"] >= 1).all()
    assert checked == 2


def test_unwitnessed_ghost_has_no_expected_witness():
    checked = 0
    for scores, _, _ in outputs("stealthy_ghost_unwitnessed"):
        ghost = scores[scores.label == "malicious"]
        if ghost.empty:
            continue
        checked += 1
        assert (ghost.ev_l3_n_vis == 0).all() and (ghost.ev_l3_contra == 0).all()
    assert checked == 2


def test_witnessed_drop_is_found_near_the_dropped_car():
    scene = scenes.SCENES["drop_witnessed"]
    checked = 0
    for _, drops, labels in outputs("drop_witnessed"):
        if labels is None or labels.empty:
            continue
        checked += 1
        positive = drops[drops.decision].sort_values("t_rx_ms")
        assert len(positive) and positive.cand_id.nunique() == 1
        first = positive.iloc[0]
        assert scene.start_ms <= first.t_rx_ms <= scene.start_ms + 2000
        truth = labels[labels.t_rx_ms == first.t_rx_ms].iloc[0]
        assert ((first.x - truth.x) ** 2 + (first.y - truth.y) ** 2) ** 0.5 <= 3.0
        # Every positive candidate is raised at a CPM that carries a drop label.
        assert set(positive.msg_id) <= set(labels.msg_id)
    assert checked == 2


@pytest.mark.parametrize("scene", ["clean", "benign_noise"])
def test_no_drops_without_attack(scene):
    for _, drops, _ in outputs(scene):
        assert not drops.decision.any()


def test_clean_scene_has_no_contradiction():
    frames = pd.concat([scores for scores, _, _ in outputs("clean")])
    assert (frames.ev_l3_contra == 0).all() and not frames.decision.any()
    assert (frames.ev_l3_overlap_static == 0).all() and (frames.ev_l3_cam_conflict == 0).all()
