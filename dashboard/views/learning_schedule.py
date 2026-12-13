"""Interactive baseline learning schedule workbench."""

import json

import pandas as pd
import streamlit as st

from dashboard.services.session_manager import (
    get_active_context,
    get_viewer,
)

from src.governance.access_policy import (
    journey_in_scope,
)

from dashboard.services.learning_schedule_service import (
    LearningScheduleError,
    discover_batch_journeys,
    execute_schedule_preview,
    select_journey_schedule,
    reconcile_schedule,
    build_weekly_records,
    build_module_records,
    build_timeline_records,
    build_schedule_summary,
    build_batch_summary,
    compare_persisted_baseline,
    verify_schedule_replay,
)

from dashboard.components.schedule_charts import (
    build_weekly_capacity_chart,
    build_cumulative_workload_chart,
    build_allocation_heatmap,
    build_module_allocation_chart,
    build_portfolio_chart,
)

from dashboard.components.schedule_metrics import (
    render_schedule_metrics,
    render_module_metrics,
    render_feasibility_status,
    render_portfolio_metrics,
)

from dashboard.components.learning_metrics import (
    format_hours,
)


PREVIEW_KEY = "learning_schedule_preview"

IDENTITY_KEY = "learning_schedule_identity"

BASELINE_KEY = "learning_schedule_baseline_comparison"

REPLAY_KEY = "learning_schedule_replay"


TAB_NAMES = [
    "Schedule Overview",
    "Weekly Capacity",
    "Learning Timeline",
    "Module Allocation",
    "Feasibility & Exceptions",
    "Schedule Validation",
]


def context_identity(context, backend, journeys):

    return (
        str(context.run_directory),
        context.feature_release_id,
        backend,
        tuple(journeys),
    )


def clear_schedule_state():

    for key in (
        PREVIEW_KEY,
        BASELINE_KEY,
        REPLAY_KEY,
        IDENTITY_KEY,
    ):

        st.session_state.pop(
            key,
            None,
        )


def synchronize_context(identity):

    if st.session_state.get(
        IDENTITY_KEY
    ) != identity:

        clear_schedule_state()

        st.session_state[
            IDENTITY_KEY
        ] = identity

def render_controls(context):

    journeys = discover_batch_journeys(
        context
    )

    # The batch is still scheduled as a whole (shared capacity), but the
    # viewer can only open journeys that are in their scope.
    viewer = get_viewer()

    visible_journeys = [
        journey for journey in journeys
        if journey_in_scope(viewer, journey)
    ]

    columns = st.columns([3, 1])

    selected_journey = columns[0].selectbox(
        "Employee Journey",
        options=visible_journeys,
        key="schedule_selected_journey",
    )

    backend = columns[1].selectbox(
        "Feature Backend",
        options=["online", "offline"],
        key="schedule_selected_backend",
    )

    identity = context_identity(
        context,
        backend,
        journeys,
    )

    synchronize_context(identity)

    st.caption(
        "Scheduling batch: "
        + ", ".join(journeys)
    )

    if st.button(
        "Generate Schedule Preview",
        type="primary",
        key="schedule_generate_preview",
    ):

        for key in (
            PREVIEW_KEY,
            BASELINE_KEY,
            REPLAY_KEY,
        ):

            st.session_state.pop(
                key,
                None,
            )

        try:

            with st.spinner(
                "Executing and validating the "
                "complete scheduling batch..."
            ):

                payload = execute_schedule_preview(
                    context,
                    backend,
                )

            st.session_state[
                PREVIEW_KEY
            ] = payload

        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:

            st.error(
                f"Schedule preview failed: {exc}"
            )

    st.caption(
        "Baseline snapshot replay only. "
        "No plan revision is created, "
        "no capacity is reserved, and "
        "post-baseline events are not applied."
    )

    return selected_journey, backend

