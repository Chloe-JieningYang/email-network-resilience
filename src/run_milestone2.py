"""Run Milestone 2 extended experiments into results/milestone2-extended/.

    python -m src.run_milestone2
    python -m src.run_milestone2 --workers 8 --skip cascade
"""

from __future__ import annotations

import argparse
import csv
import json
import pickle
from pathlib import Path

import numpy as np

from .cascade import run_cascades
from .data import load_network
from .link_prediction import link_prediction_auc, run_backup_cases
from .null_models import compare_null_models
from .paths import PathIndex, department_totals, pair_matrices, removal_effects, strict_dominator_counts
from .plots_milestone2 import (
    plot_backup_curves, plot_cascades, plot_criticality, plot_dependence_loss,
    plot_null_models, plot_robustness, plot_spreading,
)
from .robustness import (
    adaptive_betweenness_order, attack_curve, empirical_threshold, molloy_reed,
    random_orders, robustness_index, static_orders,
)
from .spreading import compare_departures
from .analysis import department_dependence, employee_rankings

ROOT = Path(__file__).resolve().parents[1]


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text('', encoding='utf-8')
        return
    fields = list(rows[0])
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fields, lineterminator='\n')
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row[key] for key in fields})


def _as_native(value):
    if isinstance(value, np.generic):
        return value.item()
    return value


def structure(graph, output: Path, effects_cache: Path, workers: int) -> dict:
    index = PathIndex(graph)
    rankings = employee_rankings(graph)
    if effects_cache.exists():
        effects = pickle.loads(effects_cache.read_bytes())
    else:
        effects = removal_effects(graph, range(len(graph)), workers=workers)
        effects_cache.parent.mkdir(parents=True, exist_ok=True)
        effects_cache.write_bytes(pickle.dumps(effects))
    reach_lost = np.array([row['reach_lost'] for row in effects])
    backup_lost = np.array([row['backup_lost'] for row in effects])
    spoof, sources = strict_dominator_counts(index, with_sources=True)
    assert list(spoof) == reach_lost.tolist()

    criticality = []
    for row in rankings:
        node = row['node_id']
        criticality.append({
            **{key: _as_native(row[key]) for key in row},
            'degree': graph.degree(node),
            'reach_lost': int(reach_lost[node]),
            'backup_lost': int(backup_lost[node]),
            'sources_cut': int(sources[node]),
            'reach_rank': int(1 + np.argsort(np.argsort(-reach_lost))[node]),
            'backup_rank': int(1 + np.argsort(np.argsort(-backup_lost))[node]),
        })
    _write_csv(output / 'tables' / 'employee_criticality.csv', criticality)

    reach, backup = pair_matrices(index)
    before_reach = department_totals(index, reach)
    before_backup = department_totals(index, backup)
    dependence = department_dependence(graph)
    pair_rows = []
    for row in dependence:
        source, target = row['source_department'], row['target_department']
        if row['edge_count'] < 5:
            continue
        effect = effects[row['top_employee']]
        rb = int(effect['reach_before'][source, target])
        ra = int(effect['reach_after'][source, target])
        ib = int(effect['backup_before'][source, target])
        ia = int(effect['backup_after'][source, target])
        pair_rows.append({
            'source_department': source, 'target_department': target,
            'edge_count': row['edge_count'], 'top_employee': row['top_employee'],
            'dependence': row['dependence'],
            'eligible_surviving_pairs': int(
                sum(1 for n in graph if graph.nodes[n]['department'] == source and n != row['top_employee'])
                * sum(1 for n in graph if graph.nodes[n]['department'] == target and n != row['top_employee'])
            ),
            'reachable_before': rb, 'reachable_after': ra,
            'backup_before': ib, 'backup_after': ia,
            'reach_loss_fraction': (rb - ra) / rb if rb else '',
            'backup_loss_fraction': (ib - ia) / ib if ib else '',
            'global_reach_before': int(before_reach[source, target]),
            'global_backup_before': int(before_backup[source, target]),
        })
    _write_csv(output / 'tables' / 'department_pair_validation.csv', pair_rows)
    plot_criticality(
        {key: [row[key] for row in criticality] for key in
         ['betweenness', 'cross_department_contacts', 'reach_lost', 'backup_lost']},
        output / 'figures' / 'criticality.png',
    )
    plot_dependence_loss(
        {key: [row[key] for row in pair_rows] for key in ['dependence', 'backup_loss_fraction']},
        output / 'figures' / 'dependence_vs_loss.png',
    )
    return {
        'employees_with_reach_loss': int((reach_lost > 0).sum()),
        'employees_with_backup_loss': int((backup_lost > 0).sum()),
        'pairs_with_backup_loss': sum(1 for row in pair_rows if row['backup_after'] < row['backup_before']),
        'department_pairs_checked': len(pair_rows),
        'top_backup_critical': [row['node_id'] for row in sorted(criticality, key=lambda r: -r['backup_lost'])[:10]],
        'top_reach_critical': [row['node_id'] for row in sorted(criticality, key=lambda r: -r['reach_lost'])[:10]],
    }


