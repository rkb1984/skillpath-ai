"""Navigation registry and application routing regression tests."""

import json
import os

from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest

from dashboard.page_registry import (
    PAGE_REGISTRY,
    get_page_names,
    get_page_renderer,
)

from dashboard.services.runtime_context import (
    load_runtime_context,
)

from dashboard.services.replanning_service import (
    database_fingerprint,
)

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


PROJECT_ROOT = Path(__file__).resolve().parents[2]

APP_PATH = PROJECT_ROOT / "dashboard" / "app.py"


EXPECTED_PAGES = [
    "Executive Overview",
    "Pipeline Control Center",
    "Data Quality",
    "Feature Store Explorer",
    "Employee Learning Planner",
    "Learning Schedule",
    "Dynamic Replanning",
    "Assessment & Governance",
    "Privacy & Access",
    "Fairness & Drift",
]


EXPECTED_RENDERERS = [
    executive_overview.render,
    pipeline_control.render,
    data_quality.render,
    feature_store.render,
    learning_planner.render,
    learning_schedule.render,
    dynamic_replanning.render,
    assessment_governance.render,
    privacy_access.render,
    fairness_drift.render,
]


@pytest.fixture(scope="module")
def context():

    run_directory = os.environ.get("DEMO_RUN")

    assert run_directory, "DEMO_RUN must be configured."

    return load_runtime_context(
        Path(run_directory)
    )


def navigate(app, page_name):

    navigation = next(
        row
        for row in app.radio
        if row.label == "Navigation"
    )

    navigation.set_value(
        page_name
    ).run()

    return app


def test_registry_page_inventory():

    assert len(PAGE_REGISTRY) == 10

    assert get_page_names() == EXPECTED_PAGES

    assert len(set(get_page_names())) == 10


@pytest.mark.parametrize(
    "page_name, expected_renderer",
    list(
        zip(
            EXPECTED_PAGES,
            EXPECTED_RENDERERS,
            strict=True,
        )
    ),
)
def test_registered_renderer_identity(
    page_name,
    expected_renderer,
):

    renderer = get_page_renderer(page_name)

    assert callable(renderer)

    assert renderer is expected_renderer


def test_unknown_page_rejected():

    with pytest.raises(
        ValueError,
        match="Unknown dashboard page",
    ):

        get_page_renderer(
            "UNREGISTERED_PAGE"
        )


def test_registry_is_read_only():

    with pytest.raises(TypeError):

        PAGE_REGISTRY[
            "Executive Overview"
        ] = None


def test_navigation_options_match_registry():

    app = AppTest.from_file(
        str(APP_PATH),
        default_timeout=180,
    ).run()

    assert not app.exception

    navigation = next(
        row
        for row in app.radio
        if row.label == "Navigation"
    )

    assert navigation.options == EXPECTED_PAGES

    assert navigation.value == "Executive Overview"


@pytest.mark.parametrize(
    "page_name",
    EXPECTED_PAGES,
)
def test_page_navigation_without_runtime(page_name):

    app = AppTest.from_file(
        str(APP_PATH),
        default_timeout=180,
    ).run()

    navigate(app, page_name)

    assert not app.exception, [
        row.message
        for row in app.exception
    ]

    assert any(
        row.label == "Navigation"
        and row.value == page_name
        for row in app.radio
    )


@pytest.mark.parametrize(
    "page_name",
    EXPECTED_PAGES,
)
def test_page_navigation_with_runtime(
    context,
    page_name,
):

    before = database_fingerprint(context)

    app = AppTest.from_file(
        str(APP_PATH),
        default_timeout=180,
    ).run()

    app.session_state["active_context"] = context

    app.session_state["active_report"] = json.loads(
        context.report_path.read_text(
            encoding="utf-8"
        )
    )

    navigate(app, page_name)

    assert not app.exception, [
        row.message
        for row in app.exception
    ]

    assert any(
        row.label == "Navigation"
        and row.value == page_name
        for row in app.radio
    )

    if page_name == "Executive Overview":

        assert [
            row.label
            for row in app.tabs
        ] == executive_overview.TAB_NAMES

        assert [
            row.value
            for row in app.error
        ] == [
            (
                "J003: 25.0 hours of required learning "
                "remain unallocated. Review learning capacity, "
                "workload and target deadline."
            )
        ]

    elif page_name == "Assessment & Governance":

        assert [
            row.label
            for row in app.tabs
        ] == assessment_governance.TAB_NAMES

        assert len(app.tabs) == 8

        assert not app.error

    elif page_name == "Fairness & Drift":

        assert [
            row.label
            for row in app.tabs
        ] == fairness_drift.TAB_NAMES

        assert not app.error

    assert database_fingerprint(context) == before


def test_cross_page_runtime_preservation(context):

    before = database_fingerprint(context)

    app = AppTest.from_file(
        str(APP_PATH),
        default_timeout=180,
    ).run()

    app.session_state["active_context"] = context

    app.session_state["active_report"] = json.loads(
        context.report_path.read_text(
            encoding="utf-8"
        )
    )

    for page_name in EXPECTED_PAGES:

        navigate(app, page_name)

        assert not app.exception, (
            page_name,
            [
                row.message
                for row in app.exception
            ],
        )

        active = app.session_state["active_context"]

        assert active.feature_release_id == (
            context.feature_release_id
        )

        assert active.decision_cutoff == (
            context.decision_cutoff
        )

        assert active.run_directory == (
            context.run_directory
        )

    navigate(
        app,
        "Executive Overview",
    )

    assert [
        row.label
        for row in app.tabs
    ] == executive_overview.TAB_NAMES

    assert database_fingerprint(context) == before