"""Integration tests for the SkillPath AI Streamlit application."""

from pathlib import Path

from streamlit.testing.v1 import AppTest


APP_PATH = (
    Path(__file__).resolve().parents[2]
    / "dashboard"
    / "app.py"
)


def create_app():

    app = AppTest.from_file(
        str(APP_PATH),
        default_timeout=120,
    )

    return app.run()


def navigate(app, page):

    navigation = next(
        radio
        for radio in app.radio
        if page in radio.options
    )

    navigation.set_value(page).run()

    return app


def find_button(app, label):

    return next(
        button
        for button in app.button
        if button.label == label
    )


def test_application_launch():

    app = create_app()

    assert not app.exception


def test_navigation_available():

    app = create_app()

    expected_pages = {
        "Executive Overview",
        "Pipeline Control Center",
        "Data Quality",
        "Feature Store Explorer",
        "Employee Learning Planner",
        "Learning Schedule",
        "Dynamic Replanning",
        "Assessment & Governance",
    }

    actual_pages = set()

    for radio in app.radio:

        actual_pages.update(radio.options)

    assert expected_pages.issubset(actual_pages)


def test_pipeline_control_page():

    app = create_app()

    navigate(
        app,
        "Pipeline Control Center",
    )

    assert not app.exception

    assert any(
        title.value == "Pipeline Control Center"
        for title in app.title
    )


def test_pipeline_controls_available():

    app = create_app()

    navigate(
        app,
        "Pipeline Control Center",
    )

    labels = {
        button.label
        for button in app.button
    }

    assert "Run End-to-End Pipeline" in labels

    assert "Clear Active Context" in labels


def test_initial_runtime_context():

    app = create_app()

    assert (
        app.session_state["active_context"]
        is None
    )

    assert (
        app.session_state["active_report"]
        is None
    )


def test_clear_context():

    app = create_app()

    navigate(
        app,
        "Pipeline Control Center",
    )

    find_button(
        app,
        "Clear Active Context",
    ).click().run()

    assert not app.exception

    assert (
        app.session_state["active_context"]
        is None
    )

    assert (
        app.session_state["active_report"]
        is None
    )