def robustness(graph, output: Path, criticality_path: Path) -> dict:
    index = PathIndex(graph)
    criticality = np.zeros(len(graph), dtype=np.int64)
    with criticality_path.open(encoding='utf-8') as stream:
        for row in csv.DictReader(stream):
            criticality[int(row['node_id'])] = int(row['reach_lost'])
    fractions = [step / 100 for step in range(0, 51, 2)]
    orders = static_orders(graph, index, criticality)
    orders['adaptive_betweenness'] = adaptive_betweenness_order(index, step=10)
    rows = []
    for strategy, order in orders.items():
        rows.extend(attack_curve(graph, index, order, fractions, strategy,
                                 backup_fractions=(0.0, 0.02, 0.05, 0.1)))
    for seed, order in random_orders(graph, range(20)).items():
        rows.extend(attack_curve(graph, index, order, fractions, 'random', seed,
                                 backup_fractions=(0.0, 0.02, 0.05, 0.1)))
    _write_csv(output / 'tables' / 'robustness_curves.csv', rows)
    plot_robustness(rows, output / 'figures' / 'robustness.png')
    theory = molloy_reed(graph)
    summary = {'molloy_reed': theory, 'robustness_index': {}, 'empirical_fc': {}}
    for strategy in sorted({row['strategy'] for row in rows}):
        subset = [row for row in rows if row['strategy'] == strategy]
        if strategy == 'random':
            averaged = []
            for fraction in fractions:
                values = [row for row in subset if row['removal_fraction'] == fraction]
                averaged.append({
                    'removal_fraction': fraction,
                    'largest_weak_fraction': float(np.mean([row['largest_weak_fraction'] for row in values])),
                    'second_weak_fraction': float(np.mean([row['second_weak_fraction'] for row in values])),
                    'cross_reachable_fraction': float(np.mean([row['cross_reachable_fraction'] for row in values])),
                })
            subset = averaged
        else:
            subset = [row for row in subset if row['seed'] == '']
        summary['robustness_index'][strategy] = {
            'largest_weak': robustness_index(subset, 'largest_weak_fraction'),
            'cross_reachable': robustness_index(subset, 'cross_reachable_fraction'),
        }
        summary['empirical_fc'][strategy] = empirical_threshold(subset)
    (output / 'tables' / 'robustness_summary.json').write_text(
        json.dumps(summary, indent=2) + '\n', encoding='utf-8'
    )
    return summary