def render_schedule_overview(
    entry,
    payload,
):

    summary = build_schedule_summary(
        entry
    )

    st.subheader(
        "Baseline Journey Schedule"
    )

    columns = st.columns(3)

    columns[0].write(
        "**Employee:** "
        + summary["employee_id"]
    )

    columns[1].write(
        "**Planning start:** "
        + summary["window_start"]
    )

    columns[2].write(
        "**Exclusive deadline:** "
        + summary["deadline_exclusive"]
    )

    render_schedule_metrics(summary)

    render_module_metrics(summary)

    render_feasibility_status(summary)

    columns = st.columns(3)

    columns[0].metric(
        "Available Weekly Buckets",
        summary["available_weeks"],
    )

    columns[1].metric(
        "Weeks with Learning Allocations",
        summary["allocated_weeks"],
    )

    columns[2].metric(
        "Last Allocated Week",
        summary["last_allocated_week"]
        or "None",
    )

    st.caption(
        "Last allocated week refers to the "
        "last bucket receiving planned effort. "
        "It is not an actual completion date."
    )

    st.divider()

    st.subheader(
        "Portfolio Schedule Overview"
    )

    portfolio = build_batch_summary(
        payload
    )

    render_portfolio_metrics(
        portfolio
    )

    st.plotly_chart(
        build_portfolio_chart(
            portfolio["journeys"]
        ),
        width="stretch",
        key="schedule_portfolio_chart",
    )

    display = pd.DataFrame(
        portfolio["journeys"]
    )

    columns = [
        "journey_id",
        "employee_id",
        "required_hours",
        "allocated_hours",
        "unallocated_hours",
        "capacity_hours",
        "unused_capacity_hours",
        "allocation_ratio",
        "full_feasibility",
    ]

    st.dataframe(
        display[columns],
        width="stretch",
        hide_index=True,
        column_config={
            "allocation_ratio":
                st.column_config.NumberColumn(
                    "Allocation Rate",
                    format="percent",
                ),
        },
    )

    st.info(
        "Unused employee capacity is not "
        "automatically transferable to "
        "another employee journey."
    )

def render_weekly_capacity(entry):

    summary = build_schedule_summary(
        entry
    )

    records = build_weekly_records(
        entry
    )

    st.subheader(
        "Weekly Finite-capacity Analysis"
    )

    if not records:

        st.warning(
            "No full weekly capacity buckets "
            "are available for this journey."
        )

        return

    st.plotly_chart(
        build_weekly_capacity_chart(
            records
        ),
        width="stretch",
        key="schedule_weekly_capacity_chart",
    )

    st.plotly_chart(
        build_cumulative_workload_chart(
            records,
            summary["required_hours"],
        ),
        width="stretch",
        key="schedule_cumulative_chart",
    )

    st.subheader(
        "Weekly Capacity Detail"
    )

    st.dataframe(
        pd.DataFrame(records),
        width="stretch",
        hide_index=True,
        column_config={
            "utilization":
                st.column_config.NumberColumn(
                    "Utilization",
                    format="percent",
                ),
        },
    )

    st.caption(
        "Weekly utilization is allocated "
        "learning effort divided by known "
        "weekly capacity. Utilization is "
        "undefined for zero-capacity weeks."
    )

    st.download_button(
        "Download Weekly Capacity CSV",
        data=pd.DataFrame(
            records
        ).to_csv(index=False),
        file_name=(
            f'{summary["journey_id"]}'
            "_weekly_capacity.csv"
        ),
        mime="text/csv",
        key="schedule_download_capacity",
    )

def render_learning_timeline(entry):

    modules = build_module_records(
        entry
    )

    weeks = build_weekly_records(
        entry
    )

    timeline = build_timeline_records(
        entry
    )

    st.subheader(
        "Weekly Learning Allocation Timeline"
    )

    st.caption(
        "Each heatmap cell represents learning "
        "hours allocated within a weekly bucket. "
        "It does not represent continuous "
        "calendar-day occupation."
    )

    if modules and weeks:

        st.plotly_chart(
            build_allocation_heatmap(
                modules,
                weeks,
                timeline,
            ),
            width="stretch",
            key="schedule_allocation_heatmap",
        )

    else:

        st.info(
            "No module-week allocation "
            "matrix is available."
        )

    allocation_index = {
        (
            row["module_id"],
            row["bucket_start"],
        ): row["allocated_hours"]

        for row in timeline
    }

    matrix = []

    for module in modules:

        row = {
            "Module ID":
                module["module_id"],

            "Module":
                module["module_name"],

            "Required":
                module["required_hours"],
        }

        for week in weeks:

            start = week["week_start"]

            row[start] = allocation_index.get(
                (
                    module["module_id"],
                    start,
                ),
                0,
            )

        row["Allocated"] = (
            module["allocated_hours"]
        )

        row["Unallocated"] = (
            module["unallocated_hours"]
        )

        matrix.append(row)

    if matrix:

        frame = pd.DataFrame(matrix)

        totals = {
            "Module ID": "TOTAL",
            "Module": "All selected modules",
        }

        for column in frame.columns[2:]:

            totals[column] = (
                frame[column].sum()
            )

        frame = pd.concat(
            [
                frame,
                pd.DataFrame([totals]),
            ],
            ignore_index=True,
        )

        st.subheader(
            "Time-phased Allocation Table"
        )

        st.dataframe(
            frame,
            width="stretch",
            hide_index=True,
        )

        st.download_button(
            "Download Allocation Matrix CSV",
            data=frame.to_csv(index=False),
            file_name="learning_allocation_matrix.csv",
            mime="text/csv",
            key="schedule_download_matrix",
        )

    st.subheader(
        "Allocation Sequence Within Each Week"
    )

    if timeline:

        st.dataframe(
            pd.DataFrame(timeline),
            width="stretch",
            hide_index=True,
        )

    else:

        st.info(
            "No learning allocations were generated."
        )

