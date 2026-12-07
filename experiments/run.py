"""Fixed training/test split, complete 100n runs, and durable run records."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache
import json
from pathlib import Path
import random
from statistics import median

from CVRP import available_instances, load_instance
from CVRP.lab_algorithms import SOLVERS

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "experiments" / "design.json"
SELECTION_SEED = 20261205
TEST_SEEDS = list(range(202700, 202720))
TRAIN_SEEDS = [202601, 202602, 202603]
STRATA = [(100, 199), (200, 299), (300, 449), (450, 649), (650, 1000)]
PROFILES = {
    "black-2x": {"patience_factor": 2, "perturbation": 3},
    "black-1x": {"patience_factor": 1, "perturbation": 2},
    "black-5x": {"patience_factor": 5, "perturbation": 6},
    "gray-8": {"neighbor_width": 8},
    "gray-16": {"neighbor_width": 16},
    "gray-32": {"neighbor_width": 32},
}


def size(name):
    return int(name.split("-")[1][1:]) - 1


def write_design():
    rng = random.Random(SELECTION_SEED)
    library = available_instances()
    pools = [[name for name in library if lo <= size(name) <= hi] for lo, hi in STRATA]
    samples = [rng.sample(pool, 2) for pool in pools]
    test = sorted((name for group in samples for name in group), key=size)
    training = [rng.choice([name for name in pools[i] if name not in test]) for i in (0, 1, 2)]
    design = {
        "selection_seed": SELECTION_SEED,
        "strata": [dict(min_n=lo, max_n=hi, pool_size=len(pool))
                   for (lo, hi), pool in zip(STRATA, pools)],
        "test": test,
        "training": training,
        "test_seeds": TEST_SEEDS,
        "training_seeds": TRAIN_SEEDS,
        "trace_instance": test[3],
        "trace_seed": TEST_SEEDS[0],
        "training_profiles": PROFILES,
    }
    with DESIGN.open("x", encoding="utf-8") as file:
        json.dump(design, file, indent=2)
        file.write("\n")


@lru_cache(maxsize=3)
def instance_for(name):
    return load_instance(name)


def run_task(job):
    name, label, seed, backend, diagnostic, parameters = job
    solver_name = label.split("-")[0] if label in PROFILES else label
    instance = instance_for(name)
    solver = SOLVERS[solver_name](instance, seed=seed, backend=backend)
    for parameter, value in parameters.items():
        setattr(solver, parameter, value)

    result = solver.solve()
    if result.evaluations != 100 * instance.n or result.best_cost != min(result.history):
        raise AssertionError(f"Budget or best-so-far mismatch for {job}")
    record = dict(instance=name, n=instance.n, algorithm=label, seed=seed,
                  budget=result.budget, evaluations=result.evaluations,
                  q_b=int(result.best_cost), seconds=round(result.elapsed_seconds, 6),
                  best_permutation=result.best_permutation,
                  best_routes=len(instance.routes(result.best_permutation)))
    if solver_name == "qd":
        record["archive_size"] = len(solver.archive)
        if diagnostic:
            record["archive"] = {
                m: {"cost": int(entry.cost), "permutation": entry.permutation}
                for m, entry in sorted(solver.archive.items())
            }
    if diagnostic and solver_name in ("fixed", "adaptive"):
        record["trace"] = solver.trace
    return record


def tasks(design, stage, backend):
    if stage == "pilot":
        runs = ("baseline", "greedy-ea", *design["training_profiles"])
        for name in design["training"]:
            for seed in design["training_seeds"]:
                for label in runs:
                    yield name, label, seed, backend, False, design["training_profiles"].get(label, {})
    else:
        selected = design["selected_profiles"]
        for name in design["test"]:
            for seed in design["test_seeds"]:
                for label in SOLVERS:
                    diagnostic = seed == design["trace_seed"] and (
                        label == "qd" or name == design["trace_instance"]
                    )
                    parameters = PROFILES[selected[label]] if label in selected else {}
                    yield name, label, seed, backend, diagnostic, parameters


def record_key(record):
    return record["instance"], record["algorithm"], record["seed"]


def read_records(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def select_profiles(design, path):
    records = {record_key(row): row["q_b"] for row in read_records(path)}
    selected, summary = {}, {}
    for group, baseline in (("black", "baseline"), ("gray", "greedy-ea")):
        profiles = [label for label in design["training_profiles"]
                    if label.startswith(group + "-")]
        for label in profiles:
            effects = []
            for name in design["training"]:
                differences = []
                for seed in design["training_seeds"]:
                    reference = records[name, baseline, seed]
                    differences.append(100 * (reference - records[name, label, seed]) / reference)
                effects.append(median(differences))
            summary[label] = median(effects)
        selected[group] = max(profiles, key=summary.__getitem__)
    return selected, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("design", "pilot", "check-profiles", "test"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--backend", choices=("fast", "python", "cpp"), default="fast")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    if args.stage == "design":
        write_design()
        return
    design = json.loads(DESIGN.read_text(encoding="utf-8"))
    if args.stage == "check-profiles":
        selected, summary = select_profiles(design, args.output_dir / "pilot.jsonl")
        if selected != design["selected_profiles"]:
            raise SystemExit(f"Training selected {selected}; expected {design['selected_profiles']}")
        print(json.dumps({"selected_profiles": selected, "training_median_improvement_pct": summary}, indent=2))
        return
    if args.backend == "fast":
        from CVRP import _split_fast  # Require the accelerator for the timed runs.
    path = args.output_dir / f"{args.stage}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    records = read_records(path)
    completed = {record_key(record) for record in records}
    pending = [job for job in tasks(design, args.stage, args.backend) if job[:3] not in completed]
    print(f"{args.stage}: {len(records)} recorded, {len(pending)} to run", flush=True)
    if not pending:
        return
    with path.open("a", encoding="utf-8") as file, ProcessPoolExecutor(args.workers) as pool:
        futures = [pool.submit(run_task, job) for job in pending]
        for index, future in enumerate(as_completed(futures), start=1):
            record = future.result()
            file.write(json.dumps(record, separators=(",", ":")) + "\n")
            file.flush()
            if index % 20 == 0 or index == len(pending):
                print(f"{args.stage}: {index}/{len(pending)}", flush=True)


if __name__ == "__main__":
    main()
