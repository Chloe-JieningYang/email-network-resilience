"""Backup-path check for the case-study department pairs.

Adds candidate edges, removes the main contact, and counts employee pairs that
still have two internally disjoint paths: python -m src.run_backups
"""

import csv
import random
from pathlib import Path
from statistics import mean, stdev

import matplotlib
import networkx as network

from .data import load_network as loadNetwork

matplotlib.use("Agg")
import matplotlib.pyplot as plot

projectRoot = Path(__file__).resolve().parents[1]
tableDirectory = projectRoot / "results/milestone2-communities/tables"
outputDirectory = projectRoot / "results/milestone2-backups"


def readRows(name):
    with (tableDirectory / name).open() as stream:
        return list(csv.DictReader(stream))


def readEdges(name):
    edges = []
    for row in readRows(name):
        source = int(row["source_employee"])
        target = int(row["target_employee"])
        edges.append((source, target))
    return edges


def buildFlowGraph(graph):
    # Split each employee v into v_in = 2v and v_out = 2v + 1 so that
    # node-disjoint paths become edge-disjoint paths.
    result = network.DiGraph()
    for employee in graph:
        result.add_edge(2 * employee, 2 * employee + 1)
    for source, target in graph.edges:
        result.add_edge(2 * source + 1, 2 * target)
    return result


def countPaths(flowGraph, source, target):
    # Two rounds of augmenting paths (Ford-Fulkerson with unit capacities).
    # Returns 0, 1, or 2; the residual edges are restored before returning.
    start = 2 * source + 1
    end = 2 * target
    try:
        path = network.bidirectional_shortest_path(flowGraph, start, end)
    except network.NetworkXNoPath:
        return 0
    usedEdges = list(zip(path, path[1:]))
    for first, second in usedEdges:
        flowGraph.remove_edge(first, second)
        flowGraph.add_edge(second, first)
    try:
        network.bidirectional_shortest_path(flowGraph, start, end)
        count = 2
    except network.NetworkXNoPath:
        count = 1
    for first, second in usedEdges:
        flowGraph.remove_edge(second, first)
        flowGraph.add_edge(first, second)
    return count


def measure(graph, sources, targets):
    flowGraph = buildFlowGraph(graph)
    reachable = 0
    independent = 0
    for source in sources:
        for target in targets:
            count = countPaths(flowGraph, source, target)
            if count >= 1:
                reachable += 1
            if count == 2:
                independent += 1
    return reachable, independent


def runCase(graph, case, departmentEdges, communityEdges, writer):
    sourceDepartment = int(case["source_department"])
    targetDepartment = int(case["target_department"])
    removed = int(case["removed_employee"])
    sources = []
    targets = []
    for employee, department in graph.nodes(data="department"):
        if employee == removed:
            continue
        if department == sourceDepartment:
            sources.append(employee)
        if department == targetDepartment:
            targets.append(employee)
    budget = 10
    trials = [("Before removal", "", []), ("No additions", "", []),
              ("Department", "", departmentEdges[:budget]),
              ("Community", "", communityEdges[:budget])]
    for seed in range(30):
        edges = random.Random(seed).sample(departmentEdges, budget)
        trials.append(("Random", seed, edges))
    scores = {}
    for strategy, seed, edges in trials:
        modified = graph.copy()
        modified.add_edges_from(edges)
        if strategy != "Before removal":
            modified.remove_node(removed)
        reachable, independent = measure(modified, sources, targets)
        writer.writerow([sourceDepartment, targetDepartment, removed, strategy, seed,
                         len(edges), len(sources) * len(targets), reachable, independent])
        scores.setdefault(strategy, []).append(independent)
    return scores


def main():
    graph = loadNetwork()
    departmentEdges = readEdges("department_candidates.csv")
    communityEdges = readEdges("community_candidates.csv")
    cases = readRows("department_cases.csv")
    outputDirectory.mkdir(parents=True, exist_ok=True)
    figure, axes = plot.subplots(1, len(cases), figsize=(5 * len(cases), 4), squeeze=False)
    with (outputDirectory / "backup_trials.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["sourceDepartment", "targetDepartment", "removedEmployee", "strategy",
                         "seed", "addedEdges", "eligiblePairs", "reachablePairs", "independentPairs"])
        for index, case in enumerate(cases):
            scores = runCase(graph, case, departmentEdges, communityEdges, writer)
            axis = axes[0][index]
            for strategy, counts in scores.items():
                error = 0
                if len(counts) > 1:
                    error = stdev(counts)
                axis.bar(strategy, mean(counts), yerr=error, capsize=3)
            axis.set_title(f"Department {case['source_department']} → {case['target_department']}")
            axis.set_ylabel("Employee pairs with two independent paths")
            axis.tick_params(axis="x", labelrotation=25)
    figure.tight_layout()
    figure.savefig(outputDirectory / "backup_paths.png", dpi=180)
    plot.close(figure)


if __name__ == "__main__":
    main()
