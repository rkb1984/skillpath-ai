# SkillPath AI

## Enterprise Competency and Learning Planning Platform

### Academic Project

- Institution: BITS Pilani WILP
- Course: AIML ZG509 – Architecting AI Systems
- Assignment: 1

### Project Objective

Design and develop an end-to-end AI-enabled data and feature pipeline for enterprise learning, competency development, onboarding and career progression.

### Business Use Cases

1. New-hire onboarding
2. Internal promotion and career development
3. Work-stack transition and Proof of Concept assignments

### Core Capabilities

- Multi-source data ingestion
- Multi-layer data storage architecture
- Data validation and quarantine
- Privacy protection and governance
- Feature engineering and unified feature store
- Training-serving skew and data leakage prevention
- Personalized learning recommendations
- Prerequisite-aware learning scheduling
- Post-training evaluation rubrics
- Event-driven schedule recalculation
- Pipeline orchestration, versioning and observability

### Technology Stack

- Python 3.12
- Pandas
- Pydantic
- PyYAML
- Pytest
- Git
- VS Code

### Data Governance

This project uses entirely synthetic employee, competency, training and workload data. No confidential enterprise or real employee information is used.

### Project Status

Under development.

Session 1: Development environment setup completed.
- Session 2: Synthetic data generation and enterprise data
  modeling completed.

### Synthetic Dataset

- 4 employee journeys
- 20 competencies
- 5 enterprise roles
- 25 learning modules
- 25 evaluation rubric templates
- 16 prerequisite relationships
- 12 source documents
- 22 competency evidence records
- 48 weekly availability records
- 3 schedule disruption events

### Generate Synthetic Data

    python -m src.data_generation.generate_all

### Execute Integration Tests

    python -m pytest tests/test_data_generation_integration.py -v