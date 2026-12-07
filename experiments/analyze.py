"""Reproduce the paired sign tests, effect sizes, and report tables."""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from math import ceil, comb
from pathlib import Path
from statistics import median

from CVRP.lab_algorithms import SOLVERS
from experiments.run import DESIGN, ROOT, instance_for, read_records, record_key

PRIMARY = (("black", "baseline"), ("gray", "greedy-ea"))
LABELS = {
    "baseline": "(1+1)",
    "greedy-ea": "Жадный EA",
    "comma": "(1,8)",
    "anneal": "Отжиг",
    "fixed": "Фикс.",
    "adaptive": "Адапт.",
    "eda": "EDA",
    "qd": "QD",
    "black": "Black",
    "gray": "Gray",
}


def relative(reference, candidate):
    return 100 * (reference - candidate) / reference


def sign_test(values, one_sided):
    positive = sum(value > 0 for value in values)
    negative = sum(value < 0 for value in values)
    count = positive + negative
    if one_sided:
        return sum(comb(count, k) for k in range(positive, count + 1)) / 2**count
    tail = sum(comb(count, k) for k in range(min(positive, negative) + 1)) / 2**count
    return min(1.0, 2 * tail)


def median_ci(values, alpha=0.05):
    ordered = sorted(values)
    count = len(ordered)
    rank = max(k for k in range(count // 2 + 1)
               if 2 * sum(comb(count, j) for j in range(k)) / 2**count <= alpha)
    return [ordered[rank - 1], ordered[-rank]] if rank else [None, None]


def holm(rows):
    running_max = 0.0
    for i, row in enumerate(sorted(rows, key=lambda x: x["p"])):
        adjusted = min(1.0, row["p"] * (len(rows) - i))
        running_max = max(running_max, adjusted)
        row["p_holm"] = running_max


def summarize(design, runs):
    seeds, instances = design["test_seeds"], design["test"]
    expected = {(name, label, seed) for name in instances for label in SOLVERS for seed in seeds}
    indexed = {record_key(run): run for run in runs}
    if set(indexed) != expected or len(indexed) != len(runs):
        raise ValueError(f"Expected {len(expected)} unique runs, got {len(runs)}")
    if any(run["evaluations"] != run["budget"] or run["budget"] != 100 * run["n"] for run in runs):
        raise ValueError("A run did not use the full budget")

    grouped = defaultdict(list)
    for run in runs:
        grouped[run["instance"], run["algorithm"]].append(run)
    medians = [{
        "instance": name, "algorithm": label,
        "n": values[0]["n"], "budget": values[0]["budget"],
        "q_median": median(row["q_b"] for row in values),
        "q_min": min(row["q_b"] for row in values),
        "q_max": max(row["q_b"] for row in values),
        "seconds_median": median(row["seconds"] for row in values),
    } for (name, label), values in sorted(grouped.items(), key=lambda item: (
        instances.index(item[0][0]), list(SOLVERS).index(item[0][1])))]

    secondary_pairs = [
        (label, ref) for label in list(SOLVERS)[2:] for ref in list(SOLVERS)[:2]
        if (label, ref) not in PRIMARY
    ] + [("adaptive", "fixed")]
    overall, per_instance = [], []
    for label, ref in (*PRIMARY, *secondary_pairs):
        one_sided = (label, ref) in PRIMARY
        paired = {
            name: [relative(indexed[name, ref, seed]["q_b"], indexed[name, label, seed]["q_b"])
                   for seed in seeds]
            for name in instances
        }
        blocks = [median(paired[name][i] for name in instances) for i in range(len(seeds))]
        instance_effects = [median(paired[name]) for name in instances]
        overall.append({
            "algorithm": label, "reference": ref, "primary": one_sided,
            "effect_pct": median(blocks), "ci_pct": median_ci(blocks),
            "positive_blocks": sum(x > 0 for x in blocks),
            "negative_blocks": sum(x < 0 for x in blocks),
            "positive_instances": sum(x > 0 for x in instance_effects),
            "negative_instances": sum(x < 0 for x in instance_effects),
            "p": sign_test(blocks, one_sided),
        })
        if one_sided:
            for name, effect in zip(instances, instance_effects):
                values = paired[name]
                per_instance.append({
                    "instance": name, "algorithm": label, "reference": ref,
                    "effect_pct": effect, "wins": sum(x > 0 for x in values),
                    "ties": sum(x == 0 for x in values), "losses": sum(x < 0 for x in values),
                    "p": sign_test(values, True),
                })
    holm([row for row in overall if row["primary"]])
    holm([row for row in overall if not row["primary"]])
    holm(per_instance)

    archived = []
    for name in instances:
        qd_runs = grouped[name, "qd"]
        demo = indexed[name, "qd", design["trace_seed"]]
        instance = instance_for(name)
        lower_bound = ceil(sum(instance.node_q) / instance.capacity)
        archive = {int(m): entry["cost"] for m, entry in demo["archive"].items()}
        if len(archive) != demo["archive_size"] or min(archive.values()) != demo["q_b"]:
            raise ValueError(f"Inconsistent QD archive for {name}")
        archived.append({
            "instance": name, "n": demo["n"],
            "demo_best_routes": demo["best_routes"], "demo_best_cost": demo["q_b"],
            "demo_min": min(archive), "demo_max": max(archive), "demo_count": len(archive),
            "span_occupancy_pct": 100 * len(archive) / (max(archive) - min(archive) + 1),
            "lower_bound": lower_bound,
            "bound_occupancy_pct": 100 * len(archive) / (instance.n - lower_bound + 1),
            "median_count": median(row["archive_size"] for row in qd_runs),
            "archive": dict(sorted(archive.items())),
        })
    traces = {
        label: indexed[design["trace_instance"], label, design["trace_seed"]]["trace"]
        for label in ("fixed", "adaptive")
    }
    return {
        "runs": len(runs), "total_evaluations": sum(row["evaluations"] for row in runs),
        "overall": overall, "per_instance": per_instance, "medians": medians,
        "archives": archived, "traces": traces,
    }


def write_table(path, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        output = csv.DictWriter(file, fieldnames=list(rows[0]))
        output.writeheader()
        output.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    design = json.loads(DESIGN.read_text(encoding="utf-8"))
    data = summarize(design, read_records(args.results / "test.jsonl"))
    (args.results / "summary.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    for item in ("overall", "per_instance", "medians"):
        write_table(args.results / f"{item}.csv", data[item])
    write_table(args.results / "qd_archive.csv", [
        {"instance": demo["instance"], "routes": m, "q_b": cost}
        for demo in data["archives"] for m, cost in demo["archive"].items()
    ])
    write_table(args.results / "mutation_trace.csv", [
        {"algorithm": label, "evaluation": evaluation, "theta": theta,
         "current_cost": cost, "best_cost": best}
        for label, trace in data["traces"].items() for evaluation, theta, cost, best in trace
    ])


if __name__ == "__main__":
    main()
