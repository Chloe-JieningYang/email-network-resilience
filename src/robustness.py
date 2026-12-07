"""Percolation robustness curves and Molloy-Reed thresholds."""

import math
import random

import igraph
import networkx as nx
import numpy as np

from .paths import PathIndex, pair_matrices
from .resilience import eligible_pair_count, reachable_pair_count

Row = dict[str, int | float | str]


def molloy_reed(graph: nx.DiGraph) -> Row:
    """Degree moments and predicted random-failure thresholds."""
    undirected = graph.to_undirected()
    degrees = np.array([degree for _, degree in undirected.degree], dtype=float)
    inbound = np.array([graph.in_degree(node) for node in graph], dtype=float)
    outbound = np.array([graph.out_degree(node) for node in graph], dtype=float)
    mean, second = degrees.mean(), (degrees ** 2).mean()
    kappa = second / mean
    joint = (inbound * outbound).mean()
    return {
        'mean_degree': mean,
        'mean_squared_degree': second,
        'kappa': kappa,
        'predicted_fc_undirected': 1 - 1 / (kappa - 1) if kappa > 2 else 0.0,
        'mean_out_degree': outbound.mean(),
        'mean_in_out_product': joint,
        'predicted_fc_directed': 1 - outbound.mean() / joint if joint > outbound.mean() else 0.0,
    }


def _largest(graph: igraph.Graph, alive: np.ndarray, mode: str) -> tuple[int, int]:
    """Largest and second-largest component sizes among surviving employees."""
    sub = graph.induced_subgraph(np.flatnonzero(alive).tolist())
    sizes = sorted(sub.connected_components(mode=mode).sizes(), reverse=True) + [0, 0]
    return sizes[0], sizes[1]


def static_orders(graph: nx.DiGraph, index: PathIndex, criticality: np.ndarray) -> dict[str, list[int]]:
    """Removal orders ranked on the intact network; ties go to the smaller ID."""
    departments = nx.get_node_attributes(graph, 'department')
    contacts = {
        node: sum(departments[other] != departments[node]
                  for other in set(graph.predecessors(node)) | set(graph.successors(node)))
        for node in graph
    }
    scores = {
        'degree': {node: graph.degree(node) for node in graph},
        'betweenness': dict(enumerate(index.graph.betweenness(directed=True))),
        'cross_department_contacts': contacts,
        'path_criticality': dict(enumerate(criticality.tolist())),
    }
    return {name: sorted(graph, key=lambda node: (-score[node], node)) for name, score in scores.items()}


def adaptive_betweenness_order(index: PathIndex, step: int) -> list[int]:
    """Remove `step` employees at a time, recomputing betweenness after each batch."""
    alive = np.ones(index.size, dtype=bool)
    order = []
    while alive.any():
        ids = np.flatnonzero(alive)
        scores = np.array(index.graph.induced_subgraph(ids.tolist()).betweenness(directed=True))
        batch = ids[np.lexsort((ids, -scores))][:step]
        order.extend(batch.tolist())
        alive[batch] = False
    return order


def attack_curve(graph: nx.DiGraph, index: PathIndex, order: list[int], fractions: list[float],
                 strategy: str, seed: int | str = '', backup_fractions: tuple[float, ...] = ()) -> list[Row]:
    """Measure S(f) and cross-department reachability for one removal order."""
    original_pairs = eligible_pair_count(graph)
    cross = index.department[:, None] != index.department[None, :]
    rows = []
    for fraction in fractions:
        count = math.floor(fraction * index.size + 1e-9)
        alive = np.ones(index.size, dtype=bool)
        alive[order[:count]] = False
        weak, second = _largest(index.graph, alive, 'weak')
        strong, _ = _largest(index.graph, alive, 'strong')
        surviving = graph.subgraph(np.flatnonzero(alive).tolist())
        row = {
            'strategy': strategy, 'seed': seed, 'removal_fraction': fraction,
            'removed_count': count,
            'largest_weak_fraction': weak / index.size,
            'second_weak_fraction': second / index.size,
            'largest_strong_fraction': strong / index.size,
            'cross_reachable_fraction': reachable_pair_count(surviving) / original_pairs,
            'cross_backup_fraction': '',
        }
        if any(math.isclose(fraction, value) for value in backup_fractions):
            _, backup = pair_matrices(index, index.without(order[:count]))
            keep = alive[:, None] & alive[None, :]
            row['cross_backup_fraction'] = (backup & cross & keep).sum() / original_pairs
        rows.append(row)
    return rows


def robustness_index(rows: list[Row], column: str) -> float:
    """Area under S(f) on the evaluated grid (trapezoid rule over f in [0, max f])."""
    xs = np.array([row['removal_fraction'] for row in rows], dtype=float)
    ys = np.array([row[column] for row in rows], dtype=float)
    return float(np.trapezoid(ys, xs) / (xs[-1] - xs[0])) if len(xs) > 1 else float(ys[0])


def empirical_threshold(rows: list[Row]) -> float:
    """Estimate f_c from the peak of the second-largest weak component."""
    best = max(rows, key=lambda row: (row['second_weak_fraction'], -row['removal_fraction']))
    return best['removal_fraction']


def random_orders(graph: nx.DiGraph, seeds) -> dict[int, list[int]]:
    orders = {}
    for seed in seeds:
        order = sorted(graph)
        random.Random(seed).shuffle(order)
        orders[seed] = order
    return orders
