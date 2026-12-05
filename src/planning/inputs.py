"""Read-only planning input assembly; never builds or activates a release."""
import json
import re
from datetime import date
from pathlib import Path
from src.features.publication import canonical, digest, registry
from src.feature_store.unified import FeatureStore, StoreError
from src.ingestion.utils import canonical_json_bytes, safe_path
from .contracts import VERSION, PlanningInput, PlanningInputError, require, validate_envelope

RUBRIC_PATH = 'master/rubrics.json'
SELECTED_PATH = 'selected_versions.json'
MODULE_PATH = 'master/learning_modules.json'
KEYS = ('module_id','rubric_id','rubric_version')


def ordered(rows):
    return sorted(rows, key=lambda r: tuple(r[k] for k in KEYS))


def read_catalog_tables(directory):
    """Static SQL, read-only connection, normalize nested JSON columns."""
    import duckdb
    with duckdb.connect(str(directory / 'analytics.duckdb'), read_only=True) as con:
        def read(table):
            result = con.execute('SELECT * FROM '+table)
            columns = [c[0] for c in result.description]
            return [dict(zip(columns,r)) for r in result.fetchall()]
        rows = read('rubrics')
        for r in rows:
            for k in ('criteria','_lineage'):
                r[k] = json.loads(r[k])
        return rows, read('selected_rubrics'), read('active_module_rubrics')


def resolve_catalog(lineage, modules, *, silver_root=Path('data/silver'),
                    release_lookup=None, table_reader=read_catalog_tables):
    if release_lookup is None:
        from src.storage.cli import get_release
        release_lookup = get_release
    directory, manifest = release_lookup(lineage['storage_release_id'])
    require(manifest['status']=='SUCCESS' and all(manifest[k]==v for k,v in lineage.items()), 'Storage lineage mismatch')
    fingerprints = manifest['silver_fingerprints']
    require(digest(canonical_json_bytes(fingerprints))==lineage['silver_content_sha256'], 'Silver fingerprint map mismatch')
    root = safe_path(Path(silver_root)/'runs',lineage['quality_run_id'])
    def verified(path):
        content = safe_path(root,path).read_bytes()
        require(digest(content)==fingerprints[path], 'Silver content mismatch: '+path)
        return json.loads(content)
    expected = verified(RUBRIC_PATH)
    selected = verified(SELECTED_PATH)['rubrics']
    master = verified(MODULE_PATH)
    actual, selections, view = table_reader(Path(directory))
    require(canonical(ordered(actual))==canonical(ordered(expected)), 'Rubric table differs from Silver')
    require(canonical(ordered(selections))==canonical(ordered(selected)), 'Selected rubric table differs from Silver')
    index = {tuple(r[k] for k in KEYS):r for r in expected}
    require(len(index)==len(expected), 'Duplicate rubric identity')
    selection = {r['module_id']:tuple(r[k] for k in KEYS) for r in selected}
    require(len(selection)==len(selected), 'Duplicate selected module')
    active = {r['module_id']:r for r in master if r['status']=='ACTIVE'}
    require(set(active)=={m['module_id'] for m in modules}, 'Active module coverage mismatch')
    require(len(active)==len(modules)==sum(r['status']=='ACTIVE' for r in master), 'Duplicate module')
    require(set(selection)==set(active), 'Selected rubric coverage mismatch')
    resolved, expected_view = [], []
    cutoff = date.fromisoformat(lineage['decision_cutoff'][:10])
    for m in modules:
        mid = m['module_id']; key = tuple(m[k] for k in KEYS)
        require(selection.get(mid)==key and key in index, 'Selected rubric mismatch')
        r = index[key]; ref = active[mid]
        require(all(ref[k]==m[k] for k in ('module_name','module_version','duration_hours','rubric_id')), 'Module catalog mismatch')
        require(r['status']=='APPROVED' and date.fromisoformat(r['effective_from'])<=cutoff, 'Rubric not eligible')
        require(r['human_signoff_required'] is True and bool(r['reviewer_role']) and bool(r['practical_task']), 'Rubric governance mismatch')
        criteria = r['criteria']
        require(isinstance(criteria,list) and bool(criteria) and all(type(c['maximum_score']) is int and c['maximum_score']>0 and bool(c['criterion']) for c in criteria), 'Invalid criteria')
        require(sum(c['maximum_score'] for c in criteria)==100, 'Rubric score total must be 100')
        require(type(r['pass_threshold']) is int and 0<r['pass_threshold']<=100, 'Invalid threshold')
        require(r['_lineage']['bronze_snapshot_id']==lineage['bronze_snapshot_id'], 'Rubric source lineage mismatch')
        resolved.append(r)
        expected_view.append(dict(module_id=mid,module_name=ref['module_name'],duration_hours=ref['duration_hours'],
            **{k:r[k] for k in ('rubric_id','rubric_version','pass_threshold','reviewer_role','practical_task')}))
    # Compare numeric values semantically here (Arrow can represent integral hours as float).
    require(ordered(view)==ordered(expected_view), 'Active rubric view mismatch')
    return ordered(resolved)


def load_planning_input(release_id, journey_id, *, backend='online', store=None, catalog=resolve_catalog):
    """Return an immutable status envelope; no catalog read for blocked/missing journeys."""
    require(type(release_id) is str and re.fullmatch(r'FEAT_[0-9a-f]{64}', release_id), 'Explicit valid release required')
    require(backend in ('online','offline'), 'Unsupported backend')
    require(type(journey_id) is str and bool(journey_id), 'Explicit journey required')
    session = (FeatureStore() if store is None else store).open(release_id=release_id, backend=backend)
    try:
        result = session.journey(journey_id, 'development planning only')
        validate_envelope(result, release_id, journey_id)
        rubrics = []
        if result['status']=='OK':
            rubrics = catalog(json.loads(canonical(result['lineage'])),
                              json.loads(canonical(result['rows']['modules'])))
            require(canonical(session.journey(journey_id,'development planning only'))==canonical(result), 'Pinned context changed')
        rows = result['rows']
        if rows:
            rows = {n:sorted(rs,key=lambda r:tuple(r[k] for k in registry()[n]['primary_key'])) for n,rs in rows.items()}
        payload = dict(result, rows=rows, journey_id=journey_id, contract_version=VERSION,
                       rubrics=rubrics, rubric_content_sha256=digest(canonical(rubrics)) if result['status']=='OK' else None)
        return PlanningInput(canonical(payload))
    except (PlanningInputError, StoreError):
        raise
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
        raise PlanningInputError('Invalid or unavailable planning input') from exc
