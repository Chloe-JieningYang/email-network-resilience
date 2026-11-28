import networkx as nx
import pytest


def test_community_detection_uses_edges_and_excludes_isolates():
    from src.communities import detect_communities

    graph = nx.DiGraph([(0, 1), (1, 0), (2, 3), (3, 2)])
    nx.set_node_attributes(graph, {0: 0, 1: 1, 2: 0, 3: 1}, 'department')
    graph.add_node(4, department=0)

    membership, summary = detect_communities(graph, seed=0)

    assert membership == {0: 0, 1: 0, 2: 1, 3: 1}
    assert summary['adjusted_rand_index'] == pytest.approx(-0.5)
    assert summary['cross_department_edges'] == 4
    assert summary['cross_department_edges_within_community'] == 4
    assert summary['isolated_employees'] == 1


def test_case_keeps_surviving_endpoints_fixed_and_follows_directed_paths():
    from src.communities import analyze_case

    graph = nx.DiGraph([(0, 2), (0, 3), (1, 0), (1, 2), (2, 3)])
    nx.set_node_attributes(graph, {0: 0, 1: 0, 2: 1, 3: 1}, 'department')
    graph.add_node(4, department=0)

    result = analyze_case(graph, 0, 1, 0)

    assert result['eligible_surviving_employee_pairs'] == 4
    assert result['direct_edges_before'] == 3
    assert result['direct_edges_after'] == 1
    assert result['reachable_surviving_employee_pairs_before'] == 2
    assert result['reachable_surviving_employee_pairs_after'] == 2
    assert graph.has_node(0)


def test_candidate_rankings_share_legal_edges_and_stably_promote_community_bridges():
    from src.analysis import department_dependence
    from src.communities import rank_candidates

    graph = nx.DiGraph([(0, 2), (0, 3), (0, 4), (1, 2), (6, 1), (4, 6)])
    nx.set_node_attributes(graph, {0: 0, 1: 0, 6: 0, 2: 1, 3: 1, 4: 1}, 'department')
    graph.add_node(5, department=0)
    membership = {0: 0, 1: 0, 3: 0, 4: 1, 6: 1, 2: 1}

    selected = [row for row in department_dependence(graph) if row['source_department'] == 0]
    department, community = rank_candidates(graph, selected, membership)

    assert department == [(1, 3), (1, 4), (6, 2), (6, 3), (6, 4)]
    assert community == [(1, 4), (6, 3), (1, 3), (6, 2), (6, 4)]
