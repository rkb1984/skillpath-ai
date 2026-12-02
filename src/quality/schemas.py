
"""
SkillPath AI - Executable source data contracts.

Schema-level validation using Pydantic v2.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)


# ============================================================
# 1. REUSABLE DATA TYPES
# ============================================================

NonEmptyString = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
    ),
]

Level = Annotated[
    int,
    Field(ge=0, le=5),
]

StrictLevel = Annotated[
    int,
    Field(ge=0, le=5, strict=True),
]

Confidence = Annotated[
    float,
    Field(
        ge=0,
        le=1,
        strict=True,
        allow_inf_nan=False,
    ),
]

PositiveHours = Annotated[
    float,
    Field(gt=0, allow_inf_nan=False),
]

NonNegativeHours = Annotated[
    float,
    Field(ge=0, allow_inf_nan=False),
]

ReviewStatus = Literal[
    "APPROVED",
    "PENDING",
]


class Contract(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )


# ============================================================
# 2. MASTER DATA CONTRACTS
# ============================================================

class Employee(Contract):

    employee_id: NonEmptyString
    current_role_id: NonEmptyString
    employment_start_date: date

    shift_type: Literal[
        "DAY",
        "ROTATIONAL",
    ]


class Skill(Contract):

    skill_id: NonEmptyString
    skill_name: NonEmptyString

    category: Literal[
        "SOFTWARE",
        "AI",
        "SUPPLY_CHAIN",
        "PRODUCT",
    ]

    taxonomy_version: NonEmptyString
    minimum_level: Level
    maximum_level: Level


class Role(Contract):

    role_id: NonEmptyString
    role_name: NonEmptyString


class EmployeeJourney(Contract):

    journey_id: NonEmptyString
    employee_id: NonEmptyString

    journey_type: Literal[
        "ONBOARDING",
        "PROMOTION",
        "POC",
    ]

    target_role_id: NonEmptyString
    jd_version: NonEmptyString
    start_date: date
    target_date: date


class RoleSkill(Contract):

    role_id: NonEmptyString
    jd_version: NonEmptyString
    skill_id: NonEmptyString
    target_level: Level

    importance_weight: int = Field(gt=0)

    effective_from: date


class JDRequirement(Contract):

    skill_id: NonEmptyString
    skill_name: NonEmptyString
    target_level: Level
    weight: int = Field(gt=0)


class JobDescription(Contract):

    jd_id: NonEmptyString
    role_id: NonEmptyString
    role_name: NonEmptyString
    jd_version: NonEmptyString
    status: NonEmptyString
    effective_from: date
    available_at: AwareDatetime

    requirements: list[JDRequirement] = Field(
        min_length=1
    )


class LearningModule(Contract):

    module_id: NonEmptyString
    module_name: NonEmptyString
    duration_hours: PositiveHours
    module_version: NonEmptyString
    rubric_id: NonEmptyString
    status: NonEmptyString


class ModuleSkill(Contract):

    module_id: NonEmptyString
    skill_id: NonEmptyString
    expected_exit_level: Level


class ModulePrerequisite(Contract):

    module_id: NonEmptyString
    prerequisite_module_id: NonEmptyString


class RubricCriterion(Contract):

    criterion: NonEmptyString

    maximum_score: int = Field(
        gt=0,
        le=100,
    )


class Rubric(Contract):

    rubric_id: NonEmptyString
    module_id: NonEmptyString
    rubric_version: NonEmptyString
    status: NonEmptyString
    effective_from: date
    practical_task: NonEmptyString

    criteria: list[RubricCriterion] = Field(
        min_length=1
    )

    pass_threshold: int = Field(
        ge=0,
        le=100,
    )

    reviewer_role: NonEmptyString
    human_signoff_required: bool


# ============================================================
# 3. EVIDENCE DATA CONTRACTS
# ============================================================

class SourceDocument(Contract):

    source_id: NonEmptyString
    employee_id: NonEmptyString
    source_type: NonEmptyString
    title: NonEmptyString

    effective_at: AwareDatetime
    available_at: AwareDatetime

    file_path: NonEmptyString
    record_version: NonEmptyString


class SkillEvidence(Contract):

    evidence_id: NonEmptyString
    employee_id: NonEmptyString
    skill_id: NonEmptyString
    skill_name: NonEmptyString

    proficiency_level: StrictLevel | None

    confidence: Confidence

    source_id: NonEmptyString
    source_type: NonEmptyString

    feedback_type: Literal[
        "STRENGTH",
        "IMPROVEMENT",
        "OBSERVATION",
    ]

    evidence_text: NonEmptyString

    effective_at: AwareDatetime
    available_at: AwareDatetime

    review_status: ReviewStatus
    record_version: NonEmptyString


class AdditionalRequirement(Contract):

    requirement_id: NonEmptyString
    employee_id: NonEmptyString
    journey_id: NonEmptyString
    skill_id: NonEmptyString
    skill_name: NonEmptyString
    required_level: StrictLevel

    source_id: NonEmptyString
    requirement_type: NonEmptyString

    review_status: ReviewStatus

    effective_at: AwareDatetime
    available_at: AwareDatetime

    record_version: NonEmptyString


# ============================================================
# 4. SCHEDULING DATA CONTRACTS
# ============================================================

class Availability(Contract):

    employee_id: NonEmptyString

    week_number: int = Field(ge=1)

    week_start: date
    week_end: date

    learning_hours: NonNegativeHours

    shift_type: Literal[
        "DAY",
        "ROTATIONAL",
    ]

    available_at: AwareDatetime

    record_version: NonEmptyString


class ScheduleEvent(Contract):

    event_id: NonEmptyString
    employee_id: NonEmptyString

    event_type: Literal[
        "WORKLOAD_CHANGE",
        "AVAILABILITY_CHANGE",
    ]

    reason_category: NonEmptyString

    effective_from: date
    effective_to: date

    original_learning_hours: NonNegativeHours
    new_learning_hours: NonNegativeHours

    event_timestamp: AwareDatetime

    record_version: NonEmptyString


# ============================================================
# 5. DATASET-TO-SCHEMA REGISTRY
# ============================================================

SCHEMAS = {

    "master/employees.csv": Employee,

    "master/skills.csv": Skill,

    "master/roles.csv": Role,

    "master/employee_journeys.json": EmployeeJourney,

    "master/role_skills.csv": RoleSkill,

    "master/job_descriptions.json": JobDescription,

    "master/learning_modules.csv": LearningModule,

    "master/module_skills.csv": ModuleSkill,

    "master/module_prerequisites.csv": ModulePrerequisite,

    "master/rubrics.json": Rubric,

    "evidence/source_documents.json": SourceDocument,

    "evidence/skill_evidence.json": SkillEvidence,

    "evidence/additional_requirements.json":
        AdditionalRequirement,

    "schedules/availability.csv": Availability,

    "schedules/schedule_events.json": ScheduleEvent,
}