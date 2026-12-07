# Who Connects the Departments?

Dependence and resilience in the SNAP email-Eu-core network. CMU 18-755, Team 12
(Jiening Yang and Yikang Cheng).

## Setup

Python **3.12+** (NetworkX excludes some 3.14 builds). From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

Dependencies: `networkx`, `matplotlib`, `numpy`, `igraph`, `pytest`.
The raw SNAP files are already under `data/raw/`; no network access is required.

## Reproduce analyses

### Milestone 1 baselines

```bash
python -m src.run_analysis
python -m src.run_removal
```

| Command | Main outputs |
| --- | --- |
| `run_analysis` | `results/tables/` network summary, dependence, employee rankings; `results/figures/` |
| `run_removal` | `results/tables/removal_trials.csv`, `results/figures/removal_comparison.png` |

`run_analysis` options: `--edges PATH`, `--labels PATH`, `--output-dir PATH`.
Both input files are two nonnegative integer columns (`source target` or
`node_id department`). Blank lines and `#` comments are allowed.

`run_removal` uses the validated default graph and original rankings, checks
input hashes, and runs contact / betweenness / random removals at
0%, 1%, 2%, 5%, and 10% (counts rounded down). Random seeds are 0–29.

### Milestone 2 communities and original backup handoff

```bash
python -m src.run_communities
python -m src.run_backups
```

| Parameter (`run_communities`) | Default | Meaning |
| --- | --- | --- |
| `--seeds` | `0 1 2 3 4` | Distinct nonnegative Louvain seeds |
| `--min-edges` | `5` | Minimum directed edges for a department pair |
| `--candidate-pairs` | `10` | Department pairs used for candidate rankings |
| `--cases` | `2` | Department pairs written to the case table |

`run_backups` takes no arguments. It reads
`results/milestone2-jiening/tables/` and writes
`results/milestone2-bruce/backup_trials.csv` plus `backup_paths.png`.

Optional C++ cross-check of every eligible department pair (dominator trees):

```bash
c++ -O2 -std=c++17 src/run_department_validation.cpp -o /tmp/validate_pairs
/tmp/validate_pairs > results/milestone2-bruce/department_validation.csv
```

### Lecture-aligned Milestone 2 extensions

```bash
python -m src.run_milestone2
python -m src.run_milestone2 --workers 8 --skip cascade
```

| Parameter | Default | Meaning |
| --- | --- | --- |
| `--output-dir` | `results/milestone2-extended` | Tables, figures, summary JSON |
| `--effects-cache` | `.../effects.pkl` | Cached per-employee removal effects |
| `--workers` | `8` | Process workers for path scans / backup cases |
| `--skip` | _(none)_ | Any of `structure robustness linkpred null cascade sir` |

This pipeline writes:

- `employee_criticality.csv` — reachability / backup losses vs classical rankings
- `department_pair_validation.csv` — all pairs with $\ge 5$ edges after top-employee removal
- `robustness_curves.csv` / `robustness_summary.json` — $S(f)$, Molloy–Reed $f_c$, Schneider $R$
- `link_prediction_auc.csv`, `backup_budget_curves.csv` — predictors and focused backups
- `null_models.csv` — observed vs degree-preserving vs department-preserving rewiring
- `cascades.csv` — Motter–Lai overload after critical or random departures
- `spreading.csv` — SIR department-to-department recovery vs transmissibility $T$

Figures land in `results/milestone2-extended/figures/`.

## Interpretation notes

An edge is an observed email relationship, not a volume. Dependence measures
concentration of direct department contacts. Path backups use internally
disjoint directed routes (Menger). Reachability uses exact SCC condensation.
Random bands are sample standard deviations, not confidence intervals.
Cascade load is a shortest-path proxy; SIR edges open independently with
probability $T$.

## Report

IEEE final report sources are under `Latex Milestone 2 Template/`.
Build with `pdflatex milestone2_report.tex` from that directory.
