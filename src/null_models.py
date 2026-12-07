"""Degree-preserving and department-preserving null models."""

from collections import defaultdict
import random

import igraph
import networkx as nx
import numpy as np

from .paths import PathIndex, pair_matrices, strict_dominator_counts
from .resilience import eligible_pair_count, reachable_pair_count
from .robustness import attack_curve, robustness_index

Row = dict[str, int | float | str]


def _graph_from_edges(graph: nx.DiGraph, edges) -> nx.DiGraph:
    result = nx.DiGraph()
    result.add_nodes_from(graph.nodes(data=True))
    result.add_edges_from(edges)
    return result


def degree_preserving(graph: nx.DiGraph, seed: int, swaps_per_edge: int = 10) -> nx.DiGraph:
    """Directed configuration-model sample via igraph's degree-preserving swaps."""
    random.seed(seed)
    index = PathIndex(graph)
    shuffled = index.graph.copy()
    shuffled.rewire(n=swaps_per_edge * shuffled.ecount(), allowed_edge_types='simple')
    return _graph_from_edges(graph, shuffled.get_edgelist())


def department_preserving(graph: nx.DiGraph, seed: int, swaps_per_edge: int = 10) -> nx.DiGraph:
    """Swap receivers inside the same (sender dept, receiver dept) block."""
    rng = random.Random(seed)
    department = nx.get_node_attributes(graph, 'department')
    edges = list(graph.edges)
    present = set(edges)
    blocks = defaultdict(list)
    for position, (source, target) in enumerate(edges):
        blocks[department[source], department[target]].append(position)
    swappable = [block for block in blocks.values() if len(block) > 1]
    weights = [len(block) for block in swappable]
    for _ in range(swaps_per_edge * len(edges)):
        block = rng.choices(swappable, weights)[0]
        first, second = rng.sample(block, 2)
        (a, b), (c, d) = edges[first], edges[second]
        if a == d or c == b or (a, d) in present or (c, b) in present:
            continue
        present -= {(a, b), (c, d)}
        present |= {(a, d), (c, b)}
        edges[first], edges[second] = (a, d), (c, b)
    return _graph_from_edges(graph, edges)


def network_statistics(graph: nx.DiGraph, model: str, seed: int | str = '') -> Row:
    """Structure, path redundancy and targeted-attack robustness of one network."""
    index = PathIndex(graph)
    undirected = index.graph.as_undirected(mode='collapse')
    membership = index.department.tolist()
    reach, backup = pair_matrices(index)
    cross = index.department[:, None] != index.department[None, :]
    eligible = eligible_pair_count(graph)
    single_points = strict_dominator_counts(index)
    betweenness = np.array(index.graph.betweenness(directed=True))
    order = sorted(range(index.size), key=lambda node: (-betweenness[node], node))
    curve = attack_curve(graph, index, order, [step / 100 for step in range(0, 31, 2)], 'betweenness')
    return {
        'model': model, 'seed': seed,
        'edges': graph.number_of_edges(),
        'reciprocity': index.graph.reciprocity(),
        'average_clustering': undirected.transitivity_avglocal_undirected(mode='zero'),
        'department_modularity': index.graph.modularity(membership, directed=True),
        'cross_department_edge_share': float(cross[index.edge_source, index.edge_target].mean()),
        'cross_reachable_fraction': reachable_pair_count(graph) / eligible,
        'cross_backup_fraction': (backup & cross).sum() / eligible,
        'backup_share_of_reachable': (backup & cross).sum() / max(1, (reach & cross).sum()),
        'single_point_employees': int((single_points > 0).sum()),
        'single_point_pairs': int(single_points.sum()),
        'robustness_betweenness_attack': robustness_index(curve, 'cross_reachable_fraction'),
    }


def compare_null_models(graph: nx.DiGraph, seeds) -> list[Row]:
    """Observed network first, then one row per null model and seed."""
    rows = [network_statistics(graph, 'observed')]
    for seed in seeds:
        rows.append(network_statistics(degree_preserving(graph, seed), 'degree-preserving', seed))
        rows.append(network_statistics(department_preserving(graph, seed), 'department-preserving', seed))
    return rows
