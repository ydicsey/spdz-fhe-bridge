"""Automatic-path, numeric-contract and failed-publication regressions."""
import json
from pathlib import Path
import shutil
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import unified_driver as driver
from compile_mpc import frontend_options

FIX = Path(__file__).parent / 'fixtures'


@pytest.mark.parametrize('fixture,batch,path,cost', [
    ('matvec8_graph.json', 1, 'linear-global', 2414),
    ('quadratic4_graph.json', 1, 'quadratic-lazy', 1962),
    ('quadratic4_graph.json', 2, 'p6-prefix', 2630),
    ('quadratic4_unqualified_graph.json', 128, 'feature-global', 2912),
    ('quadratic4_branches_graph.json', 64, 'feature-global', 4136),
])
def test_automatic_qualified_paths(fixture, batch, path, cost):
    selected, report = driver.select_path(FIX / fixture, batch)
    assert selected['id'] == report['selected'] == path
    assert selected['estimated_pisa'] == cost
    assert selected['proof']['qualified']
    assert cost == min(x['estimated_pisa'] for x in report['candidates'])
    assert all(selected['resources'][k] <= v for k, v in driver.RESOURCE_LIMITS.items())
    if path == 'p6-prefix':
        assert selected['search']['node_budget'] == driver.PREFIX_BUDGET
        assert selected['plan'].get('backend_decomp', 'native') == 'native'
        assert 'schedule' not in selected['plan']


def test_canonical_rejection_does_not_disqualify_a_qualified_abi():
    selected, report = driver.select_path(FIX / 'quadratic4_unqualified_graph.json')
    assert selected['id'] == 'feature-global'
    assert any(x['path'] == 'quadratic-lazy' and 'phase bound' in x['reason']
               for x in report['rejected'])
    assert selected['physical_abi']['encoding'] == 'feature-major-natural-slots'


@pytest.mark.parametrize('mutation', ['owner', 'unsupported', 'cubic'])
def test_reject_source_outside_contract(tmp_path, mutation):
    events = json.loads((FIX / 'quadratic4_graph.json').read_text())
    graph = next(x for x in events if x['event'] == 'graph')
    dce = next(x for x in events if x['event'] == 'dce')
    if mutation == 'owner':
        node = next(x for x in graph['nodes'] if x['class'] == 'vinputmixed')
        node['asm'] = node['asm'].rsplit(', ', 1)[0] + ', 1'
    elif mutation == 'unsupported':
        next(x for x in graph['nodes'] if x['class'] == 'muls')['class'] = 'division'
    else:
        first, second = [x for x in graph['nodes'] if x['class'] == 'muls']
        second['uses'][0] = first['defs'][0]
        second['asm'] = 'muls 4, 4, ' + ', '.join(second['defs'] + second['uses'])
        dce['edges'].append([first['node'], second['node']])
    path = tmp_path / 'graph.json'
    path.write_text(json.dumps(events))
    with pytest.raises(ValueError, match='party 0|unsupported source graph'):
        driver.select_path(path)


def test_reject_all_unqualified_candidates(tmp_path):
    events = json.loads((FIX / 'quadratic4_unqualified_graph.json').read_text())
    graph = next(x for x in events if x['event'] == 'graph')
    for node in graph['nodes']:
        if node['class'] == 'ldsi':
            node['asm'] = 'ldsi ' + node['defs'][0] + ', 32768'
    path = tmp_path / 'graph.json'
    path.write_text(json.dumps(events))
    with pytest.raises(ValueError, match='no qualified path'):
        driver.select_path(path)


@pytest.mark.parametrize('batch', [0, -1, 16385, True])
def test_invalid_batch(batch):
    with pytest.raises(ValueError, match='batch'):
        driver.select_path(FIX / 'quadratic4_graph.json', batch)


def test_linear_batch_and_numeric_contract_are_explicit(tmp_path):
    assert frontend_options(None) == []
    assert frontend_options(65537) == ['-P', '65537', '-F', '15']
    with pytest.raises(ValueError, match='65537'):
        frontend_options(17)
    with pytest.raises(ValueError, match='linear independent-example'):
        driver.select_path(FIX / 'matvec8_graph.json', 2)
    with pytest.raises(ValueError, match='explicit qualified'):
        driver.compile_application(tmp_path / 'absent.mpc', tmp_path / 'out', None)
    assert not (tmp_path / 'out').exists()


def test_resource_proxy_limit_is_a_hard_gate(monkeypatch):
    monkeypatch.setitem(driver.RESOURCE_LIMITS, 'peak_live_components', 0)
    with pytest.raises(ValueError, match='no qualified path.*resource proxy budget'):
        driver.select_path(FIX / 'matvec8_graph.json')


