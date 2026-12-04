"""Release-pinned, governed local retrieval; not identity authorization."""
import json
from copy import deepcopy
import logging
import os
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from src.features.publication import canonical, digest, registry
from . import offline, online

VERSION = '1.0.0'
ROOT = Path('outputs/feature_store/active')
CONTROLS = {'pending', 'blocked'}
LOG = logging.getLogger(__name__)


class StoreError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(f'{code}: {message}')


def check(condition, code, message):
    if not condition:
        raise StoreError(code, message)


def instant(value):
    try:
        dt = datetime.fromisoformat(value)
        if dt.utcoffset() is None:
            raise ValueError('naive timestamp')
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError) as exc:
        raise StoreError('INVALID_TIME', 'Expected timezone-aware ISO timestamp') from exc


def identity(value):
    try:
        return offline.release_id(value)
    except ValueError as exc:
        raise StoreError('INVALID_RELEASE', 'Invalid release ID') from exc


def policy(name, purpose, control=False):
    check(isinstance(name, str) and name in registry(), 'UNKNOWN_FAMILY', 'Unregistered family')
    check((name in CONTROLS) == control and purpose == registry()[name]['permitted_use'],
          'PROHIBITED_USE', 'Purpose or control boundary mismatch')


def keys(name, values):
    try:
        return online.key_json(name, values)
    except ValueError as exc:
        raise StoreError('INVALID_KEY', 'Expected complete registered string key') from exc


def choose(markers, as_of):
    cutoff = instant(as_of)
    eligible = [m for m in markers if instant(m['decision_cutoff']) <= cutoff
                and instant(m['activated_at']) <= cutoff]
    check(eligible, 'UNAVAILABLE_RELEASE', 'No historically eligible release')
    latest = max(instant(m['decision_cutoff']) for m in eligible)
    matches = [m for m in eligible if instant(m['decision_cutoff']) == latest]
    check(len(matches) == 1, 'AMBIGUOUS_RELEASE', 'Pin a release explicitly')
    return matches[0]


