"""Compare versioned feature records by registered business keys."""

from src.features.publication import canonical, registry


def compare_family(name, baseline, candidate):
    keys = registry()[name]["primary_key"]

    def index(rows):
        result = {}

        for row in rows:
            key = tuple(row[k] for k in keys)

            if key in result:
                raise ValueError("Duplicate business key")

            result[key] = row

        return result

    before = index(baseline)
    after = index(candidate)

    added = set(after) - set(before)
    removed = set(before) - set(after)
    common = set(before) & set(after)

    changed = {
        key for key in common
        if canonical(before[key]) != canonical(after[key])
    }

    changed_fields = {}

    for key in changed:
        old = before[key]
        new = after[key]

        for field in set(old) | set(new):
            if (
                field not in old
                or field not in new
                or canonical(old[field]) != canonical(new[field])
            ):
                changed_fields[field] = (
                    changed_fields.get(field, 0) + 1
                )

    affected = len(added) + len(removed) + len(changed)
    population = len(set(before) | set(after))

    return {
        "family": name,
        "baseline_records": len(before),
        "candidate_records": len(after),
        "added_records": len(added),
        "removed_records": len(removed),
        "changed_records": len(changed),
        "unchanged_records": len(common - changed),
        "changed_fields": dict(sorted(changed_fields.items())),
        "affected_records": affected,
        "affected_record_pct": (
            round(100 * affected / population, 4)
            if population else 0.0
        ),
        "drift_detected": affected > 0,
    }


def compare_releases(baseline, candidate):
    expected = set(registry())

    if set(baseline) != expected or set(candidate) != expected:
        raise ValueError("Feature family inventory mismatch")

    reports = [
        compare_family(name, baseline[name], candidate[name])
        for name in sorted(expected)
    ]

    return {
        "families_compared": len(reports),
        "baseline_records": sum(
            r["baseline_records"] for r in reports
        ),
        "candidate_records": sum(
            r["candidate_records"] for r in reports
        ),
        "affected_records": sum(
            r["affected_records"] for r in reports
        ),
        "drifted_families": [
            r["family"] for r in reports
            if r["drift_detected"]
        ],
        "drift_detected": any(
            r["drift_detected"] for r in reports
        ),
        "families": reports,
    }
