"""Read-only three-way release audit; trusted operator, not serving authorization."""
import argparse
import json
from contextlib import closing
from pathlib import Path

from src.features.publication import canonical, digest, registry, validate_rows
from . import offline, online, unified


def fingerprints(store, rid):
    rid = unified.identity(rid)
    result = {}
    for name, root in [('source', store.source), ('offline', store.offline), ('online', store.online)]:
        paths = sorted((root / rid).iterdir())
        if not all(p.is_file() for p in paths):
            raise ValueError('Unexpected artifact directory')
        result[name] = {p.name: digest(p.read_bytes()) for p in paths}
    marker = store.active / (rid + '.json')
    result['activation'] = {marker.name: digest(marker.read_bytes())}
    return result


def index(name, rows):
    validate_rows(name, rows)
    keys = registry()[name]['primary_key']
    return {tuple(row[k] for k in keys): canonical(row) for row in rows}


def reconcile(name, source, off, on):
    expected = index(name, source)
    for label, rows in [('offline', off), ('online', on)]:
        actual = index(name, rows)
        if actual.keys() != expected.keys():
            raise ValueError(f'{name}: {label} key mismatch')
        if actual != expected:
            raise ValueError(f'{name}: {label} canonical value mismatch')
    return {'records': len(expected), 'fields': len(registry()[name]['fields']), 'status': 'PASS'}


def audit(store, rid):
    """Verify pinned active pair, compare every physical row, reverify and fingerprint."""
    import duckdb
    before = fingerprints(store, rid)
    session = store.open(release_id=rid)
    manifest, families = offline.load_source(store.source / rid)
    if canonical(manifest) != canonical(session.manifest):
        raise ValueError('Source changed after pinning')
    results = {}
    path = store.offline / rid
    with duckdb.connect(str(path / 'catalog.duckdb'), read_only=True) as dc, closing(online.connect_readonly(store.online / rid)) as sc:
        for name in sorted(registry()):
            off = offline.read_family(path, name, dc)
            physical = sc.execute('SELECT key_json,row_json FROM records WHERE family=?', (name,)).fetchall()
            rows = []
            for key, payload in physical:
                row = json.loads(payload)
                if key != online.key_json(name, [row[k] for k in registry()[name]['primary_key']]) or payload.encode('utf-8') != canonical(row):
                    raise ValueError(f'{name}: online physical encoding mismatch')
                rows.append(row)
            results[name] = reconcile(name, families[name], off, rows)
    session._verify()
    if fingerprints(store, rid) != before:
        raise ValueError('Protected artifacts changed during audit')
    return dict(status='PASS', feature_release_id=rid, activated_at=session.marker['activated_at'],
                decision_cutoff=session.marker['decision_cutoff'], lineage=manifest['metadata']['lineage'],
                versions=manifest['metadata']['versions'], families=results,
                total_records=sum(r['records'] for r in results.values()),
                registered_fields=sum(r['fields'] for r in results.values()),
                protected_files=sum(map(len, before.values())), fingerprints=before)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--feature-release-id', required=True)
    args = parser.parse_args()
    print(json.dumps(audit(unified.FeatureStore(), args.feature_release_id), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
