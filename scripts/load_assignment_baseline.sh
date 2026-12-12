#!/usr/bin/env bash

# SkillPath AI
# Historical Assignment I regression test context.
# Requires the original runtime artifacts to exist locally.
# Usage: source scripts/load_assignment_baseline.sh

export BRONZE_SNAPSHOT_ID="SNAP_cc3805bc7fdb8e71cf1ddab5f6281ef6e90b1c23e76d32dddc3a3a736663cad8"

export QUALITY_RUN_ID="QUALITY_2188e053951d4ee789ff70c5f833b8e7"

export STORAGE_RELEASE_ID="STORE_a453331d11764925875a739924825ab0"

export FEATURE_RELEASE_ID="FEAT_698ac7f04f6d5f3d8c79f2cdd737194a2aa9490daef23fcb0c2a2c38acf1d05d"

export DECISION_CUTOFF="2026-12-07T09:00:00+05:30"

echo "SkillPath AI assignment baseline loaded."
echo "Quality run:     $QUALITY_RUN_ID"
echo "Storage release: $STORAGE_RELEASE_ID"
echo "Feature release: $FEATURE_RELEASE_ID"
echo "Decision cutoff: $DECISION_CUTOFF"
