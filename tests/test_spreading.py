import networkx as nx
import numpy as np


def test_configuration_outbreak_bounds_and_monotonicity():
    from src.spreading import configuration_outbreak

    degrees = np.array([1, 2, 3, 4, 5, 2, 2, 3], dtype=float)
    assert configuration_outbreak(degrees, 0.0) == 0.0
    low = configuration_outbreak(degrees, 0.2)
    high = configuration_outbreak(degrees, 0.8)
    assert 0 <= low <= high <= 1


def test_department_outbreak_responds_to_bridge_removal():
    from src.spreading import department_outbreaks

    graph = nx.DiGraph([(0, 2), (1, 0), (2, 3), (3, 1)])
    nx.set_node_attributes(graph, {0: 0, 1: 0, 2: 1, 3: 1}, 'department')
    intact = department_outbreaks(graph, 0, 1, [1.0], trials=5, seeds=range(5))[0]
    cut = department_outbreaks(graph, 0, 1, [1.0], trials=5, removed=[0], seeds=range(5))[0]
    assert intact['mean_target_recovered'] == 1.0
    assert cut['mean_target_recovered'] < 1.0
