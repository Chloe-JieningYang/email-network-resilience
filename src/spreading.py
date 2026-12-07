"""SIR bond-percolation spread between departments."""

from collections import deque
import math
import random

import networkx as nx
import numpy as np

from .paths import PathIndex

Row = dict[str, int | float | str]


def _bfs_outbreak(alive_edges: list[tuple[int, int]], seeds: list[int], removed: set[int],
                  size: int) -> np.ndarray:
    """Employees reachable from any seed along the open directed edges."""
    outgoing = [[] for _ in range(size)]
    for source, target in alive_edges:
        if source in removed or target in removed:
            continue
        outgoing[source].append(target)
    reached = np.zeros(size, dtype=bool)
    queue = deque(seed for seed in seeds if seed not in removed)
    for seed in queue:
        reached[seed] = True
    while queue:
        node = queue.popleft()
        for neighbor in outgoing[node]:
            if not reached[neighbor]:
                reached[neighbor] = True
                queue.append(neighbor)
    return reached


def configuration_outbreak(degrees: np.ndarray, transmissibility: float) -> float:
    """Newman SIR final size on a configuration model with the given undirected degrees."""
    if transmissibility <= 0:
        return 0.0
    if transmissibility >= 1:
        return 1.0 if degrees.sum() else 0.0
    mean = degrees.mean()
    if mean == 0:
        return 0.0
    u = 0.5
    for _ in range(80):
        excess = np.mean(degrees * (u ** np.maximum(degrees - 1, 0))) / mean
        next_u = 1 - transmissibility + transmissibility * excess
        if abs(next_u - u) < 1e-12:
            u = next_u
            break
        u = next_u
    return float(1 - np.mean(u ** degrees))


def department_outbreaks(graph: nx.DiGraph, source_department: int, target_department: int,
                         transmissibilities, trials: int, removed: list[int] = (),
                         seeds=range(30)) -> list[Row]:
    """Seed every surviving employee of A; measure the recovered share of B."""
    index = PathIndex(graph)
    sources = [node for node in graph
               if graph.nodes[node]['department'] == source_department and node not in removed]
    targets = [node for node in graph
               if graph.nodes[node]['department'] == target_department and node not in removed]
    undirected = np.array([graph.to_undirected().degree(node) for node in range(index.size)], dtype=float)
    rows = []
    removed_set = set(removed)
    for transmissibility in transmissibilities:
        theory = configuration_outbreak(undirected, transmissibility)
        recovered = []
        for seed in list(seeds)[:trials]:
            rng = random.Random(seed)
            open_edges = [(u, v) for u, v in graph.edges if rng.random() < transmissibility]
            reached = _bfs_outbreak(open_edges, sources, removed_set, index.size)
            recovered.append(reached[targets].mean() if targets else math.nan)
        rows.append({
            'source_department': source_department,
            'target_department': target_department,
            'removed_employees': ' '.join(map(str, removed)),
            'transmissibility': transmissibility,
            'trials': trials,
            'mean_target_recovered': float(np.nanmean(recovered)),
            'std_target_recovered': float(np.nanstd(recovered, ddof=1)) if trials > 1 else 0.0,
            'configuration_model_outbreak': theory,
        })
    return rows


def compare_departures(graph: nx.DiGraph, cases: list[tuple[int, int, int]],
                       transmissibilities, trials: int = 30) -> list[Row]:
    """Run each department pair with and without its main contact removed."""
    rows = []
    for source, target, employee in cases:
        rows.extend(department_outbreaks(graph, source, target, transmissibilities, trials))
        rows.extend(department_outbreaks(
            graph, source, target, transmissibilities, trials, removed=[employee]
        ))
    return rows
