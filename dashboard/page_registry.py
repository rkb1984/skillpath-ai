"""Single source of truth for dashboard navigation."""

from types import MappingProxyType

from dashboard.views import (
    executive_overview,
    pipeline_control,
    data_quality,
    feature_store,
    learning_planner,
    learning_schedule,
    dynamic_replanning,
    assessment_governance,
    privacy_access,
    fairness_drift,
)


PAGE_REGISTRY = MappingProxyType({
    "Executive Overview":
        executive_overview.render,

    "Pipeline Control Center":
        pipeline_control.render,

    "Data Quality":
        data_quality.render,

    "Feature Store Explorer":
        feature_store.render,

    "Employee Learning Planner":
        learning_planner.render,

    "Learning Schedule":
        learning_schedule.render,

    "Dynamic Replanning":
        dynamic_replanning.render,

    "Assessment & Governance":
        assessment_governance.render,

    "Privacy & Access":
        privacy_access.render,

    "Fairness & Drift":
        fairness_drift.render,
})


def get_page_names():

    return list(PAGE_REGISTRY)


def get_page_renderer(page_name):

    if page_name not in PAGE_REGISTRY:

        raise ValueError(
            f"Unknown dashboard page: {page_name}"
        )

    return PAGE_REGISTRY[page_name]


def render_page(page_name):

    renderer = get_page_renderer(
        page_name
    )

    return renderer()