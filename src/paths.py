"""Path redundancy via dominator trees (Menger-style backups)."""

from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
import math

import igraph
import networkx as nx
import numpy as np


class PathIndex:
    """igraph copy of the email graph plus edge arrays for fast numpy masks.

    Employees must be labeled 0..n-1.
    """

    def __init__(self, graph: nx.DiGraph):
        size = len(graph)
        if set(graph) != set(range(size)):
            raise ValueError('employees must be labeled 0..n-1')
        self.size = size
        self.department = np.array([graph.nodes[node]['department'] for node in range(size)])
        self.department_count = int(self.department.max()) + 1 if size else 0
        edges = np.array(sorted(graph.edges), dtype=np.int64).reshape(-1, 2)
        self.edges = edges
        self.edge_source = edges[:, 0]
        self.edge_target = edges[:, 1]
        self.graph = igraph.Graph(n=size, edges=edges.tolist(), directed=True)

    def without(self, removed: Iterable[int]) -> igraph.Graph:
        removed = set(removed)
        keep = ~(np.isin(self.edge_source, list(removed)) | np.isin(self.edge_target, list(removed)))
        return igraph.Graph(n=self.size, edges=self.edges[keep].tolist(), directed=True)

    def edge_arrays(self, graph: igraph.Graph) -> tuple[np.ndarray, np.ndarray]:
        edges = np.array(graph.get_edgelist(), dtype=np.int64).reshape(-1, 2)
        return edges[:, 0], edges[:, 1]


def _top_branch(dominator: np.ndarray, reach: np.ndarray, source: int) -> np.ndarray:
    """For each node, its ancestor right below `source` in the dominator tree.

    Uses pointer jumping (log n rounds) instead of walking up each node.
    """
    nodes = np.arange(len(dominator))
    top = np.where(reach & (dominator != source), dominator, nodes)
    for _ in range(max(1, math.ceil(math.log2(len(dominator) + 1)) + 1)):
        top = top[top]
    return top


def source_profile(graph: igraph.Graph, source: int, edge_source: np.ndarray,
                   edge_target: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return reachable, two-disjoint-path, and immediate-dominator arrays.

    By Menger, t has two internally disjoint paths from s iff no single node
    other than s dominates t, i.e. idom(t) == s. If s -> t is an edge we also
    need a second route that does not use that edge.
    """
    raw = np.array(graph.dominator(source, mode='out'), dtype=float)
    reach = ~np.isnan(raw)
    reach[source] = False
    dominator = np.where(reach, raw, -1).astype(np.int64)
    dominator[source] = source

    top = _top_branch(dominator, reach, source)
    # Second route exists if some in-neighbor is reachable without going through t.
    valid = reach[edge_source] & (edge_source != source) & (top[edge_source] != edge_target)
    alternative = np.zeros(len(reach), dtype=bool)
    alternative[edge_target[valid]] = True
    direct = np.zeros(len(reach), dtype=bool)
    direct[edge_target[edge_source == source]] = True
    backup = reach & (dominator == source) & (~direct | alternative)
    return reach, backup, dominator


def _depths(dominator: np.ndarray, reach: np.ndarray, source: int) -> np.ndarray:
    """Depth of each reachable node in the dominator tree (pointer jumping)."""
    parent = np.where(reach, dominator, np.arange(len(dominator)))
    parent[source] = source
    depth = reach.astype(np.int64)
    for _ in range(max(1, math.ceil(math.log2(len(dominator) + 1)) + 1)):
        depth = depth + depth[parent]
        parent = parent[parent]
    return depth


def strict_dominator_counts(index: PathIndex, graph: igraph.Graph | None = None,
                            removed: Iterable[int] = (), *, with_sources: bool = False
                            ) -> np.ndarray | tuple[np.ndarray, np.ndarray]:
    """Count cross-department pairs disconnected by each employee v."""
    graph = graph if graph is not None else index.graph
    removed = set(removed)
    counts = np.zeros(index.size, dtype=np.int64)
    sources = np.zeros(index.size, dtype=np.int64)
    edge_source, edge_target = index.edge_arrays(graph)
    for source in range(index.size):
        if source in removed:
            continue
        reach, _, dominator = source_profile(graph, source, edge_source, edge_target)
        weight = (reach & (index.department != index.department[source])).astype(np.int64)
        weight[list(removed)] = 0
        # Sum subtree weights bottom-up: every node in v's dominator subtree
        # is cut off from `source` when v is removed.
        subtree = weight.copy()
        depth = _depths(dominator, reach, source)
        for level in range(int(depth.max()), 0, -1):
            nodes = np.flatnonzero(reach & (depth == level))
            np.add.at(subtree, dominator[nodes], subtree[nodes])
        strict = subtree - weight
        strict[source] = 0
        strict = np.where(reach, strict, 0)
        counts += strict
        sources += strict > 0
    return (counts, sources) if with_sources else counts


def pair_matrices(index: PathIndex, graph: igraph.Graph | None = None
                  ) -> tuple[np.ndarray, np.ndarray]:
    """n x n boolean matrices: reach[s, t] and backup[s, t]."""
    graph = graph if graph is not None else index.graph
    edge_source, edge_target = index.edge_arrays(graph)
    reach = np.zeros((index.size, index.size), dtype=bool)
    backup = np.zeros_like(reach)
    for source in range(index.size):
        reach[source], backup[source], _ = source_profile(graph, source, edge_source, edge_target)
    return reach, backup


def department_totals(index: PathIndex, matrix: np.ndarray, removed: Iterable[int] = ()
                      ) -> np.ndarray:
    """Collapse an employee-pair matrix into department x department counts."""
    keep = np.ones(index.size, dtype=bool)
    keep[list(removed)] = False
    membership = np.eye(index.department_count, dtype=np.int64)[index.department[keep]]
    return membership.T @ matrix[np.ix_(keep, keep)].astype(np.int64) @ membership


# Each worker process builds the index and the baseline matrices once.
_worker_index: PathIndex | None = None
_worker_base: tuple[np.ndarray, np.ndarray] | None = None


def _initialize(graph: nx.DiGraph) -> None:
    global _worker_index, _worker_base
    _worker_index = PathIndex(graph)
    _worker_base = pair_matrices(_worker_index)


def _removal_effect(employee: int) -> dict:
    index, (base_reach, base_backup) = _worker_index, _worker_base
    reach, backup = pair_matrices(index, index.without([employee]))
    removed = [employee]
    cross = index.department[:, None] != index.department[None, :]
    keep = np.ones(index.size, dtype=bool)
    keep[employee] = False
    mask = cross & keep[:, None] & keep[None, :]
    return {
        'employee': employee,
        'reach_lost': int((base_reach & ~reach & mask).sum()),
        'backup_lost': int((base_backup & ~backup & mask).sum()),
        'reach_before': department_totals(index, base_reach, removed),
        'reach_after': department_totals(index, reach, removed),
        'backup_before': department_totals(index, base_backup, removed),
        'backup_after': department_totals(index, backup, removed),
    }


def removal_effects(graph: nx.DiGraph, employees: Iterable[int], workers: int = 1) -> list[dict]:
    employees = list(employees)
    if workers <= 1:
        _initialize(graph)
        return [_removal_effect(employee) for employee in employees]
    with ProcessPoolExecutor(workers, initializer=_initialize, initargs=(graph,)) as pool:
        return list(pool.map(_removal_effect, employees, chunksize=8))
