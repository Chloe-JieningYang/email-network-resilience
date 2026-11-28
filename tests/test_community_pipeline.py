import csv
import json

from PIL import Image


def read_rows(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def test_pipeline_exports_rankings_cases_and_heatmap(tmp_path):
    from src.run_communities import main

    edges = tmp_path / 'edges.txt'
    labels = tmp_path / 'labels.txt'
    output = tmp_path / 'output'
    edges.write_text('0 2\n0 3\n0 4\n1 2\n6 1\n4 6\n')
    labels.write_text('0 0\n1 0\n2 1\n3 1\n4 1\n5 0\n6 0\n')

    main(['--edges', str(edges), '--labels', str(labels), '--output-dir', str(output),
          '--min-edges', '2', '--seeds', '7', '2'])

    tables = output / 'tables'
    department = read_rows(tables / 'department_candidates.csv')
    community = read_rows(tables / 'community_candidates.csv')
    assert len(department) == len(community) == 5
    whitelist = {(1, 3), (1, 4), (6, 2), (6, 3), (6, 4)}
    for rows in (department, community):
        assert {tuple(map(int, row.values())) for row in rows} == whitelist
        assert list(rows[0]) == ['source_employee', 'target_employee']
    assert [row['seed'] for row in read_rows(tables / 'community_runs.csv')] == ['7', '2']
    assert len(read_rows(tables / 'community_membership.csv')) == 6
    cases = read_rows(tables / 'department_cases.csv')
    assert [(r['source_department'], r['target_department'], r['removed_employee'])
            for r in cases] == [('0', '1', '0')]
    metadata = json.loads((output / 'community_metadata.json').read_text())
    assert metadata['reference_seed'] == 7
    with Image.open(output / 'figures' / 'department_communities.png') as image:
        image.verify()


def test_pipeline_handles_isolates_only(tmp_path):
    from src.run_communities import main

    edges = tmp_path / 'edges.txt'
    labels = tmp_path / 'labels.txt'
    output = tmp_path / 'output'
    edges.write_text('')
    labels.write_text('0 3\n')

    main(['--edges', str(edges), '--labels', str(labels), '--output-dir', str(output)])

    tables = output / 'tables'
    assert read_rows(tables / 'department_candidates.csv') == []
    assert read_rows(tables / 'community_membership.csv') == []
    assert all(row['adjusted_rand_index'] == '' and row['isolated_employees'] == '1'
               for row in read_rows(tables / 'community_runs.csv'))


def test_pipeline_preserves_milestone1_metadata_in_shared_output_dir(tmp_path):
    from src.run_communities import main

    edges = tmp_path / 'edges.txt'
    labels = tmp_path / 'labels.txt'
    edges.write_text('0 1\n')
    labels.write_text('0 0\n1 1\n')
    milestone1 = tmp_path / 'metadata.json'
    original = '{"analysis": {"directed": true}}\n'
    milestone1.write_text(original)

    main(['--edges', str(edges), '--labels', str(labels), '--output-dir', str(tmp_path)])

    assert milestone1.read_text() == original
    assert (tmp_path / 'community_metadata.json').is_file()
