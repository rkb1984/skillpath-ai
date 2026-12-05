"""Consumer contract for a verified, explicitly pinned planning snapshot."""
import json
from datetime import date, datetime, timezone
import re
from dataclasses import dataclass
from src.features.publication import digest, validate
from src.feature_store.unified import instant

VERSION = '1.0.0'
LINEAGE = {'storage_release_id', 'quality_run_id', 'bronze_snapshot_id',
           'dataset_version', 'quality_version', 'storage_version',
           'decision_cutoff', 'silver_content_sha256'}
VERSIONS = dict.fromkeys(('publication', 'competency', 'target', 'journey', 'planning'), '1.0.0')
FAMILIES = {'competency', 'targets', 'target_summaries', 'journey_features',
            'journey_contexts', 'capacity', 'weekly_capacity', 'modules', 'actions', 'workloads'}

class PlanningInputError(ValueError):
    """Invalid consumer contract; no partial planning input is returned."""


def require(condition, message):
    if not condition:
        raise PlanningInputError(message)


def validate_envelope(result, rid, journey_id):
    require(set(result) == {'feature_release_id','decision_cutoff','activated_at',
            'selection_mode','as_of','lineage','versions','family','status','rows'}, 'Envelope schema')
    require(re.fullmatch(r'FEAT_[0-9a-f]{64}', rid) and result['feature_release_id'] == rid, 'Feature identity')
    require(result['family'] == 'journey' and result['selection_mode'] == 'SNAPSHOT_REPLAY'
            and result['as_of'] is None, 'Selection contract')
    lineage = result['lineage']
    require(set(lineage) == LINEAGE and all(type(v) is str and v for v in lineage.values()), 'Lineage schema')
    for k, pattern in [('storage_release_id',r'STORE_[0-9a-f]{32}'), ('quality_run_id',r'QUALITY_[0-9a-f]{32}'),
                       ('bronze_snapshot_id',r'SNAP_[0-9a-f]{64}'), ('silver_content_sha256',r'[0-9a-f]{64}')]:
        require(re.fullmatch(pattern,lineage[k]), 'Lineage identity: '+k)
    require(lineage['dataset_version']=='1.0.0' and lineage['storage_version']=='1.0.0'
            and lineage['quality_version']=='1.0.1' and result['versions']==VERSIONS, 'Unsupported version')
    require(result['decision_cutoff']==lineage['decision_cutoff'], 'Cutoff mismatch')
    instant(result['decision_cutoff'])
    require(instant(result['activated_at']) <= datetime.now(timezone.utc), 'Future activation')
    rows = result['rows']
    if result['status'] in ('BLOCKED','NOT_FOUND'):
        require(rows == {}, 'Ineligible journey contains data')
        return
    require(result['status']=='OK' and set(rows)==FAMILIES, 'Family or status mismatch')
    require(all(isinstance(rs,list) for rs in rows.values()), 'Expected family row lists')
    require(all(rows[n] for n in ('competency','targets','journey_features','modules')), 'Missing required feature rows')
    require(len(rows['journey_contexts'])==1, 'Expected one journey')
    ctx = rows['journey_contexts'][0]
    require(ctx['journey_id']==journey_id, 'Journey mismatch')
    require(all(r['employee_id']==ctx['employee_id'] for r in rows['competency']), 'Employee mismatch')
    for n in ('target_summaries','capacity','workloads'):
        require(len(rows[n])==1, 'Missing or duplicate '+n)
    # Reuse producer semantic validation on the authorized one-journey projection.
    # Empty control families here do not establish release-wide governance;
    # the verified Session.journey boundary enforces that before returning rows.
    validate(dict(rows, pending=[], blocked=[]), lineage)
    cutoff = instant(result['decision_cutoff'])
    local_day = date.fromisoformat(result['decision_cutoff'][:10])
    require(ctx['journey_type'] in ('ONBOARDING','PROMOTION','POC'), 'Unsupported journey type')
    require(all(r['journey_type']==ctx['journey_type'] for r in rows['journey_features']), 'Journey type mismatch')
    require(ctx['development_count']==sum(r['development_action']=='DEVELOP' for r in rows['actions'])
            and ctx['assessment_count']==sum(r['development_action']=='ASSESS' for r in rows['actions']), 'Action count mismatch')
    for target in rows['targets']:
        formal = target['formal_lineage']
        if formal is not None:
            require((formal['target_role_id'],formal['jd_version'],formal['journey_type']) ==
                    (ctx['target_role_id'],ctx['target_jd_version'],ctx['journey_type']), 'Target JD mismatch')
            require(date.fromisoformat(formal['effective_from'])<=local_day
                    and instant(formal['jd_available_at'])<=cutoff, 'Future JD')
    for brief in ctx['poc_brief_lineage']:
        require(instant(brief['effective_at'])<=instant(brief['available_at'])<=cutoff, 'Future PoC brief')


@dataclass(frozen=True)
class PlanningInput:
    """Immutable canonical bytes; callers receive fresh copies, never shared state."""
    content: bytes

    @property
    def fingerprint(self):
        return digest(self.content)

    def as_dict(self):
        return json.loads(self.content)
