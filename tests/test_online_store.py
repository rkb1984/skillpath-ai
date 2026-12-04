"""SQLite integration tests use isolated publications, never rebuild baseline."""
import json
import os
import sqlite3
from contextlib import closing

import pytest
from src.feature_store import online as store
from src.feature_store.offline import load_source, release_id
from src.features.publication import canonical, digest, publish, registry
from test_publication import fixture


@pytest.fixture
def source(tmp_path):
    root = tmp_path / 'source'
    return root / publish(root, *fixture())['feature_release_id']


@pytest.fixture
def online(source, tmp_path):
    root = tmp_path / 'online'
    before = {p.name: digest(p.read_bytes()) for p in source.iterdir()}
    meta = store.materialize(source, root)
    assert before == {p.name: digest(p.read_bytes()) for p in source.iterdir()}
    return root / source.name, meta


def test_all_rows(source, online):
    directory, meta = online
    manifest, families = load_source(source)
    assert store.verify_store(directory, manifest, families) == meta
    with closing(store.connect_readonly(directory)) as con:
        for name, rows in families.items():
            for row in rows:
                keys = [row[k] for k in registry()[name]['primary_key']]
                assert canonical(store.read_point(con, name, keys)) == canonical(row)
        assert store.read_point(con, 'competency', ['E','S'])['proficiency'] is None
        assert store.read_point(con, 'competency', ['E','absent']) is None
        assert store.read_point(con, 'pending', ['absent']) is None


@pytest.mark.parametrize('name,keys', [('unknown',['E']),('competency',['E']),('competency',['E',1]),('competency',['E',None]),('competency',['E','']),('competency','ES')])
def test_invalid_key(name, keys):
    with pytest.raises(ValueError): store.key_json(name, keys)


def test_key_encoding():
    assert store.key_json('competency',['a,b','c']) != store.key_json('competency',['a','b,c'])
    assert store.key_json('competency',['a','b']) != store.key_json('competency',['b','a'])


def test_index_and_readonly(online):
    directory, _ = online
    with closing(store.connect_readonly(directory)) as con:
        plan = con.execute('EXPLAIN QUERY PLAN SELECT row_json FROM records WHERE family=? AND key_json=?', ('competency',store.key_json('competency',['E','S']))).fetchall()
        assert any('SEARCH' in r[3] and 'PRIMARY KEY' in r[3] for r in plan)
        with pytest.raises(sqlite3.OperationalError): con.execute('DELETE FROM records')
        assert store.read_point(con, 'competency', ["E' OR 1=1 --",'S']) is None


def test_idempotent(source, online):
    directory, meta = online
    before = {p.name: (p.stat().st_mtime_ns,p.read_bytes()) for p in directory.iterdir()}
    assert store.materialize(source, directory.parent) == meta
    assert before == {p.name: (p.stat().st_mtime_ns,p.read_bytes()) for p in directory.iterdir()}


@pytest.mark.parametrize('kind',['corrupt','missing','extra','version','row','key','metadata','schema'])
def test_corruption(source, online, kind):
    directory, meta = online
    db = directory / store.DB
    if kind == 'corrupt': db.write_bytes(b'bad')
    elif kind == 'missing': db.unlink()
    elif kind == 'extra': (directory / 'extra').touch()
    elif kind == 'version': meta['contract_version'] = '999'
    else:
        with closing(sqlite3.connect(db)) as con, con:
            if kind == 'row': con.execute("UPDATE records SET row_json='{}' WHERE family='competency'")
            elif kind == 'key': con.execute("UPDATE records SET key_json='[]' WHERE family='competency'")
            elif kind == 'metadata': con.execute("UPDATE metadata SET payload='{}' WHERE name='registry'")
            else: con.execute('CREATE INDEX extra_index ON records(row_json)')
        meta['files'][store.DB] = digest(db.read_bytes())
    (directory / 'materialization.json').write_bytes(canonical(meta))
    with pytest.raises((ValueError, OSError, sqlite3.DatabaseError)):
        store.materialize(source, directory.parent)


def test_transaction_rollback(source, tmp_path, monkeypatch):
    directory = tmp_path / 'direct'; directory.mkdir()
    def fail(con, records):
        con.execute('INSERT INTO records VALUES (?,?,?)', records[0])
        raise RuntimeError('injected')
    monkeypatch.setattr(store, 'insert_records', fail)
    with pytest.raises(RuntimeError): store.write_store(directory, *load_source(source))
    with closing(sqlite3.connect(directory / store.DB)) as con:
        assert con.execute('SELECT name FROM sqlite_master').fetchall() == []
    assert not (directory / 'materialization.json').exists()
    root = tmp_path / 'online'
    with pytest.raises(RuntimeError): store.materialize(source, root)
    assert list(root.iterdir()) == []


def test_source_corruption(source,tmp_path):
    (source / 'competency.json').write_text('[]')
    with pytest.raises(ValueError): store.materialize(source,tmp_path/'online')
    assert not (tmp_path/'online').exists()


def test_overlap(source):
    with pytest.raises(ValueError): store.materialize(source,source/'online')


def test_baseline_release_integration(tmp_path):
    rid = release_id(os.environ['FEATURE_RELEASE_ID'])
    source = store.SOURCE / rid
    meta = store.materialize(source,tmp_path/'online')
    assert len(meta['counts']) == 12 and sum(meta['counts'].values()) == 202
    assert sum(len(s['fields']) for s in registry().values()) == 151
    with closing(store.connect_readonly(tmp_path/'online'/rid)) as con:
        assert store.read_point(con,'competency',['EMP001','SK016'])['proficiency'] is None
        zero = store.read_point(con,'competency',['EMP003','SK011'])
        assert zero['proficiency'] == 0 and zero['status'] == 'OBSERVED'
        assert con.execute("SELECT COUNT(*) FROM records WHERE family='blocked'").fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM records WHERE family='pending'").fetchone()[0] == 2


def test_cli(source, tmp_path, capsys, monkeypatch):
    from src.feature_store.online_cli import main
    import sys
    root = tmp_path / 'cli'
    args = ['online_cli', '--source-root', str(source.parent), '--root', str(root)]
    monkeypatch.setattr(sys, 'argv', args + ['build', '--feature-release-id', source.name])
    main()
    built = json.loads(capsys.readouterr().out)
    monkeypatch.setattr(sys, 'argv', args + ['verify', '--feature-release-id', source.name])
    main()
    assert json.loads(capsys.readouterr().out) == built