@pytest.mark.parametrize('name,value', [
    ('N', 8192), ('T', 17), ('R', 2**64),
    ('QS', [786432001, 787808257, 788463617, 790364163]),
    ('GS', [7, 5, 3, 15]),
])
def test_contract_rejects_an_altered_context(monkeypatch, name, value):
    driver.validate_context()
    monkeypatch.setattr(driver.bgv, name, value)
    with pytest.raises(ValueError, match='unqualified fixed BGV context'):
        driver.provenance('release')


def test_existing_output_is_preserved(tmp_path):
    app = tmp_path / 'app.mpc'
    app.write_text('pass\n')
    out = tmp_path / 'output'
    out.mkdir()
    marker = out / 'user-data.txt'
    marker.write_text('preserve this')
    with pytest.raises(ValueError, match='already exists'):
        driver.compile_application(app, out, driver.CONTRACT)
    assert marker.read_text() == 'preserve this'


def test_failed_independent_verification_never_publishes(tmp_path, monkeypatch):
    app = tmp_path / 'app.mpc'
    app.write_text('trusted test generator\n')
    out = tmp_path / 'output'
    monkeypatch.setattr(driver, 'provenance', lambda build: {})
    def capture(app, mp, folder):
        folder.mkdir()
        shutil.copyfile(FIX / 'matvec8_graph.json', folder / 'graph.json')
    def compile_selected(app, folder, *args):
        folder.mkdir()
        (folder / 'trace.csv').write_text('unpublished candidate\n')
    def fail(*args):
        raise ValueError('injected independent coefficient mismatch')
    monkeypatch.setattr(driver, 'capture', capture)
    monkeypatch.setattr(driver, 'compile_selected', compile_selected)
    monkeypatch.setattr(driver, 'check_compiled', lambda *args: {})
    monkeypatch.setattr(driver, 'verify_selected', fail)
    with pytest.raises(RuntimeError, match='no published output'):
        driver.compile_application(app, out, driver.CONTRACT)
    assert not out.exists()
    failures = list(tmp_path.glob('.fhecc-*/failure.log'))
    assert len(failures) == 1 and 'independent coefficient mismatch' in failures[0].read_text()
    assert not list(tmp_path.glob('.fhecc-*/**/correctness_certificate.json'))


@pytest.mark.parametrize('mutation', ['field', 'bytecode', 'graph', 'plan', 'trace', 'missing-hash'])
def test_compiled_artifacts_are_bound_to_the_qualified_plan(tmp_path, mutation):
    selected, _ = driver.select_path(FIX / 'matvec8_graph.json')
    out = tmp_path / 'program'
    out.mkdir()
    frozen = tmp_path / 'input.mpc'
    frozen.write_text('synthetic artifact binding fixture\n')
    shutil.copyfile(frozen, out / 'source.mpc')
    shutil.copyfile(FIX / 'matvec8_graph.json', out / 'graph.json')
    (out / 'program.bc').write_bytes(b'bytecode')
    (out / 'program.sch').write_text('p:65537\n')
    (out / 'plan.json').write_text(json.dumps(selected['plan']))
    (out / 'trace.csv').write_text('trace fixture\n')
    (out / 'trace_pisa.csv').write_text('instruction\n' * selected['estimated_pisa'])
    (out / 'trace_pisa.tw.mem').write_text('memory fixture\n')
    manifest = dict(native_probe_identical=True, frontend_prime=65537,
                    source_sha256=driver.sha(frozen), bytecode_sha256=driver.sha(out / 'program.bc'),
                    pisa=selected['estimated_pisa'],
                    artifact_hashes={f: driver.sha(out / f) for f in
                                     ('trace.csv', 'trace_pisa.csv', 'trace_pisa.tw.mem')})
    driver.write_json(out / 'manifest.json', manifest)
    driver.check_compiled(out, frozen, selected)
    if mutation == 'field':
        (out / 'program.sch').write_text('p:2147483647\n')
    elif mutation == 'bytecode':
        (out / 'program.bc').write_bytes(b'wrong bytecode')
    elif mutation == 'graph':
        events = json.loads((out / 'graph.json').read_text())
        graph = next(x for x in events if x['event'] == 'graph')
        remaining = next(x for x in events if x['event'] == 'dce')['remaining']
        node = next(x for x in graph['nodes'] if x['class'] == 'ldsi' and x['node'] in remaining)
        node['asm'] = 'ldsi ' + node['defs'][0] + ', 1234'
        driver.write_json(out / 'graph.json', events)
    elif mutation == 'plan':
        plan = json.loads((out / 'plan.json').read_text())
        plan['src']['stages'][0]['matrix'][0][0] ^= 1
        driver.write_json(out / 'plan.json', plan)
    elif mutation == 'trace':
        (out / 'trace.csv').write_text('altered trace\n')
    else:
        manifest['artifact_hashes'].pop('trace.csv')
        driver.write_json(out / 'manifest.json', manifest)
    with pytest.raises(ValueError, match='selected source graph mismatch' if mutation == 'graph' else None):
        driver.check_compiled(out, frozen, selected)