def render_module_allocation(entry):

    summary = build_schedule_summary(
        entry
    )

    modules = build_module_records(
        entry
    )

    st.subheader(
        "Module Allocation and Shortages"
    )

    render_module_metrics(
        summary
    )

    statuses = st.multiselect(
        "Module Allocation Status",
        options=[
            "FULLY_ALLOCATED",
            "PARTIALLY_ALLOCATED",
            "NOT_ALLOCATED",
        ],
        default=[
            "FULLY_ALLOCATED",
            "PARTIALLY_ALLOCATED",
            "NOT_ALLOCATED",
        ],
        key="schedule_module_status_filter",
    )

    filtered = [
        row
        for row in modules
        if row["allocation_status"] in statuses
    ]

    if not filtered:

        st.info(
            "No modules match the selected filters."
        )

        return

    st.plotly_chart(
        build_module_allocation_chart(
            filtered
        ),
        width="stretch",
        key="schedule_module_allocation_chart",
    )

    st.dataframe(
        pd.DataFrame(filtered),
        width="stretch",
        hide_index=True,
        column_config={
            "allocation_ratio":
                st.column_config.NumberColumn(
                    "Allocation Rate",
                    format="percent",
                ),
        },
    )

    index = {
        row["module_id"]: row
        for row in filtered
    }

    selected = st.selectbox(
        "Inspect Module Allocation",
        options=list(index),
        format_func=lambda mid: (
            f'{mid} — '
            f'{index[mid]["module_name"]}'
        ),
        key="schedule_inspect_module",
    )

    module = index[selected]

    columns = st.columns(3)

    columns[0].metric(
        "Module Required",
        format_hours(
            module["required_hours"]
        ),
    )

    columns[1].metric(
        "Module Allocated",
        format_hours(
            module["allocated_hours"]
        ),
    )

    columns[2].metric(
        "Module Unallocated",
        format_hours(
            module["unallocated_hours"]
        ),
    )

    st.write(
        "**First allocated week:**",
        module["first_week"]
        or "Not allocated",
    )

    st.write(
        "**Full allocation completion bucket:**",
        module["completion_week"]
        or "Not fully allocated",
    )

    st.write(
        "**Prerequisite module IDs:**",
        module["prerequisite_ids"],
    )

    segments = [
        row
        for row in build_timeline_records(entry)
        if row["module_id"] == selected
    ]

    if segments:

        st.dataframe(
            pd.DataFrame(segments),
            width="stretch",
            hide_index=True,
        )

    else:

        st.warning(
            "No weekly capacity was allocated "
            "to this module."
        )

    with st.expander(
        "Complete Module Allocation Contract"
    ):

        st.json(module)

    st.caption(
        "Fully allocated means that all "
        "required module hours have been "
        "assigned to weekly buckets. "
        "It does not mean the employee "
        "has completed the training."
    )

EXCEPTION_DESCRIPTIONS = {
    "MISSING_CAPACITY_DAYS": (
        "Capacity calendar information is "
        "missing for part of the planning window."
    ),

    "PARTIAL_WEEKS_EXCLUDED": (
        "Partial weekly buckets are excluded "
        "under the full-week scheduling policy."
    ),

    "UNALLOCATED_LEARNING": (
        "Required module workload exceeds "
        "the effort that could be allocated."
    ),

    "UNKNOWN_ASSESSMENT_EFFORT": (
        "Assessment and evaluation durations "
        "remain unknown."
    ),

    "DIAGNOSTIC_DESIGN_REQUIRED": (
        "Independent diagnostic assessment "
        "design and approval are required."
    ),

    "UNCOVERED_DEVELOPMENT_REQUIREMENTS": (
        "One or more development requirements "
        "lack recommended module coverage."
    ),
}


