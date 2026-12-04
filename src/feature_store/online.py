"""Versioned SQLite materialization; trusted internal access, not authorization."""
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from src.features.publication import canonical, digest, registry, require, verify
from .offline import SOURCE, load_source, publisher_lock, release_id

ROOT = Path('outputs/feature_store/online')
VERSION = '1.0.0'
DB = 'features.sqlite'
SCHEMA = (
    'CREATE TABLE records (family TEXT NOT NULL, key_json TEXT NOT NULL, '
    'row_json TEXT NOT NULL, PRIMARY KEY (family, key_json)) WITHOUT ROWID',
    'CREATE TABLE metadata (name TEXT PRIMARY KEY NOT NULL, payload TEXT NOT NULL) WITHOUT ROWID',
)


def encode(value):
    return canonical(value).decode('utf-8')


def key_json(name, values):
    definitions = registry()
    require(name in definitions, 'Unknown family')
    spec = definitions[name]
    require(isinstance(values, (tuple, list)) and len(values) == len(spec['primary_key']), 'Invalid key arity')
    # All current registered primary-key fields are strings. Fail closed if this changes.
    require(all(spec['fields'][k]['type'] == 's' and type(v) is str and v != ''
                for k, v in zip(spec['primary_key'], values)), 'Invalid key type/value')
    return encode(list(values))


def expected_records(families):
    return sorted((name, key_json(name, [row[k] for k in registry()[name]['primary_key']]), encode(row))
                  for name, rows in families.items() for row in rows)


def expected_metadata(manifest):
    return sorted((name, encode(value)) for name, value in {
        'contract_version': VERSION, 'source_manifest': manifest, 'registry': registry(),
    }.items())


def connect_readonly(directory):
    return sqlite3.connect((Path(directory).resolve() / DB).as_uri() + '?mode=ro', uri=True)


def insert_records(con, records):
    con.executemany('INSERT INTO records VALUES (?, ?, ?)', records)


def write_store(directory, manifest, families):
    with closing(sqlite3.connect(directory / DB)) as con:
        con.execute('PRAGMA journal_mode=DELETE')
        with con:
            con.execute('BEGIN IMMEDIATE')
            for statement in SCHEMA:
                con.execute(statement)
            con.executemany('INSERT INTO metadata VALUES (?, ?)', expected_metadata(manifest))
            insert_records(con, expected_records(families))
    metadata = dict(contract_version=VERSION, feature_release_id=manifest['feature_release_id'],
                    counts=manifest['counts'], files={DB: digest((directory / DB).read_bytes())})
    (directory / 'materialization.json').write_bytes(canonical(metadata))


def read_point(con, name, values):
    """Internal trusted reader; caller must verify snapshot and enforce purpose."""
    key = key_json(name, values)
    row = con.execute('SELECT row_json FROM records WHERE family=? AND key_json=?', (name, key)).fetchone()
    return None if row is None else json.loads(row[0])


def verify_store(directory, manifest, families):
    directory = Path(directory)
    require({p.name for p in directory.iterdir()} == {DB, 'materialization.json'}, 'Online inventory mismatch')
    metadata = json.loads((directory / 'materialization.json').read_bytes())
    expected = dict(contract_version=VERSION, feature_release_id=manifest['feature_release_id'],
                    counts=manifest['counts'], files={DB: digest((directory / DB).read_bytes())})
    require(canonical(metadata) == canonical(expected), 'Online metadata/checksum mismatch')
    with closing(connect_readonly(directory)) as con:
        require(con.execute('PRAGMA integrity_check').fetchall() == [('ok',)], 'SQLite integrity failure')
        schema = con.execute('SELECT sql FROM sqlite_master WHERE name NOT LIKE \'sqlite_%\' ORDER BY name').fetchall()
        require(schema == [(s,) for s in reversed(SCHEMA)], 'Online schema mismatch')
        require(con.execute('SELECT name,payload FROM metadata ORDER BY name').fetchall() == expected_metadata(manifest), 'Online lineage/registry mismatch')
        require(con.execute('SELECT family,key_json,row_json FROM records ORDER BY family,key_json').fetchall() == expected_records(families), 'Online source parity mismatch')
    return metadata


def materialize(source, root=ROOT):
    source, root = Path(source).resolve(), Path(root).resolve()
    # Protect the upstream release from accidental overlap.
    require(not (root == source or root.is_relative_to(source) or source.is_relative_to(root)), 'Source/output overlap')
    manifest, families = load_source(source)
    root.mkdir(parents=True, exist_ok=True)
    dest = root / manifest['feature_release_id']
    with publisher_lock(root):
        if dest.exists():
            return verify_store(dest, manifest, families)
        stage = Path(tempfile.mkdtemp(prefix='.stage-', dir=root))
        try:
            write_store(stage, manifest, families)
            metadata = verify_store(stage, manifest, families)
            require(canonical(verify(source)) == canonical(manifest), 'Source changed during materialization')
            os.rename(stage, dest)
            return metadata
        finally:
            if stage.exists():
                shutil.rmtree(stage)
