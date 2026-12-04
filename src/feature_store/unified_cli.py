"""Explicit activation and release-pinned retrieval CLI."""
import argparse
import json
from .unified import FeatureStore, StoreError


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation', choices=['activate','describe','point','control','scan','journey'])
    p.add_argument('--feature-release-id')
    p.add_argument('--as-of')
    p.add_argument('--backend', choices=['online','offline'], default='online')
    p.add_argument('--family')
    p.add_argument('--key', nargs='+')
    p.add_argument('--purpose')
    p.add_argument('--filters', type=json.loads)
    p.add_argument('--journey-id')
    a = p.parse_args()
    store = FeatureStore()
    try:
        if a.operation == 'activate':
            result = store.activate(a.feature_release_id)
        else:
            s = store.open(release_id=a.feature_release_id, as_of=a.as_of, backend=a.backend)
            if a.operation == 'describe': result = s.describe(a.family)
            elif a.operation == 'journey': result = s.journey(a.journey_id, a.purpose)
            elif a.operation == 'scan': result = s.scan(a.family, a.purpose, a.filters)
            else: result = getattr(s, a.operation)(a.family, a.key, a.purpose)
    except StoreError as exc:
        p.exit(1, str(exc) + '\n')
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == '__main__':
    main()