def render_feasibility(entry):

    summary = build_schedule_summary(
        entry
    )

    schedule = entry["draft"]["schedule"]

    st.subheader(
        "Schedule Feasibility and Business Exceptions"
    )

    columns = st.columns(3)

    columns[0].metric(
        "Learning Allocation Status",
        summary["learning_allocation_status"],
    )

    columns[1].metric(
        "Full Feasibility",
        summary["full_feasibility"],
    )

    columns[2].metric(
        "Activities with Unknown Effort",
        summary["unknown_effort_count"],
    )

    render_feasibility_status(
        summary
    )

    exceptions = [
        {
            "Exception Code": code,

            "Business Explanation":
                EXCEPTION_DESCRIPTIONS.get(
                    code,
                    "Additional backend exception.",
                ),
        }

        for code in schedule["exceptions"]
    ]

    if exceptions:

        st.dataframe(
            pd.DataFrame(exceptions),
            width="stretch",
            hide_index=True,
        )

    else:

        st.success(
            "No scheduling exceptions reported."
        )

    st.subheader(
        "Calendar Completeness"
    )

    columns = st.columns(3)

    columns[0].metric(
        "Calendar Complete",
        str(summary["calendar_complete"]),
    )

    columns[1].metric(
        "Missing Calendar Days",
        summary["missing_calendar_days"],
    )

    columns[2].metric(
        "Excluded Partial Weeks",
        summary["partial_weeks"],
    )

    if schedule["partial_weeks"]:

        st.dataframe(
            pd.DataFrame(
                schedule["partial_weeks"]
            ),
            width="stretch",
            hide_index=True,
        )

    st.subheader(
        "Conditional Evaluation Milestones"
    )

    milestones = schedule[
        "module_evaluation_milestones"
    ]

    if milestones:

        st.dataframe(
            pd.DataFrame(milestones),
            width="stretch",
            hide_index=True,
        )

    else:

        st.info(
            "No module evaluation milestones."
        )

    st.subheader(
        "Independent Diagnostic Assessments"
    )

    assessments = schedule[
        "independent_assessments"
    ]

    if assessments:

        st.json(assessments)

    else:

        st.info(
            "No independent diagnostics required."
        )

    st.warning(
        "Evaluation milestones remain provisional. "
        "Unknown effort is excluded from learning "
        "allocations, and prerequisite evaluation "
        "passes require human sign-off."
    )

    st.write(
        "**Conditional planning only:**",
        schedule["conditional_only"],
    )

    st.write(
        "**Capacity reserved:**",
        schedule["capacity_reserved"],
    )

