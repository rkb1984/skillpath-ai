# Session 7 — Reproducibility and closure runbook

Run from repository root with existing Python 3.12 virtual environment and installed requirements. Existing synthetic Bronze, quality, storage, feature and activated pair must be present. Do not run build or activate against the accepted release during closure. A clone alone is insufficient because generated outputs are ignored by Git.

```bash
source .venv/bin/activate
export BRONZE_SNAPSHOT_ID=SNAP_cc3805bc7fdb8e71cf1ddab5f6281ef6e90b1c23e76d32dddc3a3a736663cad8
export QUALITY_RUN_ID=QUALITY_2188e053951d4ee789ff70c5f833b8e7
export STORAGE_RELEASE_ID=STORE_a453331d11764925875a739924825ab0
export FEATURE_RELEASE_ID=FEAT_698ac7f04f6d5f3d8c79f2cdd737194a2aa9490daef23fcb0c2a2c38acf1d05d
export DECISION_CUTOFF=2026-12-07T09:00:00+05:30
python -m src.features.publication_cli verify --feature-release-id "$FEATURE_RELEASE_ID"
python -m src.feature_store.offline_cli verify --feature-release-id "$FEATURE_RELEASE_ID"
python -m src.feature_store.online_cli verify --feature-release-id "$FEATURE_RELEASE_ID"
python -m src.feature_store.audit --feature-release-id "$FEATURE_RELEASE_ID"
python -m pytest -q
```

Compare audit JSON to `docs/architecture/session7_baseline.json` exactly (semantic JSON equality), including all 34 fingerprints and activation timestamp `2026-12-04T16:05:45.768872+00:00`. Expect 304 tests with no skips. Regression fixtures use temporary outputs; the existing unified baseline test calls idempotent activation, so verify the marker exists and matches BEFORE running tests. Stop on any mismatch; never rebuild or overwrite evidence to force acceptance.

Retrieval examples (read-only):

```bash
python -m src.feature_store.unified_cli describe --feature-release-id "$FEATURE_RELEASE_ID"
python -m src.feature_store.unified_cli point --feature-release-id "$FEATURE_RELEASE_ID" --family competency --key EMP001 SK016 --purpose 'development evidence' --backend online
python -m src.feature_store.unified_cli journey --feature-release-id "$FEATURE_RELEASE_ID" --journey-id J003 --purpose 'development planning only' --backend offline
python -m src.feature_store.unified_cli control --feature-release-id "$FEATURE_RELEASE_ID" --family pending --key REQ001 --purpose 'human review only'
```

For reproducibility of a NEW physical pair from the retained source (optional, not closure), use separate temporary roots and the existing APIs. New activation time is expected; never substitute this for retained historical evidence. Run only after setting the environment above.

```bash
python - <<'PY'
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from src.feature_store import offline, online
from src.feature_store.unified import FeatureStore
from src.feature_store.audit import audit
rid = os.environ['FEATURE_RELEASE_ID']
source = offline.SOURCE.resolve()
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    offline.materialize(source / rid, root / 'offline')
    online.materialize(source / rid, root / 'online')
    store = FeatureStore(source, root / 'offline', root / 'online', root / 'active')
    store.activate(rid)
    result = audit(store, rid)
    assert result['total_records'] == 202 and result['status'] == 'PASS'
    print('Isolated reproduction PASS (new activation; not historical replay)')
PY
```

## Git release procedure

Review docs-only staged diff; commit on `feature/unified-feature-store`, push, fetch and compare local/remote HEAD. Open PR into `main`, review changed files and available checks, merge using a merge commit (preserve checkpoint history). Do not force push or bypass branch protection. Fetch, switch to main, fast-forward only, verify feature commit is an ancestor, rerun the read-only audit and complete tests, and compare fingerprints again. Record actual PR URL, merge SHA and local test evidence outside the repository. Do not delete branch or runtime artifacts as part of closure. Final acceptance requires reported post-merge results, not just a successful push.
