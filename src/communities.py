"""Directed email communities, department case studies, and backup-edge rankings."""

from collections import Counter, defaultdict
from itertools import zip_longest
from math import comb

import networkx as nx

from .analysis import Row

Edge = tuple[int, int]


def _adjusted_rand(labels: list[int], clusters: list[int]) -> float:
    """Chance-adjusted agreement of two partitions from their pair counts."""
    shared = sum(comb(count, 2) for count in Counter(zip(labels, clusters)).values())
    label_pairs = sum(comb(count, 2) for count in Counter(labels).values())
    cluster_pairs = sum(comb(count, 2) for count in Counter(clusters).values())
    total_pairs = comb(len(labels), 2)
    if not total_pairs:
        return 1.0
    expected = label_pairs * cluster_pairs / total_pairs
    denominator = (label_pairs + cluster_pairs) / 2 - expected
    return (shared - expected) / denominator if denominator else 1.0


def detect_communities(graph: nx.DiGraph, seed: int) -> tuple[dict[int, int], Row]:
    """Cluster without department labels and evaluate agreement on active employees."""
    active = graph.subgraph(node for node, degree in graph.degree if degree)
    groups = nx.community.louvain_communities(active, weight=None, seed=seed) if active else []
    groups.sort(key=lambda group: (-len(group), min(group)))
    membership = {node: index for index, group in enumerate(groups) for node in group}
    departments = nx.get_node_attributes(graph, 'department')
    cross_edges = [(u, v) for u, v in active.edges if departments[u] != departments[v]]
    within = sum(membership[u] == membership[v] for u, v in cross_edges)
    return membership, {
        'seed': seed,
        'community_count': len(groups),
        'active_employees': len(active),
        'isolated_employees': len(graph) - len(active),
        'adjusted_rand_index': _adjusted_rand(
            [departments[node] for node in active], [membership[node] for node in active]
        ) if active else '',
        'cross_department_edges': len(cross_edges),
        'cross_department_edges_within_community': within,
        'cross_department_fraction_within_community': within / len(cross_edges) if cross_edges else '',
    }


def analyze_case(graph: nx.DiGraph, source_department: int, target_department: int,
                 removed: int) -> Row:
    """Count direct ties and compare reachability on the same surviving endpoints."""
    departments = nx.get_node_attributes(graph, 'department')
    sources = {node for node, dept in departments.items() if dept == source_department}
    targets = {node for node, dept in departments.items() if dept == target_department}
    surviving_sources = sources - {removed}
    surviving_targets = targets - {removed}
    remaining = graph.subgraph(set(graph) - {removed})
    before = after = 0
    for source in surviving_sources:
        before += len(nx.descendants(graph, source) & surviving_targets)
        after += len(nx.descendants(remaining, source) & surviving_targets)
    return {
        'source_department': source_department,
        'target_department': target_department,
        'removed_employee': removed,
        'direct_edges_before': sum(v in targets for u in sources for v in graph.successors(u)),
        'direct_edges_after': sum(
            v in surviving_targets for u in surviving_sources for v in remaining.successors(u)
        ),
        'eligible_surviving_employee_pairs': len(surviving_sources) * len(surviving_targets),
        'reachable_surviving_employee_pairs_before': before,
        'reachable_surviving_employee_pairs_after': after,
    }


def rank_candidates(graph: nx.DiGraph, dependence: list[Row],
                    membership: dict[int, int]) -> tuple[list[Edge], list[Edge]]:
    """Return two orders of the same pool for the supplied ranked department pairs."""
    departments = nx.get_node_attributes(graph, 'department')
    active_by_department = defaultdict(list)
    for node in membership:
        active_by_department[departments[node]].append(node)
    incoming_internal = Counter()
    outgoing_internal = Counter()
    for source, target in graph.edges:
        if departments[source] == departments[target]:
            incoming_internal[target] += 1
            outgoing_internal[source] += 1

    by_pair = []
    for row in dependence:
        lead = row['top_employee']
        candidates = [
            (source, target)
            for source in active_by_department[row['source_department']] if source != lead
            for target in active_by_department[row['target_department']] if target != lead
            if not graph.has_edge(source, target)
        ]
        # Prefer a sender reachable from colleagues and a receiver that can forward to them.
        candidates.sort(key=lambda edge: (
            -(incoming_internal[edge[0]] + outgoing_internal[edge[1]]), edge
        ))
        by_pair.append(candidates)

    # Visit every department pair before taking another edge from the same pair.
    department_order = [edge for layer in zip_longest(*by_pair) for edge in layer if edge is not None]
    community_order = sorted(department_order, key=lambda edge: membership[edge[0]] == membership[edge[1]])
    return department_order, community_order