def render_schedule_validation(
    context,
    entry,
    payload,
    backend,
):

    st.subheader(
        "Independent Schedule Validation"
    )

    reconciliation = reconcile_schedule(
        entry
    )

    columns = st.columns(3)

    columns[0].metric(
        "Backend Independent Validation",
        payload["independent_validation"],
    )

    columns[1].metric(
        "Module Conservation",
        reconciliation["module_conservation"],
    )

    columns[2].metric(
        "Weekly Capacity Conservation",
        reconciliation["weekly_conservation"],
    )

    columns = st.columns(2)

    columns[0].metric(
        "Journey Conservation",
        reconciliation["journey_conservation"],
    )

    columns[1].metric(
        "Governance Validation",
        reconciliation["governance_validation"],
    )

    st.latex(
        r"D=A+U"
    )

    st.latex(
        r"C=A+I"
    )

    st.caption(
        "Required workload D equals allocated "
        "effort A plus unallocated effort U. "
        "Known capacity C equals allocated "
        "effort plus unused capacity I."
    )

    with st.expander(
        "Exact Integer-minute Reconciliation"
    ):

        st.json(reconciliation)

    st.divider()

    st.subheader(
        "Persisted Baseline Comparison"
    )

    if st.button(
        "Compare Persisted Baseline",
        key="schedule_compare_baseline",
    ):

        st.session_state.pop(
            BASELINE_KEY,
            None,
        )

        try:

            with st.spinner(
                "Comparing original persisted plans..."
            ):

                result = compare_persisted_baseline(
                    context,
                    payload,
                )

            st.session_state[
                BASELINE_KEY
            ] = result

        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:

            st.error(
                f"Baseline comparison failed: {exc}"
            )

    baseline = st.session_state.get(
        BASELINE_KEY
    )

    if baseline is not None:

        passed = all(
            row["passed"]
            for row in baseline
        )

        st.metric(
            "Persisted Baseline Parity",
            "PASS" if passed else "FAIL",
        )

        st.dataframe(
            pd.DataFrame(baseline),
            width="stretch",
            hide_index=True,
        )

        st.caption(
            "The comparison uses original version-one "
            "baseline schedules. Review status "
            "does not establish event alignment "
            "or execution authorization."
        )

    st.divider()

    st.subheader(
        "Deterministic Schedule Replay"
    )

    if st.button(
        "Verify Schedule Replay",
        key="schedule_verify_replay",
    ):

        st.session_state.pop(
            REPLAY_KEY,
            None,
        )

        try:

            with st.spinner(
                "Verifying scheduling reproducibility..."
            ):

                result = verify_schedule_replay(
                    context,
                    backend,
                )

            st.session_state[
                REPLAY_KEY
            ] = result

        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:

            st.error(
                f"Schedule replay failed: {exc}"
            )

    replay = st.session_state.get(
        REPLAY_KEY
    )

    if replay is not None:

        journey_id = entry[
            "draft"
        ]["schedule"]["journey_id"]

        matches_preview = (
            replay["schedule_fingerprints"][
                journey_id
            ]
            == entry["draft"]["schedule_sha256"]
        )

        columns = st.columns(3)

        columns[0].metric(
            "Deterministic Schedule Replay",
            (
                "PASS"
                if replay["identical_replay"]
                else "FAIL"
            ),
        )

        columns[1].metric(
            "Operational Database Unchanged",
            (
                "PASS"
                if replay[
                    "operational_database_unchanged"
                ]
                else "FAIL"
            ),
        )

        columns[2].metric(
            "Replay Matches Selected Schedule",
            (
                "PASS"
                if matches_preview
                else "FAIL"
            ),
        )

        with st.expander(
            "Schedule Replay Evidence"
        ):

            st.json(replay)

    st.divider()

    st.subheader(
        "Schedule Provenance"
    )

    draft = entry["draft"]

    st.json(
        {
            "feature_release_id":
                draft["feature_release_id"],

            "decision_cutoff":
                draft["decision_cutoff"],

            "policy":
                draft["policy"],

            "policy_version":
                draft["policy_version"],

            "batch_scope_sha256":
                draft["batch_scope_sha256"],

            "schedule_sha256":
                draft["schedule_sha256"],

            "fingerprints":
                entry["fingerprints"],
        }
    )

    st.download_button(
        "Download Validated Schedule JSON",
        data=json.dumps(
            entry,
            indent=2,
            allow_nan=False,
        ),
        file_name=(
            f'{draft["schedule"]["journey_id"]}'
            "_baseline_schedule.json"
        ),
        mime="application/json",
        key="schedule_download_validated",
    )

def render():

    st.title("Learning Schedule")

    st.caption(
        "Baseline finite-capacity learning schedules, "
        "weekly allocations, workload shortages "
        "and independent schedule validation."
    )

    context = get_active_context()

    if context is None:

        clear_schedule_state()

        st.info(
            "Run or load a successful pipeline "
            "execution in the Pipeline Control Center."
        )

        return

    st.caption(
        "Active feature release: "
        + context.feature_release_id
    )

    try:

        journey_id, backend = render_controls(
            context
        )

        if journey_id is None:

            st.info(
                "None of the scheduled journeys "
                "are in your access scope."
            )

            return

        payload = st.session_state.get(
            PREVIEW_KEY
        )

        if payload is None:

            st.info(
                "Generate a baseline schedule "
                "preview to inspect the "
                "actionable journey batch."
            )

            return

        entry = select_journey_schedule(
            payload,
            journey_id,
        )

        st.success(
            "Validated baseline scheduling "
            "batch generated successfully."
        )

        tabs = st.tabs(TAB_NAMES)

        renderers = [
            lambda: render_schedule_overview(
                entry,
                payload,
            ),

            lambda: render_weekly_capacity(
                entry,
            ),

            lambda: render_learning_timeline(
                entry,
            ),

            lambda: render_module_allocation(
                entry,
            ),

            lambda: render_feasibility(
                entry,
            ),

            lambda: render_schedule_validation(
                context,
                entry,
                payload,
                backend,
            ),
        ]

        for tab, renderer in zip(
            tabs,
            renderers,
        ):

            with tab:

                try:

                    renderer()

                except (
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                    RuntimeError,
                ) as exc:

                    st.error(
                        f"Schedule section failed: {exc}"
                    )

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:

        st.error(
            f"Learning Schedule unavailable: {exc}"
        )

