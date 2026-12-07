"""Figures for the Milestone 2 lecture-aligned experiments."""

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plot
import numpy as np

matplotlib.use('Agg')


def _save(figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.tight_layout()
    figure.savefig(path, dpi=180)
    plot.close(figure)


def plot_criticality(rankings, path: Path) -> None:
    figure, axes = plot.subplots(1, 2, figsize=(10, 4))
    axes[0].scatter(rankings['betweenness'], rankings['backup_lost'], s=12, alpha=0.7)
    axes[0].set_xlabel('Directed betweenness')
    axes[0].set_ylabel('Cross-department pairs that lose a backup path')
    axes[0].set_title('Backup criticality vs betweenness')
    axes[1].scatter(rankings['cross_department_contacts'], rankings['reach_lost'], s=12, alpha=0.7)
    axes[1].set_xlabel('Distinct cross-department contacts')
    axes[1].set_ylabel('Cross-department pairs that lose reachability')
    axes[1].set_title('Reachability criticality vs contacts')
    _save(figure, path)


def plot_dependence_loss(pairs, path: Path) -> None:
    figure, axis = plot.subplots(figsize=(5.5, 4))
    axis.scatter(pairs['dependence'], pairs['backup_loss_fraction'], s=18, alpha=0.7)
    axis.set_xlabel('Direct-tie dependence on the top employee')
    axis.set_ylabel('Fraction of backup pairs lost after removal')
    axis.set_title('Department-pair dependence vs path loss')
    _save(figure, path)


def plot_robustness(curves, path: Path) -> None:
    figure, axes = plot.subplots(1, 2, figsize=(10, 4))
    strategies = sorted({row['strategy'] for row in curves if row['strategy'] != 'random'})
    for strategy in strategies + ['random']:
        rows = [row for row in curves if row['strategy'] == strategy]
        if not rows:
            continue
        fractions = sorted({row['removal_fraction'] for row in rows})
        means, errors = [], []
        for fraction in fractions:
            values = [row['largest_weak_fraction'] for row in rows if row['removal_fraction'] == fraction]
            means.append(float(np.mean(values)))
            errors.append(float(np.std(values, ddof=1)) if len(values) > 1 else 0.0)
        axes[0].errorbar(fractions, means, yerr=errors, label=strategy, capsize=2)
        means = []
        errors = []
        for fraction in fractions:
            values = [row['cross_reachable_fraction'] for row in rows if row['removal_fraction'] == fraction]
            means.append(float(np.mean(values)))
            errors.append(float(np.std(values, ddof=1)) if len(values) > 1 else 0.0)
        axes[1].errorbar(fractions, means, yerr=errors, label=strategy, capsize=2)
    axes[0].set_ylabel('Largest weak component / n')
    axes[1].set_ylabel('Reachable cross-department pairs / original')
    for axis in axes:
        axis.set_xlabel('Removal fraction f')
        axis.legend(fontsize=8)
    axes[0].set_title('Component size S(f)')
    axes[1].set_title('Cross-department reachability')
    _save(figure, path)


def plot_backup_curves(rows, path: Path) -> None:
    cases = sorted({(row['source_department'], row['target_department']) for row in rows})
    figure, axes = plot.subplots(1, len(cases), figsize=(5 * len(cases), 4), squeeze=False)
    for axis, (source, target) in zip(axes[0], cases):
        case = [row for row in rows if row['source_department'] == source and row['target_department'] == target]
        strategies = sorted({row['strategy'] for row in case if row['strategy'] != 'random'})
        for strategy in strategies:
            points = sorted(
                (row['budget'], row['backup_pairs']) for row in case if row['strategy'] == strategy
            )
            axis.plot([p[0] for p in points], [p[1] for p in points], marker='o', label=strategy)
        random_rows = [row for row in case if row['strategy'] == 'random']
        budgets = sorted({row['budget'] for row in random_rows})
        means, errors = [], []
        for budget in budgets:
            values = [row['backup_pairs'] for row in random_rows if row['budget'] == budget]
            means.append(float(np.mean(values)))
            errors.append(float(np.std(values, ddof=1)) if len(values) > 1 else 0.0)
        axis.errorbar(budgets, means, yerr=errors, label='random', capsize=2)
        axis.set_title(f'Department {source} → {target}')
        axis.set_xlabel('Added directed links')
        axis.set_ylabel('Pairs with two independent paths')
        axis.legend(fontsize=7)
    _save(figure, path)


def plot_null_models(rows, path: Path) -> None:
    metrics = [
        ('cross_backup_fraction', 'Backup-path share of pairs'),
        ('department_modularity', 'Department modularity'),
        ('reciprocity', 'Edge reciprocity'),
        ('robustness_betweenness_attack', 'R under betweenness attack'),
    ]
    figure, axes = plot.subplots(1, 4, figsize=(14, 3.6))
    models = ['observed', 'degree-preserving', 'department-preserving']
    for axis, (column, title) in zip(axes, metrics):
        for index, model in enumerate(models):
            values = [float(row[column]) for row in rows if row['model'] == model]
            axis.bar(index, float(np.mean(values)), yerr=float(np.std(values, ddof=1)) if len(values) > 1 else 0,
                     capsize=3)
        axis.set_xticks(range(len(models)), ['obs', 'deg', 'dept'], rotation=0)
        axis.set_title(title, fontsize=9)
    _save(figure, path)


def plot_cascades(rows, path: Path) -> None:
    figure, axis = plot.subplots(figsize=(6, 4))
    triggers = sorted({row['trigger'] for row in rows})
    for trigger in triggers:
        subset = [row for row in rows if row['trigger'] == trigger]
        tolerances = sorted({row['tolerance'] for row in subset})
        means, errors = [], []
        for tolerance in tolerances:
            values = [row['surviving_fraction'] for row in subset if row['tolerance'] == tolerance]
            means.append(float(np.mean(values)))
            errors.append(float(np.std(values, ddof=1)) if len(values) > 1 else 0.0)
        axis.errorbar(tolerances, means, yerr=errors, marker='o', label=trigger, capsize=2)
    axis.set_xlabel('Capacity tolerance α')
    axis.set_ylabel('Surviving employees / n')
    axis.set_title('Motter–Lai overload cascades')
    axis.legend(fontsize=7)
    _save(figure, path)


def plot_spreading(rows, path: Path) -> None:
    cases = sorted({(row['source_department'], row['target_department']) for row in rows})
    figure, axes = plot.subplots(1, len(cases), figsize=(5 * len(cases), 4), squeeze=False)
    for axis, (source, target) in zip(axes[0], cases):
        case = [row for row in rows
                if row['source_department'] == source and row['target_department'] == target]
        for want_removed, label, style in [(False, 'intact', '-'), (True, 'main contact removed', '--')]:
            subset = [row for row in case if bool(str(row['removed_employees']).strip()) == want_removed]
            xs = [row['transmissibility'] for row in subset]
            ys = [row['mean_target_recovered'] for row in subset]
            err = [row['std_target_recovered'] for row in subset]
            axis.errorbar(xs, ys, yerr=err, marker='o', linestyle=style, label=label, capsize=2)
        theory = sorted({(row['transmissibility'], row['configuration_model_outbreak']) for row in case})
        axis.plot([t[0] for t in theory], [t[1] for t in theory], ':', color='gray', label='config. model')
        axis.set_title(f'Department {source} → {target}')
        axis.set_xlabel('Transmissibility T')
        axis.set_ylabel('Recovered share of target department')
        axis.legend(fontsize=7)
    _save(figure, path)
