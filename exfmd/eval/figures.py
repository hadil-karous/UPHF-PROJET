"""Offline report figures. Write identical content in PNG and PDF formats."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.metrics import precision_recall_curve


def write_figures(frames, results, output):
    for name in ("precision_recall", "recall_by_verifiability"):
        fig, ax = plt.subplots(figsize=(6, 4), layout="constrained")
        for method, frame in frames.items():
            if name == "precision_recall":
                valid = frame[frame.label != "ambiguous"]
                if (valid.label == "malicious").any():
                    p, r, _ = precision_recall_curve(valid.label == "malicious", valid.score)
                    ax.step(r, p, where="post", label=method)
            else:
                rows = results[
                    (results.method == method)
                    & (results.axis == "verifiability")
                    & (results.metric == "recall")
                ].sort_values("group")
                ax.plot(rows.group.astype(int), rows.value, marker="o", label=method)
        if name == "precision_recall":
            ax.set(xlabel="Recall", ylabel="Precision", xlim=(0, 1), ylim=(-0.02, 1.02))
        else:
            ax.set(
                xlabel="Independent sources (capped at 2)",
                ylabel="Recall",
                xticks=[0, 1, 2],
                ylim=(-0.02, 1.02),
            )
        if ax.get_legend_handles_labels()[0]:
            ax.legend()
        for ext in ("png", "pdf"):
            fig.savefig(output / f"{name}.{ext}", dpi=150)
        plt.close(fig)
