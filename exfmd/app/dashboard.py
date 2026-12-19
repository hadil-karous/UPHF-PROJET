"""ExFMD-CP dashboard, increment A (skeleton).

streamlit run exfmd/app/dashboard.py -- --dataset tests/fixtures/toy --outputs outputs

Reads the receiver view and detector outputs from disk only, works offline, and never
passes data into detector functions. Paths may also come from EXFMD_DATASET and
EXFMD_OUTPUTS.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import streamlit as st

from exfmd.app import frames
from exfmd.contract.io import load_receiver_view


def _arguments():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--dataset", default=os.environ.get("EXFMD_DATASET", "tests/fixtures/toy"))
    parser.add_argument("--outputs", default=os.environ.get("EXFMD_OUTPUTS", "outputs"))
    args, _ = parser.parse_known_args(argv)
    return args


@st.cache_data(show_spinner=False)
def _discover(dataset: str, outputs: str):
    return frames.discover_outputs(dataset, outputs)


@st.cache_data(show_spinner=False)
def _receivers(run_dir: str) -> list[int]:
    meta = json.loads((Path(run_dir) / "run.json").read_text(encoding="utf8"))
    return [int(r) for r in meta.get("receivers", [])]


@st.cache_resource(show_spinner=False)
def _view(dataset: str, run_id: str, receiver: int):
    return load_receiver_view(dataset, run_id, receiver)


@st.cache_data(show_spinner=False)
def _objects(dataset: str, run_id: str, receiver: int, run_dir: str):
    view = _view(dataset, run_id, receiver)
    outputs = frames.load_outputs(Path(run_dir), receiver)
    return frames.received_objects(view, outputs["scores"]), len(outputs["drop_scores"])


def main():
    args = _arguments()
    st.set_page_config(page_title="ExFMD-CP dashboard", layout="wide")
    st.title("ExFMD-CP: received objects and detector scores")

    with st.sidebar:
        st.header("Selection")
        dataset = st.text_input("Dataset", args.dataset)
        outputs = st.text_input("Outputs directory", args.outputs)
        if not Path(dataset).is_dir():
            st.error(f"Dataset not found: {dataset}")
            st.stop()
        available = _discover(dataset, outputs)
        if not available:
            st.warning(
                "No detector outputs for this dataset under "
                f"`{outputs}`. Produce them first, for example:\n\n"
                f"`python -m exfmd.detect.run --dataset {dataset} --method voting "
                f"--split <split> --out {outputs}`"
            )
            st.stop()
        runs = sorted({o.run_id for o in available})
        run_id = st.selectbox("Run", runs)
        methods = sorted({o.method for o in available if o.run_id == run_id})
        method = st.selectbox("Method", methods)
        chosen = next(o for o in available if o.run_id == run_id and o.method == method)
        receivers = _receivers(str(chosen.path))
        if not receivers:
            st.error("The output metadata lists no receivers.")
            st.stop()
        receiver = st.selectbox("Receiver (pseudonym)", receivers)
        view = _view(dataset, run_id, receiver)
        t_min, t_max = frames.time_bounds(view)
        t_ms = st.slider("Time (ms)", t_min, t_max, t_min + (t_max - t_min) // 200 * 100, step=100)
        window_ms = st.select_slider(
            "Show reports received in the last (ms)", [100, 300, 500, 1000], 500
        )

    objects, n_drops = _objects(dataset, run_id, receiver, str(chosen.path))
    frame = frames.build_frame(view, objects, t_ms, window_ms)
    title = f"{run_id} · receiver {receiver} · {method} · t = {t_ms} ms"
    st.pyplot(frames.render(frame, title), clear_figure=True)

    flagged = (
        int(frame.objects.decision.fillna(False).astype(bool).sum()) if len(frame.objects) else 0
    )
    left, mid, right = st.columns(3)
    left.metric("Objects shown", len(frame.objects))
    mid.metric("Flagged (decision)", flagged)
    right.metric("Drop candidates in run (this receiver)", n_drops)
    if len(frame.objects):
        st.dataframe(
            frame.objects[
                ["sender_id", "local_object_id", "t_meas_ms", "x", "y", "cls", "score", "decision"]
            ],
            hide_index=True,
        )

    source, digest = frames.dataset_hash(dataset)
    st.caption(
        f"Dataset `{dataset}` · {source} sha256 `{digest}` · "
        f"outputs `{chosen.path.as_posix()}` sha256 `{frames.outputs_hash(chosen.path)}` · "
        f"split `{chosen.split}`"
    )


main()
