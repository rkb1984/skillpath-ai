"""Materialize or verify a pinned offline feature snapshot; no upstream rebuild."""
import argparse
import json
from pathlib import Path
from .offline import ROOT, SOURCE, load_source, materialize, release_id, verify_store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, default=SOURCE)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('command', choices=['build', 'verify'])
    parser.add_argument('--feature-release-id', required=True)
    args = parser.parse_args()
    rid = release_id(args.feature_release_id)
    source = args.source_root / rid
    if args.command == 'build':
        result = materialize(source, args.root)
    else:
        manifest, families = load_source(source)
        result = verify_store(args.root / rid, manifest, families)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