class FeatureStore:
    def __init__(self, source=offline.SOURCE, offline_root=offline.ROOT,
                 online_root=online.ROOT, active_root=ROOT):
        self.source, self.offline, self.online, self.active = map(
            lambda p: Path(p).resolve(), (source, offline_root, online_root, active_root))
        roots = (self.source, self.offline, self.online, self.active)
        check(all(not a.is_relative_to(b) for i, a in enumerate(roots)
                  for j, b in enumerate(roots) if i != j), 'INVALID_ROOT', 'Roots must be disjoint')

    def _verified(self, rid):
        rid = identity(rid)
        paths = [root / rid for root in (self.source, self.offline, self.online)]
        check(all(p.is_dir() for p in paths), 'UNAVAILABLE_RELEASE', 'Incomplete release pair')
        try:
            manifest, families = offline.load_source(paths[0])
            for p, module in zip(paths[1:], (offline, online)):
                meta = json.loads((p / 'materialization.json').read_bytes())
                check(meta['contract_version'] == module.VERSION, 'UNSUPPORTED_VERSION', 'Store version mismatch')
            off = offline.verify_store(paths[1], manifest, families)
            on = online.verify_store(paths[2], manifest, families)
            return manifest, {'offline': digest(canonical(off)), 'online': digest(canonical(on))}
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError('CORRUPT_STORE', 'Pair verification failed') from exc

    def _marker(self, rid):
        path = self.active / (identity(rid) + '.json')
        check(path.is_file(), 'UNAVAILABLE_RELEASE', 'Release not activated')
        try:
            marker = json.loads(path.read_bytes())
            check(set(marker) == {'contract_version','feature_release_id','decision_cutoff','activated_at','pair'}, 'CORRUPT_STORE', 'Marker schema mismatch')
            check(marker['contract_version'] == VERSION, 'UNSUPPORTED_VERSION', 'Activation version mismatch')
            check(marker['feature_release_id'] == rid, 'CORRUPT_STORE', 'Marker identity mismatch')
            check(instant(marker['activated_at']) <= datetime.now(timezone.utc), 'CORRUPT_STORE', 'Activation timestamp is in the future')
            instant(marker['decision_cutoff'])
            manifest, pair = self._verified(rid)
            check(marker['pair'] == pair and marker['decision_cutoff'] == manifest['metadata']['lineage']['decision_cutoff'], 'CORRUPT_STORE', 'Marker binding mismatch')
            return marker, manifest
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError('CORRUPT_STORE', 'Invalid activation marker') from exc

    def activate(self, rid):
        rid = identity(rid)
        self.active.mkdir(parents=True, exist_ok=True)
        path = self.active / (rid + '.json')
        with offline.publisher_lock(self.active):
            if path.exists():
                return self._marker(rid)[0]
            manifest, pair = self._verified(rid)
            cutoff = manifest['metadata']['lineage']['decision_cutoff']
            instant(cutoff)
            marker = dict(contract_version=VERSION, feature_release_id=rid,
                          decision_cutoff=cutoff, activated_at=datetime.now(timezone.utc).isoformat(), pair=pair)
            fd, tmp = tempfile.mkstemp(prefix='.stage-', dir=self.active)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(canonical(marker))
                os.rename(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            return marker

    def open(self, *, release_id=None, as_of=None, backend='online'):
        check(backend in ('online','offline'), 'INVALID_BACKEND', 'Unknown backend')
        check(release_id is not None or as_of is not None, 'INVALID_SELECTION', 'Explicit release or as-of required')
        if as_of is not None:
            instant(as_of)
        if release_id is None:
            markers = [self._marker(p.stem)[0] for p in sorted(self.active.glob('FEAT_*.json'))]
            release_id = choose(markers, as_of)['feature_release_id']
        marker, manifest = self._marker(release_id)
        if as_of is not None:
            check(instant(marker['decision_cutoff']) <= instant(as_of) and instant(marker['activated_at']) <= instant(as_of), 'UNAVAILABLE_RELEASE', 'Release not historically eligible')
        mode = 'HISTORICAL' if as_of is not None else 'SNAPSHOT_REPLAY'
        LOG.info('feature selection release=%s mode=%s', release_id, mode)
        return Session(self, marker, manifest, backend, mode, as_of)


class Session:
    """One request context; reverify pair before each public operation."""
    def __init__(self, store, marker, manifest, backend, mode, as_of):
        self.store, self.marker, self.manifest = store, marker, manifest
        self.backend, self.mode, self.as_of = backend, mode, as_of
        self.rid = marker['feature_release_id']

    def _verify(self):
        marker, manifest = self.store._marker(self.rid)
        check(canonical(marker) == canonical(self.marker) and canonical(manifest) == canonical(self.manifest), 'CORRUPT_STORE', 'Pinned context changed')

    def _result(self, family, rows, status='OK'):
        LOG.info('feature retrieval release=%s status=%s', self.rid, status)
        return dict(feature_release_id=self.rid, decision_cutoff=self.marker['decision_cutoff'],
                    activated_at=self.marker['activated_at'], selection_mode=self.mode, as_of=self.as_of,
                    lineage=deepcopy(self.manifest['metadata']['lineage']), versions=deepcopy(self.manifest['metadata']['versions']),
                    family=family, status=status, rows=rows)

    def _rows(self, name):
        if self.backend == 'offline':
            import duckdb
            path = self.store.offline / self.rid
            with duckdb.connect(str(path / 'catalog.duckdb'), read_only=True) as con:
                return offline.read_family(path, name, con)
        with closing(online.connect_readonly(self.store.online / self.rid)) as con:
            rows = [json.loads(r[0]) for r in con.execute('SELECT row_json FROM records WHERE family=?', (name,))]
        return sorted(rows, key=lambda r: tuple(r[k] for k in registry()[name]['primary_key']))

    def _point(self, name, values):
        if self.backend == 'online':
            with closing(online.connect_readonly(self.store.online / self.rid)) as con:
                return online.read_point(con, name, values)
        return next((r for r in self._rows(name) if [r[k] for k in registry()[name]['primary_key']] == list(values)), None)

    def describe(self, name=None):
        self._verify()
        check(name is None or isinstance(name, str) and name in registry(), 'UNKNOWN_FAMILY', 'Unregistered family')
        return self._result(name, registry() if name is None else registry()[name])

    def point(self, name, values, purpose):
        return self._lookup(name, values, purpose, False)

    def control(self, name, values, purpose):
        return self._lookup(name, values, purpose, True)

    def _lookup(self, name, values, purpose, control):
        policy(name, purpose, control); keys(name, values); self._verify()
        row = self._point(name, values)
        self._verify()
        return self._result(name, [] if row is None else [row], 'NOT_FOUND' if row is None else 'OK')

    def scan(self, name, purpose, filters=None):
        policy(name, purpose)
        check(self.backend == 'offline', 'INVALID_BACKEND', 'Scans are offline only')
        filters = {} if filters is None else filters
        check(isinstance(filters, dict) and all(k in registry()[name]['primary_key'] and type(v) is str and v for k,v in filters.items()), 'INVALID_KEY', 'Only registered string key filters allowed')
        self._verify()
        rows = [r for r in self._rows(name) if all(r[k] == v for k,v in filters.items())]
        self._verify()
        return self._result(name, rows)

    def journey(self, journey_id, purpose):
        check(purpose == 'development planning only', 'PROHIBITED_USE', 'Journey planning purpose required')
        keys('journey_contexts', [journey_id]); self._verify()
        if self._point('blocked', [journey_id]) is not None:
            self._verify(); return self._result('journey', {}, 'BLOCKED')
        context = self._point('journey_contexts', [journey_id])
        if context is None:
            self._verify(); return self._result('journey', {}, 'NOT_FOUND')
        rows = {n: [r for r in self._rows(n) if r['journey_id'] == journey_id]
                for n in ('journey_contexts','journey_features','targets','target_summaries','capacity','weekly_capacity','actions','workloads')}
        rows['competency'] = [r for r in self._rows('competency') if r['employee_id'] == context['employee_id']]
        rows['modules'] = self._rows('modules')
        self._verify()
        return self._result('journey', rows)
