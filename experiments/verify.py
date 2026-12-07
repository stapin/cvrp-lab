"""Check the accelerator and the common budget on representative inputs."""
import json
import random

from CVRP import ProblemInstance, load_instance, make_fitness
from CVRP.lab_algorithms import SOLVERS
from experiments.run import DESIGN


def reference_routes(instance, permutation):
    cost, previous = instance._optimal_split(tuple(permutation))
    routes = []
    end = len(permutation)
    while end:
        start = previous[end]
        routes.append(permutation[start:end])
        end = start
    return cost, list(reversed(routes))


def check_split(instance, permutation):
    reference_cost, routes = reference_routes(instance, permutation)
    assert make_fitness(instance, "fast")(permutation) == reference_cost
    assert instance.routes(permutation) == routes


def main():
    from CVRP import _split_fast

    design = json.loads(DESIGN.read_text(encoding="utf-8"))
    rng = random.Random(42)
    checks = 0
    for name in (*design["training"], *design["test"]):
        instance = load_instance(name)
        for _ in range(20):
            permutation = list(range(instance.n))
            rng.shuffle(permutation)
            check_split(instance, permutation)
            checks += 1

    # All contiguous splits have the same cost, including zero-demand customers.
    tied = ProblemInstance("ties", 2, (0, 0, 1, 1), ((0,) * 4,) * 4, (0,) * 4)
    check_split(tied, [0, 1, 2, 3])
    assert tied.routes([0, 1, 2, 3]) == [[0], [1], [2], [3]]

    fractional = ProblemInstance("fractional", 1.1, (.4, .4), ((0, .9), (.9, 0)), (.6, .7))
    check_split(fractional, [1, 0])

    single = ProblemInstance("single", 1, (1,), ((0,),), (2,))
    instance = load_instance(design["training"][0])
    for name, solver_class in SOLVERS.items():
        for case, budget in ((single, 1), (instance, 80)):
            results = [solver_class(case, budget=budget, seed=12, backend=backend).solve()
                       for backend in ("fast", "python")]
            assert results[0].history == results[1].history, name
            assert results[0].evaluations == budget, name
            assert results[0].best_cost == min(results[0].history), name
    print(f"{checks} random fitness and decoder checks, two edge cases, and 20 solver parity checks passed.")


if __name__ == "__main__":
    main()
