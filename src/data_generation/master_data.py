
from src.data_generation.common import (
    write_csv,
    write_json
)


def generate_master_data():

    # ----------------------------------------
    # 1. COMPETENCY MASTER
    # ----------------------------------------

    skill_definitions = [
        ("SK001", "Python", "SOFTWARE"),
        ("SK002", "SQL", "SOFTWARE"),
        ("SK003", "REST API Development", "SOFTWARE"),
        ("SK004", "Git and Version Control", "SOFTWARE"),
        ("SK005", "Data Engineering", "SOFTWARE"),
        ("SK006", "Software Testing", "SOFTWARE"),

        ("SK007", "ML Fundamentals", "AI"),
        ("SK008", "LLM Fundamentals", "AI"),
        ("SK009", "RAG Engineering", "AI"),
        ("SK010", "LangGraph Workflows", "AI"),
        ("SK011", "MCP Integration", "AI"),
        ("SK012", "AI Evaluation", "AI"),

        ("SK013", "Supply Planning", "SUPPLY_CHAIN"),
        ("SK014", "Demand Planning", "SUPPLY_CHAIN"),
        ("SK015", "ERP Integration", "SUPPLY_CHAIN"),
        ("SK016", "Batch Monitoring", "SUPPLY_CHAIN"),

        ("SK017", "Product Strategy", "PRODUCT"),
        ("SK018", "Stakeholder Management", "PRODUCT"),
        ("SK019", "AI System Architecture", "PRODUCT"),
        ("SK020", "AI Governance", "PRODUCT")
    ]

    skills = [
        {
            "skill_id": skill_id,
            "skill_name": name,
            "category": category,
            "taxonomy_version": "1.0",
            "minimum_level": 0,
            "maximum_level": 5
        }
        for skill_id, name, category in skill_definitions
    ]

    write_csv(skills, "master/skills.csv")

    # ----------------------------------------
    # 2. ROLE MASTER
    # ----------------------------------------

    roles = [
        {
            "role_id": "ROLE_ANALYST",
            "role_name": "Supply Chain Planning Analyst"
        },
        {
            "role_id": "ROLE_SENIOR",
            "role_name": "Senior Supply Chain Analyst"
        },
        {
            "role_id": "ROLE_PM",
            "role_name": "Digital Product Manager"
        },
        {
            "role_id": "ROLE_DEVELOPER",
            "role_name": "Python Developer"
        },
        {
            "role_id": "ROLE_AI_POC",
            "role_name": "Agentic AI PoC Engineer"
        }
    ]

    write_csv(roles, "master/roles.csv")

    # ----------------------------------------
    # 3. EMPLOYEE MASTER
    # ----------------------------------------

    employees = [
        {
            "employee_id": "EMP001",
            "current_role_id": "ROLE_ANALYST",
            "employment_start_date": "2026-11-30",
            "shift_type": "DAY"
        },
        {
            "employee_id": "EMP002",
            "current_role_id": "ROLE_SENIOR",
            "employment_start_date": "2021-06-01",
            "shift_type": "DAY"
        },
        {
            "employee_id": "EMP003",
            "current_role_id": "ROLE_DEVELOPER",
            "employment_start_date": "2023-04-01",
            "shift_type": "ROTATIONAL"
        },
        {
            "employee_id": "EMP004",
            "current_role_id": "ROLE_ANALYST",
            "employment_start_date": "2026-11-30",
            "shift_type": "DAY"
        }
    ]

    write_csv(employees, "master/employees.csv")

    # ----------------------------------------
    # 4. EMPLOYEE JOURNEYS
    # ----------------------------------------

    journeys = [
        {
            "journey_id": "J001",
            "employee_id": "EMP001",
            "journey_type": "ONBOARDING",
            "target_role_id": "ROLE_ANALYST",
            "jd_version": "1.0",
            "start_date": "2026-12-07",
            "target_date": "2027-03-01"
        },
        {
            "journey_id": "J002",
            "employee_id": "EMP002",
            "journey_type": "PROMOTION",
            "target_role_id": "ROLE_PM",
            "jd_version": "1.0",
            "start_date": "2026-12-07",
            "target_date": "2027-03-01"
        },
        {
            "journey_id": "J003",
            "employee_id": "EMP003",
            "journey_type": "POC",
            "target_role_id": "ROLE_AI_POC",
            "jd_version": "1.0",
            "start_date": "2026-12-07",
            "target_date": "2027-01-18"
        },

        # Intentionally malformed journey
        {
            "journey_id": "J004",
            "employee_id": "EMP004",
            "journey_type": "ONBOARDING",
            "target_role_id": "ROLE_ANALYST",
            "jd_version": None,
            "start_date": "2026-12-07",
            "target_date": "2027-03-01"
        }
    ]

    write_json(
        journeys,
        "master/employee_journeys.json"
    )

    # ----------------------------------------
    # 5. ROLE-COMPETENCY REQUIREMENTS
    # Format: skill_id, target_level, weight
    # ----------------------------------------

    requirements = {
        "ROLE_ANALYST": [
            ("SK001", 3, 2),
            ("SK002", 4, 3),
            ("SK005", 3, 2),
            ("SK013", 4, 3),
            ("SK015", 3, 2)
        ],

        "ROLE_SENIOR": [
            ("SK013", 4, 3),
            ("SK014", 3, 2),
            ("SK018", 3, 2)
        ],

        "ROLE_PM": [
            ("SK013", 4, 2),
            ("SK014", 3, 1),
            ("SK017", 4, 3),
            ("SK018", 4, 3),
            ("SK019", 3, 3),
            ("SK020", 3, 2)
        ],

        "ROLE_DEVELOPER": [
            ("SK001", 4, 3),
            ("SK003", 3, 3),
            ("SK004", 3, 2),
            ("SK006", 3, 2)
        ],

        "ROLE_AI_POC": [
            ("SK001", 4, 2),
            ("SK003", 3, 2),
            ("SK008", 3, 2),
            ("SK009", 3, 3),
            ("SK010", 3, 3),
            ("SK011", 3, 3),
            ("SK012", 3, 3)
        ]
    }

    role_skills = []

    for role_id, skill_list in requirements.items():
        for skill_id, level, weight in skill_list:
            role_skills.append({
                "role_id": role_id,
                "jd_version": "1.0",
                "skill_id": skill_id,
                "target_level": level,
                "importance_weight": weight,
                "effective_from": "2026-11-01"
            })

    write_csv(
        role_skills,
        "master/role_skills.csv"
    )

    # ----------------------------------------
    # 6. VERSIONED JOB DESCRIPTIONS
    # ----------------------------------------

    skill_names = {
        skill["skill_id"]: skill["skill_name"]
        for skill in skills
    }

    job_descriptions = []

    for role in roles:

        role_id = role["role_id"]

        competency_requirements = [
            {
                "skill_id": skill_id,
                "skill_name": skill_names[skill_id],
                "target_level": level,
                "weight": weight
            }
            for skill_id, level, weight
            in requirements[role_id]
        ]

        job_descriptions.append({
            "jd_id": f"JD_{role_id}",
            "role_id": role_id,
            "role_name": role["role_name"],
            "jd_version": "1.0",
            "status": "APPROVED",
            "effective_from": "2026-11-01",
            "available_at": "2026-11-01T09:00:00Z",
            "requirements": competency_requirements
        })

    write_json(
        job_descriptions,
        "master/job_descriptions.json"
    )

    # ----------------------------------------
    # 7. LEARNING MODULE CATALOGUE
    # Format:
    # ID, title, skill, exit level, hours
    # ----------------------------------------

    module_definitions = [
        ("M001", "Python Foundations",
         "SK001", 2, 4),

        ("M002", "Applied Python",
         "SK001", 3, 6),

        ("M003", "SQL Foundations",
         "SK002", 3, 4),

        ("M004", "Advanced Enterprise SQL",
         "SK002", 4, 6),

        ("M005", "REST API Development",
         "SK003", 3, 6),

        ("M006", "Git for Development Teams",
         "SK004", 3, 3),

        ("M007", "Data Pipeline Engineering",
         "SK005", 3, 6),

        ("M008", "Automated Software Testing",
         "SK006", 3, 4),

        ("M009", "Machine Learning Foundations",
         "SK007", 3, 5),

        ("M010", "LLM Fundamentals",
         "SK008", 3, 4),

        ("M011", "RAG Fundamentals",
         "SK009", 2, 4),

        ("M012", "Applied RAG Engineering",
         "SK009", 3, 6),

        ("M013", "LangGraph Foundations",
         "SK010", 2, 4),

        ("M014", "Applied Agent Workflows",
         "SK010", 3, 6),

        ("M015", "MCP Fundamentals",
         "SK011", 2, 4),

        ("M016", "MCP Tool Integration",
         "SK011", 3, 4),

        ("M017", "Agent Evaluation and Tracing",
         "SK012", 3, 4),

        ("M018", "Advanced Supply Planning",
         "SK013", 4, 6),

        ("M019", "Demand Planning Applications",
         "SK014", 3, 5),

        ("M020", "ERP Interface Troubleshooting",
         "SK015", 3, 4),

        ("M021", "Batch Monitoring Operations",
         "SK016", 3, 4),

        ("M022", "Product Strategy and Roadmaps",
         "SK017", 4, 6),

        ("M023", "Stakeholder Management",
         "SK018", 4, 4),

        ("M024", "Enterprise AI Architecture",
         "SK019", 3, 6),

        ("M025", "Responsible AI Governance",
         "SK020", 3, 4)
    ]

    modules = []
    module_skills = []
    rubrics = []

    for module_id, title, skill_id, level, hours \
            in module_definitions:

        rubric_id = f"R_{module_id}"

        modules.append({
            "module_id": module_id,
            "module_name": title,
            "duration_hours": hours,
            "module_version": "1.0",
            "rubric_id": rubric_id,
            "status": "ACTIVE"
        })

        module_skills.append({
            "module_id": module_id,
            "skill_id": skill_id,
            "expected_exit_level": level
        })

        rubrics.append({
            "rubric_id": rubric_id,
            "module_id": module_id,
            "rubric_version": "1.0",
            "status": "APPROVED",
            "effective_from": "2026-11-01",
            "practical_task": (
                f"Demonstrate {title} "
                "using a synthetic enterprise case."
            ),
            "criteria": [
                {
                    "criterion": "Functional correctness",
                    "maximum_score": 40
                },
                {
                    "criterion": "Application of concepts",
                    "maximum_score": 30
                },
                {
                    "criterion": "Quality and validation",
                    "maximum_score": 20
                },
                {
                    "criterion": "Documentation",
                    "maximum_score": 10
                }
            ],
            "pass_threshold": 80,
            "reviewer_role": (
                "DOMAIN_SME"
                if skill_id >= "SK013"
                else "TECHNICAL_SME"
            ),
            "human_signoff_required": True
        })

    write_csv(
        modules,
        "master/learning_modules.csv"
    )

    write_csv(
        module_skills,
        "master/module_skills.csv"
    )

    write_json(
        rubrics,
        "master/rubrics.json"
    )

    # ----------------------------------------
    # 8. MODULE PREREQUISITES
    # ----------------------------------------

    dependencies = [
        ("M002", "M001"),
        ("M004", "M003"),
        ("M005", "M001"),
        ("M007", "M002"),
        ("M007", "M003"),
        ("M008", "M001"),
        ("M012", "M011"),
        ("M011", "M010"),
        ("M013", "M005"),
        ("M014", "M013"),
        ("M014", "M012"),
        ("M015", "M005"),
        ("M016", "M015"),
        ("M017", "M014"),
        ("M017", "M016"),
        ("M021", "M020")
    ]

    prerequisites = [
        {
            "module_id": module_id,
            "prerequisite_module_id": prerequisite_id
        }
        for module_id, prerequisite_id in dependencies
    ]

    write_csv(
        prerequisites,
        "master/module_prerequisites.csv"
    )

    print("\nMaster data generation completed.")


if __name__ == "__main__":
    generate_master_data()