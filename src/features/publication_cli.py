"""Publish or verify immutable local feature releases."""
import argparse
import json
from pathlib import Path
from .publication import publish, verify

ROOT=Path('outputs/features/releases')

def build(release_id,root=ROOT):
    from .cli import preview as competency
    from .target_cli import preview as targets
    from .journey_cli import preview as journeys
    from .planning_cli import preview as planning
    return publish(root,competency(release_id),targets(release_id),journeys(release_id),planning(release_id))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('build').add_argument('--release-id',required=True)
    sub.add_parser('verify').add_argument('--feature-release-id',required=True)
    args=parser.parse_args()
    if args.command=='build': result=build(args.release_id,args.root)
    else:
        import re
        if not re.fullmatch(r'FEAT_[0-9a-f]{64}',args.feature_release_id): raise ValueError('Invalid feature release ID')
        result=verify(args.root/args.feature_release_id)
    print(json.dumps(result,indent=2,sort_keys=True))

if __name__=='__main__': main()
