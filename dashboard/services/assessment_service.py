"""Read-only inspection of governed assessment specifications."""

from hashlib import sha256

from src.features.publication import canonical

from dashboard.services.replanning_service import (
    load_revision_inventory,
)


class AssessmentError(ValueError):
    """Invalid or inconsistent assessment specification."""


def require(condition, message):

    if not condition:

        raise AssessmentError(message)


def fingerprint(value):

    return sha256(
        canonical(value)
    ).hexdigest()


def load_assessment_inventory(context):

    """Retrieve assessment specifications for persisted revisions."""

    revisions = load_revision_inventory(
        context
    )

    inventory = []

    for revision in revisions:

        content = revision["content"]

        envelope = content["evaluation"]

        evaluation = envelope["evaluation"]

        require(
            fingerprint(evaluation)
            == envelope["evaluation_sha256"],
            "Evaluation specification fingerprint mismatch.",
        )

        require(
            evaluation["journey_id"]
            == revision["journey_id"],
            "Evaluation journey mismatch.",
        )

        require(
            evaluation["employee_id"]
            == revision["employee_id"],
            "Evaluation employee mismatch.",
        )

        require(
            envelope["feature_release_id"]
            == context.feature_release_id,
            "Assessment feature release mismatch.",
        )

        require(
            envelope["decision_cutoff"]
            == context.decision_cutoff,
            "Assessment decision cutoff mismatch.",
        )

        record = {
            "journey_id":
                revision["journey_id"],

            "employee_id":
                revision["employee_id"],

            "revision_id":
                revision["revision_id"],

            "version":
                revision["version"],

            "review_status":
                revision["review_status"],

            "evaluation_sha256":
                envelope["evaluation_sha256"],

            "evaluation":
                evaluation,

            "selected_modules":
                content["recommendation"][
                    "decision"
                ]["selected_modules"],

            "feature_release_id":
                envelope["feature_release_id"],

            "decision_cutoff":
                envelope["decision_cutoff"],
        }

        validate_assessment_specification(
            record
        )

        inventory.append(record)

    return inventory


def select_assessment_record(
    inventory,
    journey_id,
    revision_id=None,
):

    matches = [
        row for row in inventory

        if row["journey_id"] == journey_id

        and (
            revision_id is None
            or row["revision_id"] == revision_id
        )
    ]

    require(
        bool(matches),
        "Assessment specification unavailable.",
    )

    if revision_id is not None:

        require(
            len(matches) == 1,
            "Ambiguous revision identity.",
        )

        return matches[0]

    return max(
        matches,
        key=lambda row: row["version"],
    )


def validate_rubric_specification(rubric):

    require(
        rubric["status"] == "APPROVED",
        "Rubric is not approved.",
    )

    require(
        rubric["human_signoff_required"] is True,
        "Human sign-off requirement missing.",
    )

    criteria = rubric["criteria"]

    require(
        isinstance(criteria, list)
        and bool(criteria),
        "Rubric criteria missing.",
    )

    names = [
        row["criterion"].strip().casefold()
        for row in criteria
    ]

    require(
        len(names) == len(set(names)),
        "Duplicate rubric criteria.",
    )

    require(
        all(
            type(row["maximum_score"]) is int
            and row["maximum_score"] > 0

            for row in criteria
        ),
        "Invalid rubric maximum score.",
    )

    require(
        sum(
            row["maximum_score"]
            for row in criteria
        ) == 100,
        "Rubric maximum score must total 100.",
    )

    require(
        type(rubric["pass_threshold"]) is int
        and 1 <= rubric["pass_threshold"] <= 100,
        "Invalid assessment threshold.",
    )

    require(
        bool(rubric["reviewer_role"].strip()),
        "Required reviewer role missing.",
    )

    return True


