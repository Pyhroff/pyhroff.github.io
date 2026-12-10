"""Write a figure and source-cluster bootstrap intervals for the held-out test."""

import argparse
import collections
import csv
import json
import random
from pathlib import Path

METHOD_LABELS = {
    "always_accept": "Always accept",
    "numeric": "Number check",
    "overlap": "Word overlap",
    "nli": "DeBERTa verifier",
}
COLORS = {
    "always_accept": "#667085",
    "numeric": "#ad4a1f",
    "overlap": "#17766b",
    "nli": "#324a9d",
}
BOOTSTRAP_SEED = 20261207
BOOTSTRAP_DRAWS = 2000


def quantile(values, p):
    values = sorted(values)
    index = p * (len(values) - 1)
    lo = int(index)
    hi = min(lo + 1, len(values) - 1)
    return values[lo] + (index - lo) * (values[hi] - values[lo])


def intervals(decisions, methods):
    by_source = collections.defaultdict(list)
    for row in decisions:
        by_source[row["source_id"]].append(row)
    sources = []
    for group in by_source.values():
        positive = sum(row["positive"] == "True" for row in group)
        source = [positive, len(group) - positive]
        for method in methods:
            flagged = [row for row in group if row[f"{method}_flag"] == "True"]
            tp = sum(row["positive"] == "True" for row in flagged)
            source.extend((tp, len(flagged) - tp))
        sources.append(source)
    rng = random.Random(BOOTSTRAP_SEED)
    draws = collections.defaultdict(list)
    for _ in range(BOOTSTRAP_DRAWS):
        sample = rng.choices(sources, k=len(sources))
        pos, neg, *values = map(sum, zip(*sample))
        if not pos or not neg:
            continue
        estimates = {}
        for index, method in enumerate(methods):
            recall = values[2 * index] / pos
            fpr = values[2 * index + 1] / neg
            estimates[method] = (recall, fpr)
            draws[(method, "recall")].append(recall)
            draws[(method, "false_positive_rate")].append(fpr)
        if "nli" in estimates:
            for baseline in ("numeric", "overlap"):
                for index, metric in enumerate(("recall", "false_positive_rate")):
                    delta = estimates["nli"][index] - estimates[baseline][index]
                    draws[(f"nli_minus_{baseline}", metric)].append(delta)
    result = {}
    for (name, metric), values in draws.items():
        result.setdefault(name, {})[metric] = [quantile(values, 0.025), quantile(values, 0.975)]
    return {
        "resampling_unit": "source_id", "source_count": len(sources),
        "draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED,
        "thresholds": "fixed at the calibration-selected values",
        "intervals": result,
    }


def plot(performance, curves, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10,
        "axes.titleweight": "bold", "axes.spines.top": False, "axes.spines.right": False,
    })
    methods = list(performance)
    fig, (left, right) = plt.subplots(1, 2, figsize=(12, 4.5), layout="constrained")
    fig.suptitle("Which checks catch unsupported answers?", fontsize=16, fontweight="bold")
    for method in methods:
        panel = curves[method]
        if method != "always_accept":
            left.plot(
                [point["fpr"] for point in panel], [point["recall"] for point in panel],
                color=COLORS[method], alpha=0.73, linewidth=1.8, label=METHOD_LABELS[method],
            )
        metric = performance[method]["test"]
        left.scatter(metric["false_positive_rate"], metric["recall"],
                     color=COLORS[method], s=38, zorder=4, edgecolors="white", linewidths=0.5,
                     label=METHOD_LABELS[method] if method == "always_accept" else None)
    left.axvline(0.10, color="#9b9fa8", linestyle=":", linewidth=1)
    left.set(xlim=(-0.01, 0.45), ylim=(-0.02, 1.00), title="Detection vs false alarms",
             xlabel="Clean answers incorrectly flagged", ylabel="Annotated answers caught")
    left.xaxis.set_major_formatter(PercentFormatter(1))
    left.yaxis.set_major_formatter(PercentFormatter(1))
    left.legend(loc="lower right", fontsize=8, frameon=False)
    left.grid(alpha=0.22)
    categories = range(len(methods))
    for index, method in enumerate(methods):
        row = performance[method]["test"]
        right.barh(index, row["tp"], color=COLORS[method])
        right.barh(index, row["fp"], left=row["tp"], color=COLORS[method], alpha=0.28)
        right.text(row["tp"] + row["fp"] + 2, index, f'{row["tp"]} caught · {row["fp"]} false',
                   va="center", fontsize=8)
    right.set_yticks(list(categories), [METHOD_LABELS[m] for m in methods])
    right.set_xlim(0, max(20, max(v["test"]["tp"] + v["test"]["fp"] for v in performance.values()) * 1.40))
    right.invert_yaxis()
    right.set(xlabel="Flagged answers", title="Review load at the chosen settings")
    right.grid(axis="x", alpha=0.22)
    fig.savefig(output, dpi=170, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    summary = json.loads((args.results / "summary.json").read_text(encoding="utf-8"))
    curves = json.loads((args.results / "curves.json").read_text(encoding="utf-8"))
    with (args.results / "test_decisions.csv").open(encoding="utf-8", newline="") as handle:
        decisions = list(csv.DictReader(handle))
    bounds = intervals(decisions, summary["methods"])
    (args.results / "intervals.json").write_text(json.dumps(bounds, indent=2) + "\n", encoding="utf-8")
    plot(summary["methods"], curves, args.results / "tradeoffs.png")


if __name__ == "__main__":
    main()
