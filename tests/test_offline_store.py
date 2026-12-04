"""Session 7.2: isolated publication fixtures and read-only baseline checks."""
import json
import os
from pathlib import Path
import shutil

import pytest
from src.features.publication import canonical, digest, publish, registry
from src.feature_store import offline as store
from test_publication import fixture


@pytest.fixture
def source(tmp_path):
    root = tmp_path / 'source'
    manifest = publish(root, *fixture())
    return root / manifest['feature_release_id']


def test_source_contract(source):
    manifest, families = store.load_source(source)
    assert set(families) == set(registry())
    assert sum(len(s['fields']) for s in registry().values()) == 151
    assert manifest['counts'] == {n: len(rows) for n, rows in families.items()}
    assert families['competency'][0]['proficiency'] is None


@pytest.mark.parametrize('value,kind,expected', [(None,'n',None), (0,'n',0.0), (0,'i',0), (False,'b',False), ([], 'a','[]\n'), ({'x':None}, 'o','{"x":null}\n')])
def test_projection(value, kind, expected):
    assert canonical(store.projection(value, kind)) == canonical(expected)


@pytest.mark.parametrize('value,kind', [(2**63,'i'), (2**53+1,'n'), (float('inf'),'n')])
def test_projection_rejects_loss(value, kind):
    with pytest.raises(ValueError):
        store.projection(value, kind)


def test_explicit_schema():
    assert ('proficiency','DOUBLE') in store.schema('competency')
    assert ('evidence_lineage','VARCHAR') in store.schema('competency')
    assert store.schema('competency')[-1] == ('_row_json','VARCHAR')


def test_projection_mismatch():
    with pytest.raises(ValueError):
        store.check_projection([0.0], [-0.0])
    with pytest.raises(ValueError):
        store.check_projection([False], [0])


def test_source_corruption(source, tmp_path):
    (source / 'competency.json').write_text('[]')
    root = tmp_path / 'offline'
    with pytest.raises(ValueError):
        store.materialize(source, root)
    assert not root.exists()


def test_source_overlap(source):
    with pytest.raises(ValueError):
        store.materialize(source, source / 'offline')


def test_invalid_release_id():
    with pytest.raises(ValueError):
        store.release_id('../escape')


def test_failed_write_cleanup(source, tmp_path, monkeypatch):
    def fail(directory, manifest, families):
        (directory / 'partial').touch()
        raise OSError('simulated write failure')
    monkeypatch.setattr(store, 'write_store', fail)
    root = tmp_path / 'offline'
    with pytest.raises(OSError):
        store.materialize(source, root)
    assert list(root.iterdir()) == []


def test_source_changed_during_read(source, monkeypatch):
    original = store.verify
    def changed(directory):
        result = original(directory)
        (directory / 'competency.json').write_text('[]')
        return result
    monkeypatch.setattr(store, 'verify', changed)
    with pytest.raises(ValueError, match='Source changed'):
        store.load_source(source)


@pytest.fixture
def offline_release(source, tmp_path):
    pytest.importorskip('duckdb')
    root = tmp_path / 'offline'
    before = {p.name: digest(p.read_bytes()) for p in source.iterdir()}
    metadata = store.materialize(source, root)
    assert before == {p.name: digest(p.read_bytes()) for p in source.iterdir()}
    return root / metadata['feature_release_id'], metadata


def test_materialize_parity(source, offline_release):
    directory, metadata = offline_release
    manifest, families = store.load_source(source)
    assert store.verify_store(directory, manifest, families) == metadata
    assert len(list(directory.glob('*.parquet'))) == 12
    import duckdb
    with duckdb.connect(str(directory / 'catalog.duckdb'), read_only=True) as con:
        assert store.read_family(directory, 'pending', con) == []
        assert store.read_family(directory, 'competency', con)[0]['proficiency'] is None
        with pytest.raises(duckdb.Error):
            con.execute('DELETE FROM release_metadata')


def test_idempotent(source, offline_release):
    directory, metadata = offline_release
    before = {p.name: (p.stat().st_mtime_ns, digest(p.read_bytes())) for p in directory.iterdir()}
    assert store.materialize(source, directory.parent) == metadata
    assert before == {p.name: (p.stat().st_mtime_ns, digest(p.read_bytes())) for p in directory.iterdir()}


@pytest.mark.parametrize('kind',['corrupt','missing','extra','metadata'])
def test_corruption_rejected(source, offline_release, kind):
    directory, metadata = offline_release
    if kind == 'corrupt': (directory / 'competency.parquet').write_bytes(b'bad')
    elif kind == 'missing': (directory / 'modules.parquet').unlink()
    elif kind == 'extra': (directory / 'extra').touch()
    else:
        metadata['contract_version'] = '999'
        (directory / 'materialization.json').write_bytes(canonical(metadata))
    with pytest.raises(ValueError):
        store.materialize(source, directory.parent)


def test_relocated_catalog(source, offline_release, tmp_path):
    directory, metadata = offline_release
    moved = tmp_path / 'relocated' / directory.name
    moved.parent.mkdir()
    shutil.move(directory, moved)
    assert store.verify_store(moved, *store.load_source(source)) == metadata


def test_typed_tamper_even_with_updated_checksum(source, offline_release):
    import duckdb
    directory, metadata = offline_release
    path = directory / 'competency.parquet'
    replacement = directory / 'replacement.parquet'
    with duckdb.connect() as con:
        con.execute('CREATE TABLE altered AS SELECT * REPLACE (0.0::DOUBLE AS proficiency) FROM read_parquet(?)', [str(path)])
        con.execute(f"COPY altered TO '{replacement}' (FORMAT PARQUET)")
    replacement.replace(path)
    metadata['files'][path.name] = digest(path.read_bytes())
    (directory / 'materialization.json').write_bytes(canonical(metadata))
    with pytest.raises(ValueError, match='Typed projection mismatch'):
        store.verify_store(directory, *store.load_source(source))


def test_baseline_release_integration(tmp_path):
    pytest.importorskip('duckdb')
    rid = os.environ['FEATURE_RELEASE_ID']
    source = store.SOURCE / store.release_id(rid)
    metadata = store.materialize(source, tmp_path / 'offline')
    assert len(metadata['counts']) == 12
    assert sum(metadata['counts'].values()) == 202
    assert metadata['counts']['competency'] == 80
    assert metadata['counts']['blocked'] == 1
    assert metadata['counts']['pending'] == 2
    import duckdb
    with duckdb.connect(str(tmp_path / 'offline' / rid / 'catalog.duckdb'), read_only=True) as con:
        rows = store.read_family(tmp_path / 'offline' / rid, 'competency', con)
        index = {(r['employee_id'], r['skill_id']): r for r in rows}
        assert index['EMP003', 'SK011']['proficiency'] == 0
        assert index['EMP003', 'SK011']['status'] == 'OBSERVED'
        assert index['EMP001', 'SK016']['proficiency'] is None
        assert index['EMP001', 'SK016']['status'] == 'UNKNOWN'
