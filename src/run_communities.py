"""Export community analysis and two ranked backup-edge lists."""

import argparse
import csv
from importlib.metadata import version
import json
from pathlib import Path

from .analysis import department_dependence
from .communities import analyze_case, detect_communities, rank_candidates
from .data import RAW_DIR, load_network
from .run_analysis import ROOT, _provenance

EDGE_FIELDS = ('source_employee', 'target_employee')
CASE_FIELDS = ('source_department', 'target_department', 'removed_employee',
               'direct_edges_before', 'direct_edges_after', 'eligible_surviving_employee_pairs',
               'reachable_surviving_employee_pairs_before', 'reachable_surviving_employee_pairs_after')


def _write_csv(path, fields, rows):
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(fields)
        writer.writerows(rows)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--edges', type=Path, default=RAW_DIR / 'email-Eu-core.txt')
    parser.add_argument('--labels', type=Path, default=RAW_DIR / 'email-Eu-core-department-labels.txt')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'results' / 'milestone2-communities')
    parser.add_argument('--seeds', type=int, nargs='+', default=list(range(5)))
    parser.add_argument('--min-edges', type=int, default=5)
    parser.add_argument('--candidate-pairs', type=int, default=10)
    parser.add_argument('--cases', type=int, default=2)
    args = parser.parse_args(argv)
    if any(seed < 0 for seed in args.seeds) or len(set(args.seeds)) != len(args.seeds):
        parser.error('--seeds must be distinct nonnegative integers')
    if min(args.min_edges, args.candidate_pairs, args.cases) < 1:
        parser.error('--min-edges, --candidate-pairs and --cases must be positive integers')

    graph = load_network(args.edges, args.labels)
    membership, reference_summary = detect_communities(graph, args.seeds[0])
    summaries = [reference_summary]
    for seed in args.seeds[1:]:
        _, summary = detect_communities(graph, seed)
        summaries.append(summary)
    selected = [row for row in department_dependence(graph) if row['edge_count'] >= args.min_edges]
    department, community = rank_candidates(graph, selected[:args.candidate_pairs], membership)
    cases = [
        analyze_case(graph, row['source_department'], row['target_department'], row['top_employee'])
        for row in selected[:args.cases]
    ]

    tables = args.output_dir / 'tables'
    tables.mkdir(parents=True, exist_ok=True)
    _write_csv(tables / 'community_runs.csv', reference_summary, (row.values() for row in summaries))
    _write_csv(tables / 'community_membership.csv', ('employee', 'department', 'community'), (
        (node, graph.nodes[node]['department'], membership[node]) for node in sorted(membership)
    ))
    _write_csv(tables / 'department_cases.csv', CASE_FIELDS, (
        (row[field] for field in CASE_FIELDS) for row in cases
    ))
    _write_csv(tables / 'department_candidates.csv', EDGE_FIELDS, department)
    _write_csv(tables / 'community_candidates.csv', EDGE_FIELDS, community)
    metadata = {
        'inputs': {'edges': _provenance(args.edges), 'labels': _provenance(args.labels)},
        'networkx': version('networkx'),
        'reference_seed': args.seeds[0],
        'seeds': args.seeds,
        'louvain_resolution': 1,
        'min_edges': args.min_edges,
        'candidate_department_pair_limit': args.candidate_pairs,
        'case_limit': args.cases,
        'candidate_pool_size': len(department),
    }
    (args.output_dir / 'community_metadata.json').write_text(
        json.dumps(metadata, indent=2) + '\n', encoding='utf-8'
    )
    from .plots import plot_department_communities
    plot_department_communities(graph, membership, args.output_dir / 'figures')
    print(f'Wrote {len(cases)} department cases and two rankings of {len(department)} candidate edges '
          f'to {args.output_dir.resolve()}')


if __name__ == '__main__':
    main()
