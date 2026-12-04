"""Read-only-source, versioned offline feature materialization on Linux."""
import fcntl
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from contextlib import contextmanager

from src.features.publication import canonical, digest, registry, require, verify, validate_rows

VERSION = '1.0.0'
ROOT = Path('outputs/feature_store/offline')
SOURCE = Path('outputs/features/releases')
SQL_TYPES = {'s': 'VARCHAR', 'n': 'DOUBLE', 'i': 'BIGINT', 'b': 'BOOLEAN', 'a': 'VARCHAR', 'o': 'VARCHAR'}
PAYLOAD = '_row_json'


def release_id(value):
    require(isinstance(value, str) and re.fullmatch(r'FEAT_[0-9a-f]{64}', value), 'Invalid feature release ID')
    return value


def quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def load_source(directory):
    directory = Path(directory)
    release_id(directory.name)
    manifest = verify(directory)
    families = {}
    for name in registry():
        filename = name + '.json'
        data = (directory / filename).read_bytes()
        require(digest(data) == manifest['files'][filename], 'Source changed during read: ' + name)
        families[name] = json.loads(data)
    require(canonical(verify(directory)) == canonical(manifest), 'Source changed during read')
    return manifest, families


def projection(value, kind):
    if value is None:
        return None
    if kind in ('a', 'o'):
        return canonical(value).decode('utf-8')
    if kind == 'i':
        require(-(2**63) <= value < 2**63, 'BIGINT overflow')
    if kind == 'n':
        result = float(value)
        require(math.isfinite(result) and result == value, 'DOUBLE precision loss')
        return result
    return value


def schema(name):
    fields = registry()[name]['fields']
    return [(k, SQL_TYPES[f['type']]) for k, f in fields.items()] + [(PAYLOAD, 'VARCHAR')]


def project_row(name, row):
    return tuple(projection(row[k], f['type']) for k, f in registry()[name]['fields'].items()) + (canonical(row).decode('utf-8'),)


def check_projection(actual, expected):
    # Python equality alone conflates booleans/integers and negative zero.
    require(canonical(list(actual)) == canonical(list(expected)), 'Typed projection mismatch')


@contextmanager
def publisher_lock(root):
    # Advisory lock on the directory inode: no extra lock file in a release.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def write_store(directory, manifest, families):
    import duckdb
    with duckdb.connect(str(directory / 'catalog.duckdb')) as con:
        con.execute('CREATE TABLE release_metadata (payload VARCHAR NOT NULL)')
        con.execute('INSERT INTO release_metadata VALUES (?)', [canonical(manifest).decode('utf-8')])
        for name, rows in families.items():
            columns = ', '.join(f'{quote(k)} {t}' for k, t in schema(name))
            con.execute(f'CREATE TEMP TABLE {quote(name)} ({columns})')
            if rows:
                placeholders = ','.join('?' for _ in schema(name))
                con.executemany(f'INSERT INTO {quote(name)} VALUES ({placeholders})', [project_row(name, r) for r in rows])
            # SQL path literal is escaped; identifiers originate only in registry.
            path = str(directory / (name + '.parquet')).replace("'", "''")
            con.execute(f"COPY {quote(name)} TO '{path}' (FORMAT PARQUET)")
            con.execute(f'DROP TABLE {quote(name)}')
    (directory / 'registry.json').write_bytes(canonical(registry()))
    (directory / 'source_manifest.json').write_bytes(canonical(manifest))
    names = {'catalog.duckdb', 'registry.json', 'source_manifest.json'} | {n + '.parquet' for n in registry()}
    metadata = dict(contract_version=VERSION, feature_release_id=manifest['feature_release_id'], counts=manifest['counts'], files={n: digest((directory / n).read_bytes()) for n in names})
    (directory / 'materialization.json').write_bytes(canonical(metadata))


def read_family(directory, name, con):
    """Internal analytical reader; caller must first verify the store."""
    require(name in registry(), 'Unknown family')
    keys = ', '.join(quote(k) for k in registry()[name]['primary_key'])
    cursor = con.execute(f'SELECT * FROM read_parquet(?) ORDER BY {keys}', [str(directory / (name + '.parquet'))])
    require([(d[0], str(d[1])) for d in cursor.description] == schema(name), 'Parquet schema mismatch: ' + name)
    rows = []
    for record in cursor.fetchall():
        row = json.loads(record[-1])
        check_projection(record, project_row(name, row))
        rows.append(row)
    validate_rows(name, rows)
    return rows


def verify_store(directory, manifest, families):
    import duckdb
    directory = Path(directory)
    metadata = json.loads((directory / 'materialization.json').read_bytes())
    expected = {'catalog.duckdb', 'registry.json', 'source_manifest.json'} | {n + '.parquet' for n in registry()}
    require(set(metadata) == {'contract_version', 'feature_release_id', 'counts', 'files'}, 'Materialization metadata mismatch')
    require(metadata['contract_version'] == VERSION and metadata['feature_release_id'] == manifest['feature_release_id'], 'Materialization identity/version mismatch')
    require(canonical(metadata['counts']) == canonical(manifest['counts']), 'Materialization count mismatch')
    require(set(metadata['files']) == expected and {p.name for p in directory.iterdir()} == expected | {'materialization.json'}, 'Offline inventory mismatch')
    for name, checksum in metadata['files'].items():
        require(digest((directory / name).read_bytes()) == checksum, 'Offline checksum mismatch: ' + name)
    require((directory / 'registry.json').read_bytes() == canonical(registry()), 'Offline registry mismatch')
    require((directory / 'source_manifest.json').read_bytes() == canonical(manifest), 'Offline lineage mismatch')
    with duckdb.connect(str(directory / 'catalog.duckdb'), read_only=True) as con:
        require(con.execute('SELECT payload FROM release_metadata').fetchall() == [(canonical(manifest).decode('utf-8'),)], 'Catalog lineage mismatch')
        for name, source_rows in families.items():
            keys = registry()[name]['primary_key']
            expected_rows = sorted(source_rows, key=lambda r: tuple(r[k] for k in keys))
            actual = read_family(directory, name, con)
            require(canonical(actual) == canonical(expected_rows), 'Offline source parity mismatch: ' + name)
    return metadata


def materialize(source, root=ROOT):
    source, root = Path(source).resolve(), Path(root).resolve()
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