def validate_assessment_specification(record):

    evaluation = record["evaluation"]

    modules = evaluation["module_evaluations"]

    diagnostics = evaluation[
        "independent_assessments"
    ]

    catalogue = {
        row["module_id"]: row

        for row in record["selected_modules"]
    }

    require(
        len(catalogue) == len(
            record["selected_modules"]
        ),
        "Duplicate selected modules.",
    )

    require(
        len(modules) == len(catalogue),
        "Module evaluation inventory mismatch.",
    )

    evaluation_ids = [
        row["evaluation_id"]

        for row in modules + diagnostics
    ]

    require(
        len(evaluation_ids)
        == len(set(evaluation_ids)),
        "Duplicate evaluation identities.",
    )

    require(
        evaluation["unknown_effort_count"]
        == len(modules) + len(diagnostics),
        "Unknown assessment effort mismatch.",
    )

    require(
        evaluation["duration_policy"]
        == "UNKNOWN_UNTIL_APPROVED",
        "Unexpected assessment duration policy.",
    )

    require(
        evaluation["schedule_feasibility"]
        == "NOT_EVALUATED",
        "Evaluation specification claims schedule feasibility.",
    )

    for row in modules:

        module = catalogue[
            row["module_id"]
        ]

        require(
            row["evaluation_id"]
            == "MODULE:" + row["module_id"],
            "Module evaluation identity mismatch.",
        )

        require(
            row["sequence"] == module["sequence"],
            "Evaluation sequence mismatch.",
        )

        require(
            row["module_version"]
            == module["module_version"],
            "Evaluation module version mismatch.",
        )

        rubric = row["rubric"]

        validate_rubric_specification(
            rubric
        )

        require(
            fingerprint(rubric)
            == row["rubric_sha256"],
            "Rubric fingerprint mismatch.",
        )

        require(
            rubric["module_id"]
            == row["module_id"],
            "Rubric module mismatch.",
        )

        require(
            rubric["rubric_id"]
            == module["rubric_id"],
            "Rubric identity mismatch.",
        )

        require(
            rubric["rubric_version"]
            == module["rubric_version"],
            "Rubric version mismatch.",
        )

        expected_gates = [
            "MODULE:" + module_id

            for module_id in module[
                "direct_prerequisite_ids"
            ]
        ]

        require(
            row["prerequisite_pass_evaluation_ids"]
            == expected_gates,
            "Prerequisite evaluation gate mismatch.",
        )

        expected_progression = (
            "AWAITING_PREREQUISITE_SIGNOFF"

            if expected_gates

            else "NO_PREREQUISITE_GATE"
        )

        require(
            row["learning_progression_status"]
            == expected_progression,
            "Learning progression state mismatch.",
        )

        require(
            row["gate_policy"]
            == "HUMAN_SIGNED_PASS_REQUIRED",
            "Human-signed progression gate missing.",
        )

        require(
            row["conditional_planning_allowed"]
            is True,
            "Conditional planning contract mismatch.",
        )

        require(
            row["requires_learning_completion"]
            is True,
            "Learning completion requirement missing.",
        )

        require(
            row["review_status"] == "NOT_STARTED",
            "Unexpected assessment result state.",
        )

        require(
            row["reviewer_assignment_status"]
            == "UNASSIGNED",
            "Unexpected reviewer assignment.",
        )

    for row in diagnostics:

        require(
            row["evaluation_id"]
            == "SKILL:" + row["requirement"]["skill_id"],
            "Independent assessment identity mismatch.",
        )

        require(
            row["requirement"]["proficiency"]
            is None,
            "Independent assessment must preserve unknown proficiency.",
        )

        require(
            row["review_status"]
            == "DESIGN_REQUIRED",
            "Unexpected independent assessment status.",
        )

        require(
            row["rubric"] is None,
            "Independent assessment has an invented rubric.",
        )

        require(
            row["reviewer_role"] is None,
            "Independent assessment reviewer role unexpectedly assigned.",
        )

        require(
            row["human_signoff_required"]
            is True,
            "Independent assessment sign-off requirement missing.",
        )

        require(
            row["conditional_planning_allowed"]
            is False,
            "Independent assessment incorrectly scheduled.",
        )

    for row in modules + diagnostics:

        require(
            row["assessment_duration_hours"]
            is None,
            "Unknown assessment effort converted to a known value.",
        )

        require(
            row["score"] is None,
            "Assessment specification contains a score.",
        )

        require(
            row["signoff"] is None,
            "Assessment specification contains a sign-off.",
        )

        require(
            row["eligible_for_execution"]
            is False,
            "Unauthorized assessment execution.",
        )

    return {
        "journey_id":
            record["journey_id"],

        "evaluation_integrity":
            "PASS",

        "rubric_integrity":
            "PASS",

        "prerequisite_integrity":
            "PASS",

        "assessment_governance":
            "PASS",

        "unknown_effort_preserved":
            True,
    }

