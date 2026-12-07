"""Evolutionary algorithms for the CVRP laboratory."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate
from math import exp, log
from statistics import median

from .baseline import GreedyInitializedEA, OnePlusOneEA
from .greedy import nearest_neighbor_permutation
from .optimization import Optimizer


def random_order(n, rng):
    permutation = list(range(n))
    rng.shuffle(permutation)
    return permutation


def inversion(permutation, rng):
    first, last = sorted((rng.randrange(len(permutation)), rng.randrange(len(permutation))))
    permutation[first:last + 1] = reversed(permutation[first:last + 1])


def mixed_move(permutation, rng):
    """One inversion, block relocation, or swap, using positions only."""
    n = len(permutation)
    operator = rng.randrange(20)
    if operator < 8:
        inversion(permutation, rng)
    elif operator < 17:
        length = rng.choice((1, 1, 1, 2, 2, 3, 5))
        length = min(length, n)
        start = rng.randrange(n - length + 1)
        destination = rng.randrange(n - length + 1)
        block = permutation[start:start + length]
        del permutation[start:start + length]
        permutation[destination:destination] = block
    else:
        first, second = rng.randrange(n), rng.randrange(n)
        permutation[first], permutation[second] = permutation[second], permutation[first]


def mutation(parent, rng, steps=1):
    child = parent.copy()
    for _ in range(steps):
        mixed_move(child, rng)
    return child


class CommaEA(Optimizer):
    """Non-elitist (1, 8)-EA with no survival of the previous parent."""

    offspring = 8

    def _optimize(self, objective, rng):
        parent = random_order(self.instance.n, rng)
        objective.evaluate(parent)
        while objective.remaining:
            winner, winner_cost = None, float("inf")
            for _ in range(min(self.offspring, objective.remaining)):
                child = parent.copy()
                inversion(child, rng)
                cost = objective.evaluate(child)
                if cost < winner_cost:
                    winner, winner_cost = child, cost
            parent = winner


class SimulatedAnnealing(Optimizer):
    calibration = 24
    initial_acceptance = 0.65
    cooling_ratio = 0.002

    def _optimize(self, objective, rng):
        parent = random_order(self.instance.n, rng)
        cost = objective.evaluate(parent)
        increases = []
        for _ in range(min(self.calibration, objective.remaining)):
            candidate = mutation(parent, rng)
            delta = objective.evaluate(candidate) - cost
            if delta > 0:
                increases.append(delta)

        scale = median(increases) if increases else max(1.0, cost / len(parent))
        initial = -scale / log(self.initial_acceptance)
        parent, cost = list(objective.best_permutation), objective.best_cost
        steps = objective.remaining
        for step in range(steps):
            temperature = initial * self.cooling_ratio ** (step / max(1, steps - 1))
            candidate = mutation(parent, rng)
            candidate_cost = objective.evaluate(candidate)
            delta = candidate_cost - cost
            if delta <= 0 or rng.random() < exp(-delta / temperature):
                parent, cost = candidate, candidate_cost


def poisson(mean, rng):
    threshold = exp(-mean)
    product = rng.random()
    count = 0
    while product > threshold:
        product *= rng.random()
        count += 1
    return count


class FixedMutationEA(Optimizer):
    """The shared search loop with a constant shifted-Poisson mutation rate."""

    initial_theta = 1.25

    def update_theta(self, theta, success_rate):
        return theta

    def _optimize(self, objective, rng):
        n = self.instance.n
        theta = self.initial_theta
        parent = random_order(n, rng)
        cost = objective.evaluate(parent)
        self.trace = [(objective.evaluations, theta, cost, objective.best_cost)]
        window = max(40, n // 2)
        successes = trials = 0
        while objective.remaining:
            child = parent.copy()
            for _ in range(1 + poisson(theta, rng)):
                inversion(child, rng)
            child_cost = objective.evaluate(child)
            trials += 1
            successes += child_cost < cost
            if child_cost <= cost:
                parent, cost = child, child_cost
            if trials == window:
                theta = self.update_theta(theta, successes / trials)
                self.trace.append((objective.evaluations, theta, cost, objective.best_cost))
                successes = trials = 0
        if self.trace[-1][0] != objective.evaluations:
            self.trace.append((objective.evaluations, theta, cost, objective.best_cost))


class AdaptiveMutationEA(FixedMutationEA):
    def update_theta(self, theta, success_rate):
        return min(4.0, max(0.10, theta * exp(1.2 * (success_rate - 0.12))))


def edge_model(elite, n):
    """Estimate symmetric adjacency counts from the selected permutations."""
    neighbors = [{} for _ in range(n)]
    for _, permutation in elite:
        for index in range(1, n):
            a, b = permutation[index - 1], permutation[index]
            neighbors[a][b] = neighbors[a].get(b, 0) + 1
            neighbors[b][a] = neighbors[b].get(a, 0) + 1
    # Probability proportional to the squared count, with fallback exploration.
    return [(tuple(row), tuple(accumulate(count * count for count in row.values())))
            for row in neighbors]


def sample_edge_model(model, rng):
    remaining = list(range(len(model)))
    positions = remaining.copy()
    sample = []
    node = rng.choice(remaining)
    while True:
        sample.append(node)
        position = positions[node]
        last = remaining.pop()
        if not remaining:
            return sample
        if position < len(remaining):
            remaining[position] = last
            positions[last] = position
        positions[node] = -1
        choices, weights = model[node]
        node = None
        if choices:
            for _ in range(8):
                candidate = choices[bisect_right(weights, rng.randrange(weights[-1]))]
                if positions[candidate] >= 0:
                    node = candidate
                    break
        if node is None:
            node = rng.choice(remaining)


class EdgeEDA(Optimizer):
    population = 48
    selected = 8
    model_samples = 4

    def _optimize(self, objective, rng):
        n = self.instance.n
        population = []
        for _ in range(min(self.population, objective.remaining)):
            permutation = random_order(n, rng)
            population.append((objective.evaluate(permutation), permutation))
        while objective.remaining:
            elite = sorted(population, key=lambda member: member[0])[:self.selected]
            model = edge_model(elite, n)
            population = elite.copy()
            for index in range(min(self.population - len(elite), objective.remaining)):
                if index < self.model_samples:
                    child = sample_edge_model(model, rng)
                else:
                    _, parent = rng.choice(elite)
                    child = mutation(parent, rng, 1 + (rng.random() < 0.14))
                population.append((objective.evaluate(child), child))


@dataclass(frozen=True)
class ArchiveEntry:
    cost: float
    permutation: tuple[int, ...]


class RouteCountQD(Optimizer):
    """MAP-Elites with the number of decoded routes as the sole descriptor."""

    initial_samples = 12

    def _optimize(self, objective, rng):
        n = self.instance.n
        archive = self.archive = {}
        occupied = []
        for index in range(objective.budget):
            if index < self.initial_samples or rng.random() < 0.006:
                child = random_order(n, rng)
            else:
                cell = rng.choice(occupied)
                if rng.random() < 0.75:
                    other = rng.choice(occupied)
                    if archive[other].cost < archive[cell].cost:
                        cell = other
                parent = list(archive[cell].permutation)
                child = mutation(parent, rng, rng.choice((1, 1, 1, 2, 4)))

            cost = objective.evaluate(child)
            route_count = len(self.instance.routes(child))
            incumbent = archive.get(route_count)
            if incumbent is None:
                occupied.append(route_count)
            if incumbent is None or cost < incumbent.cost:
                archive[route_count] = ArchiveEntry(cost, tuple(child))


def bridge(permutation, rng):
    """Reorder four contiguous blocks without reversing their interiors."""
    if len(permutation) < 4:
        return mutation(permutation, rng, 3)
    a, b, c = sorted(rng.sample(range(1, len(permutation)), 3))
    return permutation[:a] + permutation[c:] + permutation[b:c] + permutation[a:b]


class BlackBoxEA(Optimizer):
    """Elitist mutation and iterated intensification around the run champion."""

    patience_factor = 5
    perturbation = 6

    def _optimize(self, objective, rng):
        n = self.instance.n
        parent = random_order(n, rng)
        cost = objective.evaluate(parent)
        failures = 0
        patience = max(40, self.patience_factor * n)
        while objective.remaining:
            if failures >= patience:
                incumbent = list(objective.best_permutation)
                parent = bridge(incumbent, rng) if rng.random() < 0.22 else incumbent
                parent = mutation(parent, rng, self.perturbation)
                cost = objective.evaluate(parent)
                failures = 0
                continue
            child = mutation(parent, rng, 1 + (rng.random() < 0.07))
            child_cost = objective.evaluate(child)
            failures = 0 if child_cost < cost else failures + 1
            if child_cost <= cost:
                parent, cost = child, child_cost


def nearest_lists(instance, width):
    return [
        sorted((j for j in range(instance.n) if j != i), key=row.__getitem__)[:width]
        for i, row in enumerate(instance.dist)
    ]


def saving_edges(instance, neighbors):
    pairs = {(min(a, b), max(a, b)) for a, row in enumerate(neighbors) for b in row}
    return [(instance.depot_dist[a] + instance.depot_dist[b] - instance.dist[a][b], a, b)
            for a, b in sorted(pairs)]


def savings_order(instance, edges, rng, noise):
    """Randomized Clarke–Wright end merges followed by flattening."""
    n = instance.n
    routes = [[node] for node in range(n)]
    owner = list(range(n))
    loads = list(instance.node_q)
    proposals = sorted(
        ((score * (1 + noise * rng.uniform(-1, 1)), a, b) for score, a, b in edges if score >= 0),
        reverse=True,
    )
    for _, a, b in proposals:
        first, second = owner[a], owner[b]
        if first == second or loads[first] + loads[second] > instance.capacity:
            continue
        start, end = routes[first], routes[second]
        if a not in (start[0], start[-1]) or b not in (end[0], end[-1]):
            continue
        if start[-1] != a:
            start.reverse()
        if end[0] != b:
            end.reverse()
        for node in end:
            owner[node] = first
        start.extend(end)
        end.clear()
        loads[first] += loads[second]
    return [node for route in routes for node in route]


def neighbor_move(parent, positions, neighbors, rng):
    n = len(parent)
    start = rng.randrange(n)
    choices = neighbors[parent[start]]
    if not choices or rng.random() < 0.12:
        return mutation(parent, rng)

    near = positions[rng.choice(choices)]
    child = parent.copy()
    operator = rng.randrange(10)
    if operator < 4:
        # Join the chosen customers by reversing the intervening segment.
        first, last = sorted((start, near))
        if rng.randrange(2):
            first += 1
        else:
            last -= 1
        child[first:last + 1] = reversed(child[first:last + 1])
    elif operator < 9:
        length = min(n - start, rng.choice((1, 1, 1, 2, 3)))
        if start <= near < start + length:
            return mutation(parent, rng)
        block = child[start:start + length]
        del child[start:start + length]
        destination = near - (length if near > start else 0) + rng.randrange(2)
        child[destination:destination] = block
    else:
        child[start], child[near] = child[near], child[start]
    return child


class GrayBoxEA(Optimizer):
    """Savings-seeded evolutionary search with neighbor-guided variation."""

    neighbor_width = 16
    savings_starts = 12
    patience_factor = 3
    perturbation = 3

    def _optimize(self, objective, rng):
        instance = self.instance
        n = instance.n
        neighbors = nearest_lists(instance, self.neighbor_width)
        edges = saving_edges(instance, neighbors)

        objective.evaluate(nearest_neighbor_permutation(instance))
        for index in range(min(self.savings_starts, objective.remaining)):
            noise = 0.0 if index == 0 else rng.uniform(0.04, 0.32)
            objective.evaluate(savings_order(instance, edges, rng, noise))
        parent, cost = list(objective.best_permutation), objective.best_cost
        positions = [0] * n

        def index_parent():
            for i, node in enumerate(parent):
                positions[node] = i

        index_parent()
        failures = 0
        patience = max(40, self.patience_factor * n)
        while objective.remaining:
            if failures >= patience:
                parent = list(objective.best_permutation)
                if rng.random() < 0.30:
                    parent = bridge(parent, rng)
                parent = mutation(parent, rng, self.perturbation)
                cost = objective.evaluate(parent)
                failures = 0
                index_parent()
                continue
            child = neighbor_move(parent, positions, neighbors, rng)
            child_cost = objective.evaluate(child)
            failures = 0 if child_cost < cost else failures + 1
            if child_cost <= cost:
                if child_cost < cost or child != parent:
                    parent, cost = child, child_cost
                    index_parent()


SOLVERS = {
    "baseline": OnePlusOneEA,
    "greedy-ea": GreedyInitializedEA,
    "comma": CommaEA,
    "anneal": SimulatedAnnealing,
    "fixed": FixedMutationEA,
    "adaptive": AdaptiveMutationEA,
    "eda": EdgeEDA,
    "qd": RouteCountQD,
    "black": BlackBoxEA,
    "gray": GrayBoxEA,
}
