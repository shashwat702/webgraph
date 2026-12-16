"""Build the conference figures and frontend summary from fixture benchmark JSON."""

import argparse
import csv
import json
from pathlib import Path


METHODS = {
    "B": "Positional rule",
    "C": "Structural checks",
    "D_before": "Semantic gates",
    "D": "Gates + repair",
}
CACHES = {"full": "Full extraction", "text": "Text cache", "context": "Context cache"}


def load_results(directory):
    return {name: json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
            for name in ("drift", "evidence", "policy", "incremental")}


def make_summary(results):
    drift = results["drift"]
    score = drift["groups"]["all"]
    modes = {row["mode"]: row for row in results["evidence"]["modes"]}
    return {
        "scoredSnapshots": drift["corpus"]["scored_snapshots"],
        "drift": [
            {"method": label, **{k: score["metrics"][key][k]
                                 for k in ("gold", "correct", "wrong_edges", "precision", "recall")}}
            for key, label in METHODS.items()
        ],
        "cache": [
            {"method": label, **{k: modes[key][k]
                                 for k in ("extractor_calls", "missing_claims", "missing_evidence")}}
            for key, label in CACHES.items()
        ],
        "incremental": [
            {"workload": row["workload"], "full": row["full"]["profiles_evaluated"],
             "indexed": row["indexed"]["profiles_evaluated"]}
            for row in results["incremental"]["comparisons"]
        ],
    }


def render_figures(results, summary, destination):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 10, "pdf.fonttype": 42, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.axisbelow": True})
    destination.mkdir(parents=True, exist_ok=True)
    green, red, blue, gray = "#256453", "#a23b32", "#2b5f8e", "#d9e1e7"

    def save(fig, name):
        fig.savefig(destination / f"{name}.pdf", bbox_inches="tight", pad_inches=.08)
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.8, 2.5), layout="constrained")
    for i, row in enumerate(summary["drift"]):
        missed = row["gold"] - row["correct"]
        ax.barh(i, row["correct"], color=green, label="Correct gold edge" if i == 0 else None)
        ax.barh(i, missed, left=row["correct"], color=gray, label="Missing gold edge" if i == 0 else None)
        if row["wrong_edges"]:
            ax.barh(i, row["wrong_edges"], left=row["gold"], color=red, hatch="//",
                    label="Wrong emission (additional)" if i == 0 else None)
        ax.text(row["correct"] / 2, i, str(row["correct"]), ha="center", va="center", color="white")
        ax.text(row["correct"] + missed / 2, i, str(missed), ha="center", va="center")
        if row["wrong_edges"]:
            ax.text(row["gold"] + row["wrong_edges"] / 2, i, str(row["wrong_edges"]),
                    ha="center", va="center", color="white")
    ax.axvline(summary["drift"][0]["gold"], color="#44515a", linestyle=":", linewidth=1)
    ax.set(yticks=range(len(METHODS)), yticklabels=METHODS.values(), xlabel="Edge count",
           xlim=(0, 38), xticks=[0, 7, 14, 21, 28, 35])
    ax.invert_yaxis()
    ax.legend(loc="lower center", bbox_to_anchor=(.5, 1.02), ncols=3, frameon=False, fontsize=8)
    save(fig, "drift-outcomes")

    fig, ax = plt.subplots(figsize=(3.75, 2.65), layout="constrained")
    groups = results["drift"]["groups"]
    split = [groups[name]["metrics"]["D"] for name in ("known_revision", "unseen_family")]
    domains = [groups[name]["metrics"]["D"] for name in ("fees", "catalog")]
    for i, row in enumerate(split + domains):
        pct = row["correct"] / row["gold"]
        ax.barh(i, pct, color=blue if i < 2 else green)
        ax.text(pct - .02, i, f'{row["correct"]}/{row["gold"]}', ha="right", va="center", color="white")
    ax.set(yticks=range(4), yticklabels=["Known families", "Unseen families", "Fees", "Catalog"],
           xlim=(0, 1.02), xticks=[0, .25, .5, .75, 1], xticklabels=["0", "25", "50", "75", "100"],
           xlabel="Gold edges recovered (%)")
    ax.invert_yaxis()
    save(fig, "holdout-recovery")

    fig, axes = plt.subplots(1, 2, figsize=(6.8, 2.6), layout="constrained")
    for ax, prefix, ylabel in zip(axes, ("evidence", "policy"), ("Deadline replay", "Policy replay")):
        mode_key = "modes" if prefix == "evidence" else "extraction"
        bench = {row["mode"]: row for row in results[prefix][mode_key]}
        for i, (key, label) in enumerate(CACHES.items()):
            row = bench[key]
            ax.bar(i - .19, row["extractor_calls"], .36, color=blue, label="Calls" if i == 0 else None)
            ax.bar(i + .19, row["missing_claims"], .36, color=red, hatch="//",
                   label="Missing claims" if i == 0 else None)
            ax.text(i - .19, row["extractor_calls"] + .025*max(bench["full"]["extractor_calls"],
                     bench["text"]["missing_claims"]), str(row["extractor_calls"]), ha="center", fontsize=8)
            ax.text(i + .19, row["missing_claims"] + .025*max(bench["full"]["extractor_calls"],
                     bench["text"]["missing_claims"]), str(row["missing_claims"]), ha="center", fontsize=8)
        ax.set(title=ylabel, xticks=range(3), xticklabels=["Full", "Text", "Context"])
        ax.set_ylim(0, ax.get_ylim()[1] * 1.22)
    axes[0].set_ylabel("Count (panel-specific axis)")
    axes[1].legend(loc="upper left", frameon=False, fontsize=8)
    save(fig, "cache-tradeoff")

    rows = [row for row in results["policy"]["budget_comparisons"] if row["workload"] == "shared-impact"]
    fig, ax = plt.subplots(figsize=(3.8, 2.65), layout="constrained")
    for strategy, color, marker, line, label in [
        ("source_order", blue, "s", "--", "Source order and largest cohort"),
        ("adaptive", green, "o", "-", "Adaptive"),
    ]:
        series = [r for r in rows if r["strategy"] == strategy]
        ax.plot([r["budget"] for r in series], [r["finalized_correct"] for r in series],
                color=color, marker=marker, linestyle=line, label=label)
    ax.set(xlabel="Attempt budget", ylabel="Correct finalized cases", xticks=range(5), ylim=(-6, 128))
    ax.grid(axis="y", alpha=.25)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    save(fig, "budget-curve")

    table_dir = destination.parent / "results"
    table_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in summary.items():
        if not isinstance(rows, list):
            continue
        with (table_dir / f"{name}-summary.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="Directory with the four raw benchmark reports")
    parser.add_argument("--dashboard", type=Path)
    parser.add_argument("--figures", type=Path)
    args = parser.parse_args()
    if args.dashboard is None and args.figures is None:
        parser.error("choose --dashboard, --figures, or both")
    results = load_results(args.results)
    summary = make_summary(results)
    if args.dashboard is not None:
        args.dashboard.parent.mkdir(parents=True, exist_ok=True)
        args.dashboard.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if args.figures is not None:
        render_figures(results, summary, args.figures)


if __name__ == "__main__":
    main()