def link_prediction(graph, output: Path, workers: int) -> dict:
    index = PathIndex(graph)
    auc_rows = link_prediction_auc(index, range(5))
    _write_csv(output / 'tables' / 'link_prediction_auc.csv', auc_rows)
    cases = [(32, 14, 971), (24, 35, 163), (24, 36, 163), (38, 4, 405)]
    backup_rows = run_backup_cases(
        graph, cases, budgets=(0, 1, 2, 5, 10, 20), random_seeds=range(20),
        plausible_pool=40, greedy_pool=80, workers=workers,
    )
    _write_csv(output / 'tables' / 'backup_budget_curves.csv', backup_rows)
    plot_backup_curves(backup_rows, output / 'figures' / 'backup_budgets.png')
    means = {}
    for method in sorted({row['method'] for row in auc_rows}):
        means[method] = float(np.mean([row['auc'] for row in auc_rows if row['method'] == method]))
    return {'auc': means, 'cases': cases}


def null_models(graph, output: Path) -> None:
    rows = compare_null_models(graph, range(5))
    _write_csv(output / 'tables' / 'null_models.csv', [
        {key: _as_native(value) for key, value in row.items()} for row in rows
    ])
    plot_null_models(rows, output / 'figures' / 'null_models.png')


def cascades(graph, output: Path, criticality_path: Path) -> None:
    with criticality_path.open(encoding='utf-8') as stream:
        ranked = sorted(csv.DictReader(stream), key=lambda row: -int(row['backup_lost']))
    between = sorted(csv.DictReader(criticality_path.open(encoding='utf-8')),
                     key=lambda row: -float(row['betweenness']))
    triggers = {
        'top backup-critical': [int(ranked[0]['node_id'])],
        'top betweenness': [int(between[0]['node_id'])],
        'employee 163': [163],
        'top-5 backup-critical': [int(row['node_id']) for row in ranked[:5]],
        'top-5 betweenness': [int(row['node_id']) for row in between[:5]],
    }
    rows = run_cascades(graph, triggers, [0.0, 0.05, 0.1, 0.2, 0.5, 1.0], range(20), random_size=1)
    _write_csv(output / 'tables' / 'cascades.csv', rows)
    plot_cascades(rows, output / 'figures' / 'cascades.png')


def spreading(graph, output: Path) -> None:
    cases = [(24, 35, 163), (32, 14, 971), (38, 4, 405)]
    rows = compare_departures(graph, cases, transmissibilities=[0.05, 0.1, 0.2, 0.4, 0.6, 0.8], trials=30)
    _write_csv(output / 'tables' / 'spreading.csv', rows)
    plot_spreading(rows, output / 'figures' / 'spreading.png')


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'results' / 'milestone2-extended')
    parser.add_argument('--effects-cache', type=Path, default=ROOT / 'results' / 'milestone2-extended' / 'effects.pkl')
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--skip', nargs='*', default=[],
                        choices=['structure', 'robustness', 'linkpred', 'null', 'cascade', 'sir'])
    args = parser.parse_args(argv)
    graph = load_network()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary = {}
    if 'structure' not in args.skip:
        print('structure...')
        summary['structure'] = structure(graph, args.output_dir, args.effects_cache, args.workers)
    if 'robustness' not in args.skip:
        print('robustness...')
        summary['robustness'] = robustness(
            graph, args.output_dir, args.output_dir / 'tables' / 'employee_criticality.csv'
        )
    if 'linkpred' not in args.skip:
        print('link prediction...')
        summary['link_prediction'] = link_prediction(graph, args.output_dir, max(1, args.workers // 2))
    if 'null' not in args.skip:
        print('null models...')
        null_models(graph, args.output_dir)
    if 'cascade' not in args.skip:
        print('cascades...')
        cascades(graph, args.output_dir, args.output_dir / 'tables' / 'employee_criticality.csv')
    if 'sir' not in args.skip:
        print('spreading...')
        spreading(graph, args.output_dir)
    (args.output_dir / 'summary.json').write_text(json.dumps(summary, indent=2, default=_as_native) + '\n')
    print(f'Wrote Milestone 2 extended results to {args.output_dir.resolve()}')


if __name__ == '__main__':
    main()
