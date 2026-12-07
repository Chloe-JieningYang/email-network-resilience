"""Motter-Lai overload cascades after employee departures.

Load includes endpoint paths so isolates of pure betweenness keep nonzero capacity.
"""

from __future__ import annotations

import random

import igraph
import networkx as nx
import numpy as np

from .paths import PathIndex
from .resilience import eligible_pair_count, reachable_pair_count

Row = dict[str, int | float | str]


def path_load(graph: igraph.Graph) -> np.ndarray:
    """Shortest-path load including endpoint paths for every vertex of `graph`."""
    size = graph.vcount()
    between = np.array(graph.betweenness(directed=True))
    outward = np.array(graph.neighborhood_size(order=size, mode='out')) - 1
    inward = np.array(graph.neighborhood_size(order=size, mode='in')) - 1
    return between + outward + inward


def cascade(index: PathIndex, initial_load: np.ndarray, trigger: list[int],
            tolerance: float) -> tuple[np.ndarray, int]:
    """Return the surviving-employee mask and the number of overload rounds."""
    capacity = (1 + tolerance) * initial_load
    alive = np.ones(index.size, dtype=bool)
    alive[trigger] = False
    rounds = 0
    while True:
        ids = np.flatnonzero(alive)
        load = path_load(index.graph.induced_subgraph(ids.tolist()))
        failed = ids[load > capacity[ids] + 1e-9]
        if not len(failed):
            return alive, rounds
        alive[failed] = False
        rounds += 1


def run_cascades(graph: nx.DiGraph, triggers: dict[str, list[int]], tolerances: list[float],
                 random_seeds, random_size: int = 1) -> list[Row]:
    """Cascade size for named triggers and for random departures of equal size."""
    index = PathIndex(graph)
    initial_load = path_load(index.graph)
    eligible = eligible_pair_count(graph)
    named = [(name, '', members) for name, members in triggers.items()]
    employees = [node for node in graph if graph.degree(node)]
    named += [(f'random ({random_size})', seed, random.Random(seed).sample(employees, random_size))
              for seed in random_seeds]
    rows = []
    for name, seed, members in named:
        for tolerance in tolerances:
            alive, rounds = cascade(index, initial_load, members, tolerance)
            surviving = graph.subgraph(np.flatnonzero(alive).tolist())
            rows.append({
                'trigger': name, 'seed': seed, 'trigger_employees': ' '.join(map(str, members)),
                'tolerance': tolerance, 'rounds': rounds,
                'overload_failures': int(index.size - alive.sum() - len(members)),
                'surviving_fraction': alive.sum() / index.size,
                'cross_reachable_fraction': reachable_pair_count(surviving) / eligible,
            })
    return rows