def build_assessment_summary(record):

    evaluation = record["evaluation"]

    modules = evaluation[
        "module_evaluations"
    ]

    diagnostics = evaluation[
        "independent_assessments"
    ]

    return {
        "journey_id":
            record["journey_id"],

        "employee_id":
            record["employee_id"],

        "revision_id":
            record["revision_id"],

        "revision_version":
            record["version"],

        "plan_review_status":
            record["review_status"],

        "module_evaluations":
            len(modules),

        "independent_assessments":
            len(diagnostics),

        "total_assessment_activities":
            len(modules) + len(diagnostics),

        "prerequisite_gated_modules":
            sum(
                bool(
                    row["prerequisite_pass_evaluation_ids"]
                )

                for row in modules
            ),

        "prerequisite_gate_count":
            sum(
                len(
                    row["prerequisite_pass_evaluation_ids"]
                )

                for row in modules
            ),

        "unknown_effort_count":
            evaluation["unknown_effort_count"],

        "known_assessment_duration_hours":
            evaluation["assessment_duration_hours"],

        "reviewers_assigned":
            sum(
                row["reviewer_assignment_status"]
                != "UNASSIGNED"

                for row in modules + diagnostics
            ),

        "recorded_scores":
            sum(
                row["score"] is not None

                for row in modules + diagnostics
            ),

        "recorded_signoffs":
            sum(
                row["signoff"] is not None

                for row in modules + diagnostics
            ),

        "executable_assessments":
            sum(
                row["eligible_for_execution"]

                for row in modules + diagnostics
            ),

        "duration_policy":
            evaluation["duration_policy"],

        "prerequisite_policy":
            evaluation["prerequisite_policy"],

        "evaluation_sha256":
            record["evaluation_sha256"],
    }


def build_portfolio_assessment_summary(
    inventory,
):

    journeys = sorted({
        row["journey_id"]

        for row in inventory
    })

    rows = [
        build_assessment_summary(
            select_assessment_record(
                inventory,
                journey,
            )
        )

        for journey in journeys
    ]

    fields = (
        "module_evaluations",

        "independent_assessments",

        "total_assessment_activities",

        "prerequisite_gated_modules",

        "prerequisite_gate_count",

        "unknown_effort_count",

        "reviewers_assigned",

        "recorded_scores",

        "recorded_signoffs",

        "executable_assessments",
    )

    result = {
        field: sum(
            row[field]

            for row in rows
        )

        for field in fields
    }

    result["journey_count"] = len(rows)

    result["journeys"] = rows

    return result

def build_module_evaluation_records(
    record,
):

    catalogue = {
        row["module_id"]: row

        for row in record["selected_modules"]
    }

    result = []

    for row in record[
        "evaluation"
    ]["module_evaluations"]:

        module = catalogue[
            row["module_id"]
        ]

        rubric = row["rubric"]

        result.append(
            {
                "evaluation_id":
                    row["evaluation_id"],

                "module_id":
                    row["module_id"],

                "module_name":
                    module["module_name"],

                "sequence":
                    row["sequence"],

                "module_version":
                    row["module_version"],

                "rubric_id":
                    rubric["rubric_id"],

                "rubric_version":
                    rubric["rubric_version"],

                "pass_threshold":
                    rubric["pass_threshold"],

                "reviewer_role":
                    rubric["reviewer_role"],

                "reviewer_assignment_status":
                    row["reviewer_assignment_status"],

                "review_status":
                    row["review_status"],

                "learning_progression_status":
                    row["learning_progression_status"],

                "prerequisite_gate_count":
                    len(
                        row["prerequisite_pass_evaluation_ids"]
                    ),

                "assessment_duration_hours":
                    row["assessment_duration_hours"],

                "score":
                    row["score"],

                "signoff":
                    row["signoff"],

                "eligible_for_execution":
                    row["eligible_for_execution"],

                "human_signoff_required":
                    rubric["human_signoff_required"],

                "practical_task":
                    rubric["practical_task"],
            }
        )

    return result


def select_module_evaluation(
    record,
    module_id,
):

    matches = [
        row

        for row in record[
            "evaluation"
        ]["module_evaluations"]

        if row["module_id"] == module_id
    ]

    require(
        len(matches) == 1,
        "Module evaluation unavailable or ambiguous.",
    )

    return matches[0]

