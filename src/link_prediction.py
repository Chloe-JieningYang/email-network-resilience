"""Link prediction scores and focused backup-edge experiments."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import random

import igraph
import networkx as nx
import numpy as np

from .paths import PathIndex, source_profile

Row = dict[str, int | float | str]
Edge = tuple[int, int]


def undirected_adjacency(index: PathIndex, edges: np.ndarray | None = None) -> np.ndarray:
    edges = index.edges if edges is None else edges
    adjacency = np.zeros((index.size, index.size))
    adjacency[edges[:, 0], edges[:, 1]] = 1
    adjacency[edges[:, 1], edges[:, 0]] = 1
    return adjacency


def _safe_inverse(values: np.ndarray) -> np.ndarray:
    result = np.zeros_like(values, dtype=float)
    np.divide(1.0, values, out=result, where=values > 0)
    return result


def netmf_embedding(adjacency: np.ndarray, dimensions: int = 32, window: int = 5,
                    negative: float = 1.0) -> np.ndarray:
    """NetMF closed-form DeepWalk embedding (Qiu et al. 2018).

    Builds vol(G)/(bT) * sum_{r=1..T} P^r D^-1, takes log(max(., 1)) and
    keeps the top `dimensions` singular vectors.
    """
    degree = adjacency.sum(axis=1)
    inverse = _safe_inverse(degree)
    transition = inverse[:, None] * adjacency
    power = np.eye(len(adjacency))
    total = np.zeros_like(adjacency)
    for _ in range(window):
        power = power @ transition
        total += power
    matrix = degree.sum() / (negative * window) * total * inverse[None, :]
    logged = np.log(np.maximum(matrix, 1.0))
    left, singular, _ = np.linalg.svd(logged, hermitian=True)
    order = np.argsort(-singular)[:dimensions]
    return left[:, order] * np.sqrt(singular[order])


def score_matrices(adjacency: np.ndarray, dimensions: int = 32) -> dict[str, np.ndarray]:
    """Return employee x employee similarity matrices for each predictor."""
    degree = adjacency.sum(axis=1)
    common = adjacency @ adjacency
    union = degree[:, None] + degree[None, :] - common
    log_degree = np.log(np.where(degree > 1, degree, np.e))
    embedding = netmf_embedding(adjacency, dimensions)
    return {
        'common_neighbors': common,
        'jaccard': np.divide(common, union, out=np.zeros_like(common), where=union > 0),
        'adamic_adar': (adjacency * _safe_inverse(log_degree)[None, :]) @ adjacency,
        'resource_allocation': (adjacency * _safe_inverse(degree)[None, :]) @ adjacency,
        'preferential_attachment': np.outer(degree, degree),
        'embedding': embedding @ embedding.T,
    }


def _auc(positive: np.ndarray, negative: np.ndarray) -> float:
    """Probability that a held-out link outscores a non-link (ties count half)."""
    scores = np.concatenate([positive, negative])
    order = scores.argsort(kind='mergesort')
    ranks = np.empty(len(scores))
    sorted_scores = scores[order]
    start = 0
    while start < len(scores):
        stop = start
        while stop + 1 < len(scores) and sorted_scores[stop + 1] == sorted_scores[start]:
            stop += 1
        ranks[order[start:stop + 1]] = (start + stop) / 2 + 1
        start = stop + 1
    positive_ranks = ranks[:len(positive)].sum()
    return (positive_ranks - len(positive) * (len(positive) + 1) / 2) / (len(positive) * len(negative))


def link_prediction_auc(index: PathIndex, seeds, holdout: float = 0.1) -> list[Row]:
    """Hide a fraction of undirected links, score them against random non-links."""
    full = undirected_adjacency(index)
    upper = np.argwhere(np.triu(full, 1) > 0)
    absent = np.argwhere(np.triu(1 - full, 1) > 0)
    rows = []
    for seed in seeds:
        rng = np.random.default_rng(seed)
        hidden = rng.permutation(len(upper))[:int(holdout * len(upper))]
        training = np.delete(upper, hidden, axis=0)
        negatives = absent[rng.choice(len(absent), size=len(hidden), replace=False)]
        scores = score_matrices(undirected_adjacency(index, training))
        positives = upper[hidden]
        for method, matrix in scores.items():
            rows.append({
                'seed': seed, 'method': method, 'held_out_links': len(hidden),
                'auc': _auc(matrix[positives[:, 0], positives[:, 1]],
                            matrix[negatives[:, 0], negatives[:, 1]]),
            })
    return rows


class BackupCase:
    """Evaluate added links for one department pair and one departing employee."""

    def __init__(self, graph: nx.DiGraph, source_department: int, target_department: int,
                 removed: int):
        self.index = PathIndex(graph)
        department = self.index.department
        degree = np.array([graph.degree(node) for node in range(self.index.size)])
        active = (degree > 0) & (np.arange(self.index.size) != removed)
        self.sources = np.flatnonzero((department == source_department) & (np.arange(len(department)) != removed))
        self.targets = np.flatnonzero((department == target_department) & (np.arange(len(department)) != removed))
        self.source_department, self.target_department, self.removed = (
            source_department, target_department, removed)
        keep = (self.index.edge_source != removed) & (self.index.edge_target != removed)
        self.base_edges = self.index.edges[keep]
        self.base_graph = igraph.Graph(n=self.index.size, edges=self.base_edges.tolist(), directed=True)
        self.pool = [
            (int(a), int(b)) for a in self.sources if active[a]
            for b in self.targets if active[b] and a != b and not graph.has_edge(a, b)
        ]

    def backup_pairs(self, added: list[Edge] = (), removed: bool = True) -> int:
        """Surviving A x B pairs with two internally disjoint paths."""
        edges = self.base_edges if removed else self.index.edges
        graph = (self.base_graph if removed else self.index.graph).copy()
        if added:
            edges = np.vstack([edges, np.array(added, dtype=np.int64)])
            graph.add_edges(list(added))
        total = 0
        for source in self.sources:
            _, backup, _ = source_profile(graph, int(source), edges[:, 0], edges[:, 1])
            total += int(backup[self.targets].sum())
        return total

    def greedy(self, budget: int, pool: list[Edge], tiebreak: dict[Edge, float]) -> list[Edge]:
        """Add the link with the largest marginal gain, `budget` times."""
        chosen, current = [], self.backup_pairs()
        remaining = list(pool)
        for _ in range(min(budget, len(remaining))):
            gains = [(self.backup_pairs(chosen + [edge]) - current, tiebreak.get(edge, 0.0), edge)
                     for edge in remaining]
            gain, _, best = max(gains, key=lambda item: (item[0], item[1], -item[2][0], -item[2][1]))
            chosen.append(best)
            remaining.remove(best)
            current += gain
        return chosen


def _heuristic_order(graph: nx.DiGraph, pool: list[Edge]) -> list[Edge]:
    """Contact heuristic: sender active inside A, receiver active inside B."""
    departments = nx.get_node_attributes(graph, 'department')
    incoming, outgoing = Counter(), Counter()
    for source, target in graph.edges:
        if departments[source] == departments[target]:
            incoming[target] += 1
            outgoing[source] += 1
    return sorted(pool, key=lambda edge: (-(incoming[edge[0]] + outgoing[edge[1]]), edge))


def run_backup_case(graph: nx.DiGraph, case: tuple[int, int, int], scores: dict[str, np.ndarray],
                    budgets: tuple[int, ...], random_seeds, plausible_pool: int,
                    greedy_pool: int) -> list[Row]:
    """Compare link-addition strategies for one (A, B, departing employee) case."""
    source_department, target_department, removed = case
    study = BackupCase(graph, source_department, target_department, removed)
    before = study.backup_pairs(removed=False)
    after = study.backup_pairs()
    pool = study.pool
    largest = max(budgets)
    adamic = {edge: float(scores['adamic_adar'][edge]) for edge in pool}

    def by_score(name):
        matrix = scores[name]
        return sorted(pool, key=lambda edge: (-matrix[edge], edge))

    orders = {
        'contact heuristic': _heuristic_order(graph, pool),
        'adamic_adar': by_score('adamic_adar'),
        'embedding': by_score('embedding'),
    }
    rng = random.Random(0)
    search = pool if len(pool) <= greedy_pool else rng.sample(pool, greedy_pool)
    orders['greedy (upper reference)'] = study.greedy(largest, search, adamic)
    orders['plausible greedy'] = study.greedy(largest, orders['adamic_adar'][:plausible_pool], adamic)

    rows = []

    def record(strategy, seed, budget, value):
        lost = before - after
        rows.append({
            'source_department': source_department, 'target_department': target_department,
            'removed_employee': removed, 'candidate_pool': len(pool),
            'strategy': strategy, 'seed': seed, 'budget': budget,
            'backup_pairs_before_removal': before, 'backup_pairs_no_additions': after,
            'backup_pairs': value,
            'recovered_share': (value - after) / lost if lost else '',
        })

    for strategy, order in orders.items():
        for budget in budgets:
            record(strategy, '', budget, study.backup_pairs(order[:budget]))
    for seed in random_seeds:
        order = random.Random(seed).sample(pool, min(largest, len(pool)))
        for budget in budgets:
            record('random', seed, budget, study.backup_pairs(order[:budget]))
    return rows


def _run_backup_case_job(argument) -> list[Row]:
    return run_backup_case(*argument)


def run_backup_cases(graph: nx.DiGraph, cases: list[tuple[int, int, int]], budgets: tuple[int, ...],
                     random_seeds, plausible_pool: int = 50, greedy_pool: int = 600,
                     workers: int = 1) -> list[Row]:
    """Run every case, in parallel processes when `workers` > 1."""
    scores = score_matrices(undirected_adjacency(PathIndex(graph)))
    arguments = [(graph, case, scores, budgets, list(random_seeds), plausible_pool, greedy_pool)
                 for case in cases]
    if workers <= 1:
        results = [_run_backup_case_job(argument) for argument in arguments]
    else:
        with ProcessPoolExecutor(workers) as pool:
            results = list(pool.map(_run_backup_case_job, arguments))
    return [row for rows in results for row in rows]
