
"""
SkillPath AI - Cross-dataset business validation rules.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from graphlib import TopologicalSorter, CycleError


class MasterDataError(ValueError):

    """Critical master-data integrity failure."""

    pass


def require(condition, rule, message):

    if not condition:

        raise MasterDataError(
            f"{rule}: {message}"
        )


def timestamp(value):

    return datetime.fromisoformat(value)


def temporal_issues(row):

    issues = []

    if timestamp(row["available_at"]) < timestamp(
        row["effective_at"]
    ):

        issues.append("DQ013")

    return issues


def is_future(row, cutoff):

    return (

        timestamp(row["effective_at"]) > cutoff

        or timestamp(row["available_at"]) > cutoff

    )


def version_key(version):

    """
    Compare numeric dotted versions.

    Example: 1.10 is newer than 1.2.
    """

    return tuple(

        int(part)

        for part in version.split(".")

    )


def newest_version(rows, version_field):

    return max(

        rows,

        key=lambda row: (

            row["effective_from"],

            version_key(row[version_field]),

        ),

    )


# ============================================================
# MASTER DATA INTEGRITY
# ============================================================

def validate_master(master, cutoff):

    """
    Validate critical master relationships.

    Failure prevents publication of a Silver dataset.
    """

    employees = {

        row["employee_id"]: row

        for row in master["employees"]

    }

    skills = {

        row["skill_id"]: row

        for row in master["skills"]

    }

    roles = {

        row["role_id"]: row

        for row in master["roles"]

    }

    modules = {

        row["module_id"]: row

        for row in master["learning_modules"]

    }

    descriptions = master["job_descriptions"]

    as_of_date = cutoff.date().isoformat()

    require(
        bool(employees and skills and roles and modules),
        "DQ001",
        "Mandatory master datasets cannot be empty",
    )

    require(

        len({
            row["skill_name"] for row in skills.values()
        }) == len(skills),

        "DQ010",

        "Duplicate competency names",

    )

    for skill in skills.values():

        require(

            skill["minimum_level"] == 0
            and skill["maximum_level"] == 5,

            "DQ003",

            "Unexpected competency scale",

        )

    for row in employees.values():

        require(

            row["current_role_id"] in roles,

            "DQ005",

            "Unknown employee role",

        )

    # Validate JD definitions and competency references.

    current_jds = {}

    for row in descriptions:

        role_id = row["role_id"]

        require(
            role_id in roles,
            "DQ005",
            "Unknown JD role",
        )

        require(

            row["role_name"] == roles[role_id]["role_name"],

            "DQ011",

            "JD role name mismatch",

        )

        seen_skills = set()

        for item in row["requirements"]:

            skill_id = item["skill_id"]

            require(
                skill_id in skills,
                "DQ005",
                "Unknown JD competency",
            )

            require(

                item["skill_name"]
                == skills[skill_id]["skill_name"],

                "DQ011",

                "JD competency name mismatch",

            )

            require(
                skill_id not in seen_skills,
                "DQ010",
                "Duplicate JD competency",
            )

            seen_skills.add(skill_id)

    for role_id in roles:

        candidates = [

            row

            for row in descriptions

            if row["role_id"] == role_id

            and row["status"] == "APPROVED"

            and row["effective_from"] <= as_of_date

            and timestamp(row["available_at"]) <= cutoff

        ]

        if candidates:

            current_jds[role_id] = newest_version(
                candidates,
                "jd_version",
            )

    # Validate JD and role-competency matrix agreement.

    jd_keys = {

        (row["role_id"], row["jd_version"])

        for row in descriptions

    }

    for row in master["role_skills"]:

        require(

            row["skill_id"] in skills

            and (
                row["role_id"],
                row["jd_version"],
            ) in jd_keys,

            "DQ005",

            "Invalid role competency reference",

        )

    for role_id, jd in current_jds.items():

        jd_mapping = {

            (
                item["skill_id"],
                item["target_level"],
                item["weight"],
            )

            for item in jd["requirements"]

        }

        matrix_mapping = {

            (
                row["skill_id"],
                row["target_level"],
                row["importance_weight"],
            )

            for row in master["role_skills"]

            if row["role_id"] == role_id

            and row["jd_version"] == jd["jd_version"]

            and row["effective_from"] <= as_of_date

        }

        require(

            jd_mapping == matrix_mapping,

            "DQ011",

            "JD and role competency matrix disagree",

        )

    # Validate the learning catalogue and rubrics.

    active_rubrics = {}

    for module_id, module in modules.items():

        if module["status"] != "ACTIVE":

            continue

        candidates = [

            rubric

            for rubric in master["rubrics"]

            if rubric["rubric_id"] == module["rubric_id"]

            and rubric["module_id"] == module_id

            and rubric["status"] == "APPROVED"

            and rubric["effective_from"] <= as_of_date

        ]

        require(

            bool(candidates),

            "DQ015",

            "Active module has no approved effective rubric",

        )

        rubric = newest_version(
            candidates,
            "rubric_version",
        )

        total = sum(

            item["maximum_score"]

            for item in rubric["criteria"]

        )

        require(

            total == 100

            and rubric["human_signoff_required"],

            "DQ015",

            "Invalid rubric scoring or approval policy",

        )

        active_rubrics[module_id] = rubric

    for rubric in master["rubrics"]:

        require(

            rubric["module_id"] in modules,

            "DQ005",

            "Unknown rubric module",

        )

    for row in master["module_skills"]:

        require(

            row["module_id"] in modules

            and row["skill_id"] in skills,

            "DQ005",

            "Invalid module competency mapping",

        )

    mapped_modules = {

        row["module_id"]

        for row in master["module_skills"]

    }

    require(

        set(active_rubrics) <= mapped_modules,

        "DQ005",

        "Active module has no competency mapping",

    )

    # Detect circular learning dependencies.

    graph = TopologicalSorter()

    for module_id in modules:

        graph.add(module_id)

    for row in master["module_prerequisites"]:

        module = row["module_id"]

        prerequisite = row["prerequisite_module_id"]

        require(

            module in modules
            and prerequisite in modules,

            "DQ005",

            "Unknown prerequisite module",

        )

        require(

            modules[module]["status"] != "ACTIVE"
            or modules[prerequisite]["status"] == "ACTIVE",

            "DQ005",

            "Active module requires an inactive prerequisite",

        )

        graph.add(module, prerequisite)

    try:

        list(graph.static_order())

    except CycleError:

        raise MasterDataError(
            "DQ006: Circular prerequisite dependency"
        ) from None

    return {

        "employees": employees,

        "skills": skills,

        "roles": roles,

        "modules": modules,

        "current_jds": current_jds,

        "active_rubrics": active_rubrics,

    }


# ============================================================
# TRANSACTIONAL RECORD VALIDATION
# ============================================================

def journey_issues(row, context):

    issues = []

    if (

        row["employee_id"] not in context["employees"]

        or row["target_role_id"] not in context["roles"]

    ):

        issues.append("DQ005")

    jd = context["current_jds"].get(
        row["target_role_id"]
    )

    if (
        jd is None
        or jd["jd_version"] != row["jd_version"]
    ):

        issues.append("DQ002")

    if row["target_date"] < row["start_date"]:

        issues.append("DQ013")

    return issues


def competency_issues(row, context):

    issues = []

    if row["employee_id"] not in context["employees"]:

        issues.append("DQ005")

    skill = context["skills"].get(row["skill_id"])

    if skill is None:

        issues.append("DQ005")

    elif skill["skill_name"] != row["skill_name"]:

        issues.append("DQ011")

    return issues


def provenance_issues(row, documents):

    document = documents.get(row["source_id"])

    if document is None:

        return ["DQ017"]

    if (

        row["employee_id"] != document["employee_id"]

        or timestamp(row["effective_at"])
        != timestamp(document["effective_at"])

        or timestamp(row["available_at"])
        != timestamp(document["available_at"])

    ):

        return ["DQ017"]

    if (

        "source_type" in row

        and row["source_type"] != document["source_type"]

    ):

        return ["DQ017"]

    return []


def conflicting_evidence_indices(raw_records, cutoff):

    """
    Detect contradictory numerical observations for
    the same employee, skill and effective timestamp.

    Include malformed numerical observations so that
    contradictory source data is not silently ignored.

    Only observations effective and available by the cutoff
    may participate. Malformed timestamps are left to schema
    validation. This is a conservative prototype conflict rule.
    """

    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("Decision cutoff must include a timezone")

    grouped = defaultdict(list)

    for index, row in enumerate(
        raw_records,
        start=1,
    ):

        if not isinstance(row, dict):

            continue

        level = row.get("proficiency_level")

        if type(level) not in (int, float):

            continue

        try:

            effective = timestamp(
                row["effective_at"]
            )

            available = timestamp(row["available_at"])

            if (
                effective.utcoffset() is None
                or available.utcoffset() is None
                or available < effective
                or effective > cutoff
                or available > cutoff
            ):
                continue

            key = (

                row["employee_id"],

                row["skill_id"],

                effective,

            )

            grouped[key].append((index, level))

        except (KeyError, TypeError, ValueError):

            continue

    conflicts = set()

    for values in grouped.values():

        distinct_levels = {

            level for _, level in values

        }

        if len(distinct_levels) > 1:

            conflicts.update(

                index for index, _ in values

            )

    return conflicts


def availability_issues(
    row,
    context,
    planning_start,
    planning_weeks,
    cutoff,
):

    issues = []

    employee = context["employees"].get(
        row["employee_id"]
    )

    if employee is None:

        issues.append("DQ005")

    elif employee["shift_type"] != row["shift_type"]:

        issues.append("DQ009")

    week = row["week_number"]

    if not 1 <= week <= planning_weeks:

        issues.append("DQ009")

    else:

        expected_start = (

            planning_start

            + timedelta(weeks=week - 1)

        )

        expected_end = (

            expected_start

            + timedelta(days=6)

        )

        if (

            date.fromisoformat(row["week_start"])
            != expected_start

            or date.fromisoformat(row["week_end"])
            != expected_end

        ):

            issues.append("DQ009")

    if timestamp(row["available_at"]) > cutoff:

        issues.append("DQ009")

    return issues


def event_issues(row, context, availability):

    issues = []

    if row["employee_id"] not in context["employees"]:

        issues.append("DQ005")

    if (

        row["effective_from"] > row["effective_to"]

        or row["new_learning_hours"]
        > row["original_learning_hours"]

    ):

        issues.append("DQ009")

    affected = [

        item

        for item in availability

        if item["employee_id"] == row["employee_id"]

        and item["week_start"] >= row["effective_from"]

        and item["week_end"] <= row["effective_to"]

    ]

    affected.sort(
        key=lambda item: item["week_start"]
    )

    if (

        not affected

        or len(affected) * 7 != (
            date.fromisoformat(row["effective_to"])
            - date.fromisoformat(row["effective_from"])
        ).days + 1

        or affected[0]["week_start"]
        != row["effective_from"]

        or affected[-1]["week_end"]
        != row["effective_to"]

        or any(

            item["learning_hours"]
            != row["original_learning_hours"]

            for item in affected

        )

    ):

        issues.append("DQ009")

    return issues