def build_prerequisite_gate_records(
    record,
):

    modules = record[
        "evaluation"
    ]["module_evaluations"]

    catalogue = {
        row["module_id"]: row["module_name"]

        for row in record["selected_modules"]
    }

    index = {
        row["evaluation_id"]: row

        for row in modules
    }

    records = []

    for dependent in modules:

        for prerequisite_id in dependent[
            "prerequisite_pass_evaluation_ids"
        ]:

            require(
                prerequisite_id in index,
                "Prerequisite evaluation missing.",
            )

            prerequisite = index[
                prerequisite_id
            ]

            require(
                prerequisite["sequence"]
                < dependent["sequence"],
                "Invalid prerequisite evaluation sequence.",
            )

            records.append(
                {
                    "prerequisite_module_id":
                        prerequisite["module_id"],

                    "prerequisite_module_name":
                        catalogue[
                            prerequisite["module_id"]
                        ],

                    "prerequisite_evaluation_id":
                        prerequisite_id,

                    "dependent_module_id":
                        dependent["module_id"],

                    "dependent_module_name":
                        catalogue[
                            dependent["module_id"]
                        ],

                    "dependent_evaluation_id":
                        dependent["evaluation_id"],

                    "required_gate":
                        dependent["gate_policy"],

                    "prerequisite_review_status":
                        prerequisite["review_status"],

                    "prerequisite_score":
                        prerequisite["score"],

                    "prerequisite_signoff":
                        prerequisite["signoff"],

                    "dependent_progression_status":
                        dependent[
                            "learning_progression_status"
                        ],

                    "conditional_planning_allowed":
                        dependent[
                            "conditional_planning_allowed"
                        ],

                    "eligible_for_execution":
                        dependent[
                            "eligible_for_execution"
                        ],
                }
            )

    return records

def build_diagnostic_records(record):

    result = []

    for row in record[
        "evaluation"
    ]["independent_assessments"]:

        requirement = row["requirement"]

        result.append(
            {
                "evaluation_id":
                    row["evaluation_id"],

                "skill_id":
                    requirement["skill_id"],

                "skill_name":
                    requirement["skill_name"],

                "target_level":
                    requirement["target_level"],

                "current_proficiency":
                    requirement["proficiency"],

                "candidate_module_ids":
                    requirement["candidate_module_ids"],

                "incidental_selected_module_ids":
                    row["incidental_selected_module_ids"],

                "design_reason":
                    row["design_reason"],

                "review_status":
                    row["review_status"],

                "reviewer_role":
                    row["reviewer_role"],

                "reviewer_assignment_status":
                    row["reviewer_assignment_status"],

                "assessment_duration_hours":
                    row["assessment_duration_hours"],

                "score":
                    row["score"],

                "signoff":
                    row["signoff"],

                "eligible_for_execution":
                    row["eligible_for_execution"],
            }
        )

    return result

def calculate_illustrative_score(
    rubric,
    awarded_points,
):

    """Calculate a hypothetical rubric score.

    This does not record an assessment result,
    infer a pass, create a sign-off or unlock
    learning progression.
    """

    validate_rubric_specification(
        rubric
    )

    criteria = rubric["criteria"]

    expected = {
        row["criterion"]

        for row in criteria
    }

    require(
        set(awarded_points) == expected,
        "One hypothetical score is required per criterion.",
    )

    records = []

    for criterion in criteria:

        name = criterion["criterion"]

        maximum = criterion[
            "maximum_score"
        ]

        points = awarded_points[name]

        require(
            type(points) is int
            and 0 <= points <= maximum,
            f"Invalid hypothetical score for {name}.",
        )

        records.append(
            {
                "criterion": name,

                "maximum_score": maximum,

                "hypothetical_awarded_points":
                    points,
            }
        )

    total = sum(
        row["hypothetical_awarded_points"]

        for row in records
    )

    threshold = rubric[
        "pass_threshold"
    ]

    return {
        "execution_mode":
            "ILLUSTRATIVE_SCORE_CALCULATION",

        "rubric_id":
            rubric["rubric_id"],

        "rubric_version":
            rubric["rubric_version"],

        "total_score":
            total,

        "maximum_score":
            100,

        "pass_threshold":
            threshold,

        "numerical_threshold_met":
            total >= threshold,

        "human_signoff_required":
            True,

        "assessment_pass_inferred":
            False,

        "result_persisted":
            False,

        "progression_authorized":
            False,

        "criteria":
            records,
    }

