import random

import networkx as nx
import numpy as np


def _random_graph(seed, size=12, edges=30, departments=3):
    rng = random.Random(seed)
    graph = nx.DiGraph()
    for node in range(size):
        graph.add_node(node, department=rng.randrange(departments))
    while graph.number_of_edges() < edges:
        source, target = rng.sample(range(size), 2)
        graph.add_edge(source, target)
    return graph


def test_backup_pairs_match_unit_capacity_flow():
    from src.paths import PathIndex, pair_matrices
    from src.run_backups import buildFlowGraph, countPaths

    for seed in range(25):
        graph = _random_graph(seed)
        reach, backup = pair_matrices(PathIndex(graph))
        flow = buildFlowGraph(graph)
        for source in graph:
            for target in graph:
                if source == target:
                    continue
                paths = countPaths(flow, source, target)
                assert reach[source, target] == (paths >= 1)
                assert backup[source, target] == (paths == 2), (seed, source, target)


def test_direct_edge_alone_is_not_a_backup():
    from src.paths import PathIndex, pair_matrices

    graph = nx.DiGraph([(0, 1), (0, 2), (2, 1)])
    nx.set_node_attributes(graph, 0, 'department')
    reach, backup = pair_matrices(PathIndex(graph))
    assert reach[0, 1] and backup[0, 1]
    graph.remove_edge(2, 1)
    reach, backup = pair_matrices(PathIndex(graph))
    assert reach[0, 1] and not backup[0, 1]


def test_strict_dominator_counts_match_brute_force_removal():
    from src.paths import PathIndex, strict_dominator_counts

    for seed in range(10):
        graph = _random_graph(seed, edges=20)
        counts = strict_dominator_counts(PathIndex(graph))
        departments = nx.get_node_attributes(graph, 'department')
        for employee in graph:
            reduced = graph.copy()
            reduced.remove_node(employee)
            lost = sum(
                1 for source in reduced for target in reduced
                if source != target and departments[source] != departments[target]
                and nx.has_path(graph, source, target) and not nx.has_path(reduced, source, target)
            )
            assert counts[employee] == lost, (seed, employee)


def test_removal_effects_agree_with_dominator_counts():
    from src.paths import PathIndex, removal_effects, strict_dominator_counts

    graph = _random_graph(3, edges=22)
    counts = strict_dominator_counts(PathIndex(graph))
    effects = removal_effects(graph, graph)
    assert [row['reach_lost'] for row in effects] == counts.tolist()
    row = effects[0]
    assert np.all(row['reach_after'] <= row['reach_before'])
    assert np.all(row['backup_after'] <= row['backup_before'])
