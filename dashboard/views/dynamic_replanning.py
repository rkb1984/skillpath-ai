"""Operational replanning inspection and simulation workbench."""

import json

import pandas as pd
import streamlit as st

from dashboard.services.session_manager import (
    get_active_context,
)

from dashboard.services.replanning_service import (
    load_replanning_cases,
    select_replanning_case,
    build_impact_summary,
    build_weekly_impact_records,
    build_module_impact_records,
    build_allocation_change_records,
    build_schedule_comparison,
    build_event_records,
    build_portfolio_impact,
    reconcile_replanning_case,
    database_fingerprint,
)

from dashboard.services.replanning_simulation_service import (
    replay_existing_event,
    inspect_governed_currency,
    simulate_capacity_change,
)

from dashboard.components.replanning_charts import (
    build_capacity_waterfall,
    build_workload_comparison,
    build_weekly_overlay_chart,
    build_weekly_allocation_comparison,
    build_comparison_heatmap,
    build_module_shortage_chart,
    build_sensitivity_chart,
)

from dashboard.components.replanning_metrics import (
    hours,
    percentage,
    render_impact_metrics,
    render_work_reconciliation,
    render_simulation_metrics,
)


TAB_NAMES = [
    "Event Explorer",
    "Impact Overview",
    "Capacity Overlay",
    "Schedule Comparison",
    "Timeline Diff",
    "What-if Simulator",
    "Revision Lineage",
    "Replay & Validation",
]


IDENTITY_KEY = "replanning_identity"

SIMULATION_KEY = "replanning_simulation"

SENSITIVITY_KEY = "replanning_sensitivity"

CURRENCY_KEY = "replanning_currency"

REPLAY_KEY = "replanning_replay"


def context_identity(context, case):

    return (
        str(context.workspace),

        context.feature_release_id,

        case["journey_id"],

        case["revised_revision"]["revision_id"],

        database_fingerprint(context),
    )


def synchronize_context(identity):

    if st.session_state.get(
        IDENTITY_KEY
    ) != identity:

        for key in (
            SIMULATION_KEY,
            SENSITIVITY_KEY,
            CURRENCY_KEY,
            REPLAY_KEY,
        ):

            st.session_state.pop(
                key,
                None,
            )

        st.session_state[
            IDENTITY_KEY
        ] = identity


def render_table(records):

    if not records:

        st.info(
            "No records available."
        )

        return

    st.dataframe(
        pd.DataFrame(records),
        width="stretch",
        hide_index=True,
    )

def render_event_explorer(cases, case):

    st.subheader(
        "Operational Event Inventory"
    )

    events = build_event_records(
        cases
    )

    render_table(events)

    selected = [
        row for row in events
        if row["journey_id"]
        == case["journey_id"]
        and row["revised_revision_id"]
        == case["revised_revision"]["revision_id"]
    ]

    st.subheader(
        "Selected Operational Event"
    )

    for event in selected:

        columns = st.columns(3)

        columns[0].metric(
            "Event ID",
            event["event_id"],
        )

        columns[1].metric(
            "Original Weekly Capacity",
            hours(
                event["original_learning_hours"]
            ),
        )

        columns[2].metric(
            "Recorded Weekly Capacity",
            hours(
                event["new_learning_hours"]
            ),
        )

        st.write(
            "**Event type:**",
            event["event_type"],
        )

        st.write(
            "**Reason:**",
            event["reason_category"],
        )

        st.write(
            "**Event timestamp:**",
            event["event_timestamp"],
        )

        st.write(
            "**Received at:**",
            event["received_at"],
        )

        st.write(
            "**Simulated decision time:**",
            event["as_of"],
        )

        st.write(
            "**Effective period:**",
            event["effective_from"],
            "to",
            event["effective_to"],
        )

        with st.expander(
            "Complete Event Contract",
        ):

            st.json(event)

    st.info(
        "All timestamps belong to the synthetic "
        "assignment scenario. They do not represent "
        "live organizational events."
    )

def render_impact_overview(cases, case):

    summary = build_impact_summary(
        case
    )

    st.subheader(
        "Operational Replanning Impact"
    )

    render_impact_metrics(
        summary
    )

    if summary[
        "after_full_feasibility"
    ] == "INFEASIBLE":

        st.warning(
            "The revised learning requirements "
            "remain infeasible under the current "
            "operational planning constraints."
        )

    if summary[
        "after_full_feasibility"
    ] == "UNKNOWN":

        st.warning(
            "Full feasibility remains unresolved. "
            "Assessment effort or other required "
            "planning information is unknown."
        )

    st.plotly_chart(
        build_capacity_waterfall(
            summary
        ),

        width="stretch",

        key="replanning_capacity_bridge",
    )

    st.plotly_chart(
        build_workload_comparison(
            summary
        ),

        width="stretch",

        key="replanning_workload_comparison",
    )

    st.subheader(
        "Work Reconciliation"
    )

    render_work_reconciliation(
        summary
    )

    st.latex(
        r"D=C+P+X+U"
    )

    st.caption(
        "Required effort equals completed effort, "
        "protected allocations, new flexible "
        "allocations and unallocated workload."
    )

    st.divider()

    st.subheader(
        "Portfolio Replanning Impact"
    )

    portfolio = build_portfolio_impact(
        cases
    )

    columns = st.columns(4)

    columns[0].metric(
        "Portfolio Required Workload",
        hours(
            portfolio["required_hours"]
        ),
    )

    columns[1].metric(
        "Portfolio Revised Allocation",
        hours(
            portfolio["after_allocated_hours"]
        ),
    )

    columns[2].metric(
        "Portfolio Revised Shortage",
        hours(
            portfolio["after_unallocated_hours"]
        ),
    )

    columns[3].metric(
        "Portfolio Allocation Rate",
        percentage(
            portfolio["after_allocation_ratio"]
        ),
    )

    fields = [
        "journey_id",

        "original_capacity_hours",

        "revised_capacity_hours",

        "eligible_capacity_hours",

        "before_allocated_hours",

        "after_allocated_hours",

        "before_unallocated_hours",

        "after_unallocated_hours",

        "after_full_feasibility",
    ]

    st.dataframe(
        pd.DataFrame(
            portfolio["journeys"]
        )[fields],

        width="stretch",

        hide_index=True,
    )

def render_capacity_overlay(case):

    records = build_weekly_impact_records(
        case
    )

    st.subheader(
        "Weekly Operational Capacity"
    )

    st.plotly_chart(
        build_weekly_overlay_chart(
            records
        ),

        width="stretch",

        key="replanning_weekly_overlay",
    )

    st.plotly_chart(
        build_weekly_allocation_comparison(
            records
        ),

        width="stretch",

        key="replanning_weekly_allocation",
    )

    changed_only = st.checkbox(
        "Show affected weekly buckets only",

        key="replanning_affected_weeks",
    )

    filtered = [
        row for row in records

        if not changed_only
        or row["reason_codes"]
    ]

    render_table(filtered)

    st.download_button(
        "Download Weekly Impact CSV",

        data=pd.DataFrame(
            filtered
        ).to_csv(index=False),

        file_name=(
            f'{case["journey_id"]}'
            "_capacity_impact.csv"
        ),

        mime="text/csv",

        key="replanning_download_capacity",
    )

    st.caption(
        "Revised calendar capacity reflects event "
        "adjustments. Eligible capacity additionally "
        "applies the operational planning time fence."
    )

def render_schedule_comparison(case):

    records = build_schedule_comparison(
        case
    )

    st.subheader(
        "Baseline and Revised Learning Schedules"
    )

    st.caption(
        "All values are weekly allocated hours. "
        "The baseline and revised heatmaps "
        "use an identical quantity scale."
    )

    for mode in (
        "before",
        "after",
        "delta",
    ):

        st.plotly_chart(
            build_comparison_heatmap(
                records,
                mode,
            ),

            width="stretch",

            key=f"replanning_heatmap_{mode}",
        )

    st.subheader(
        "Time-phased Version Comparison"
    )

    changed_only = st.checkbox(
        "Show changed allocations only",

        key="replanning_changed_allocations",
    )

    filtered = [
        row for row in records

        if not changed_only
        or row["delta_hours"] != 0
    ]

    render_table(filtered)

    st.download_button(
        "Download Schedule Comparison CSV",

        data=pd.DataFrame(
            filtered
        ).to_csv(index=False),

        file_name=(
            f'{case["journey_id"]}'
            "_schedule_comparison.csv"
        ),

        mime="text/csv",

        key="replanning_download_comparison",
    )

def render_schedule_comparison(case):

    records = build_schedule_comparison(
        case
    )

    st.subheader(
        "Baseline and Revised Learning Schedules"
    )

    st.caption(
        "All values are weekly allocated hours. "
        "The baseline and revised heatmaps "
        "use an identical quantity scale."
    )

    for mode in (
        "before",
        "after",
        "delta",
    ):

        st.plotly_chart(
            build_comparison_heatmap(
                records,
                mode,
            ),

            width="stretch",

            key=f"replanning_heatmap_{mode}",
        )

    st.subheader(
        "Time-phased Version Comparison"
    )

    changed_only = st.checkbox(
        "Show changed allocations only",

        key="replanning_changed_allocations",
    )

    filtered = [
        row for row in records

        if not changed_only
        or row["delta_hours"] != 0
    ]

    render_table(filtered)

    st.download_button(
        "Download Schedule Comparison CSV",

        data=pd.DataFrame(
            filtered
        ).to_csv(index=False),

        file_name=(
            f'{case["journey_id"]}'
            "_schedule_comparison.csv"
        ),

        mime="text/csv",

        key="replanning_download_comparison",
    )

def render_timeline_diff(case):

    modules = build_module_impact_records(
        case
    )

    changes = build_allocation_change_records(
        case
    )

    st.subheader(
        "Module Timing and Shortage Impact"
    )

    st.plotly_chart(
        build_module_shortage_chart(
            modules
        ),

        width="stretch",

        key="replanning_module_shortages",
    )

    movements = sorted({
        row["completion_movement"]
        for row in modules
    })

    selected = st.multiselect(
        "Completion Movement",

        options=movements,

        default=movements,

        key=(
            "replanning_movement_filter_"
            + case["journey_id"]
        ),
    )

    shortage_only = st.checkbox(
        "Show modules with revised shortage",

        key="replanning_shortage_filter",
    )

    filtered = [
        row for row in modules

        if row["completion_movement"] in selected

        and (
            not shortage_only
            or row["after_unallocated_hours"] > 0
        )
    ]

    render_table(filtered)

    st.subheader(
        "Detailed Module-week Changes"
    )

    render_table(changes)

    st.caption(
        "A lost completion anchor means a module "
        "no longer has a complete planned allocation. "
        "It is not evidence of actual learning failure."
    )

    with st.expander(
        "Complete Timeline Comparison Artifact"
    ):

        st.json(
            case["bundle"]["timeline_diff"]
        )

def render_what_if(context, case):

    st.subheader(
        "Counterfactual Capacity Simulation"
    )

    st.info(
        "This simulation replaces the selected "
        "recorded capacity assumption against "
        "the original baseline. It does not "
        "create another operational event or "
        "persist a new plan revision."
    )

    events = build_event_records(
        [case]
    )

    if len(events) != 1:

        st.warning(
            "What-if simulation currently supports "
            "one recorded event per comparison."
        )

        return

    event = events[0]

    original = float(
        event["original_learning_hours"]
    )

    recorded = float(
        event["new_learning_hours"]
    )

    st.write(
        "**Operational event:**",
        event["event_id"],
    )

    columns = st.columns(2)

    columns[0].metric(
        "Original Weekly Availability",
        hours(original),
    )

    columns[1].metric(
        "Recorded Weekly Availability",
        hours(recorded),
    )

    scenario_hours = st.number_input(
        "Counterfactual Weekly Capacity",

        min_value=0.0,

        max_value=max(
            original,
            recorded,
        ),

        value=recorded,

        step=0.5,

        key=(
            "replanning_simulation_hours_"
            + case["journey_id"]
        ),
    )

    simulation_identity = (
        st.session_state[IDENTITY_KEY],
        scenario_hours,
    )

    cached = st.session_state.get(
        SIMULATION_KEY
    )

    if (
        cached is not None
        and cached["identity"]
        != simulation_identity
    ):

        st.session_state.pop(
            SIMULATION_KEY,
            None,
        )

    no_change = (
        scenario_hours == original
    )

    if no_change:

        st.warning(
            "The original event contract requires "
            "a capacity change. Select a value "
            "different from the original capacity."
        )

    if st.button(
        "Simulate Capacity Change",

        type="primary",

        disabled=no_change,

        key="replanning_simulate",
    ):

        st.session_state.pop(
            SIMULATION_KEY,
            None,
        )

        try:

            with st.spinner(
                "Executing and independently "
                "validating the counterfactual..."
            ):

                result = simulate_capacity_change(
                    context,
                    case["journey_id"],
                    scenario_hours,
                )

            st.session_state[
                SIMULATION_KEY
            ] = {
                "identity":
                    simulation_identity,

                "result":
                    result,
            }

        except Exception as exc:

            st.error(
                f"Simulation failed: {exc}"
            )

    cached = st.session_state.get(
        SIMULATION_KEY
    )

    if cached is not None:

        result = cached["result"]

        render_simulation_metrics(
            result
        )

        st.plotly_chart(
            build_workload_comparison(
                build_impact_summary(case),
                result,
            ),

            width="stretch",

            key="replanning_simulated_comparison",
        )

        st.subheader(
            "Simulated Weekly Schedule"
        )

        records = [
            {
                "week_start":
                    week["week_start"],

                "revised_capacity_hours":
                    week["revised_capacity_minutes"] / 60,

                "eligible_capacity_hours":
                    week["eligible_capacity_minutes"] / 60,

                "protected_hours":
                    week["protected_minutes"] / 60,

                "flexible_allocation_hours":
                    week["flexible_allocated_minutes"] / 60,
            }

            for week in result[
                "artifacts"
            ]["replan"]["weeks"]
        ]

        render_table(records)

        if result[
            "simulated_feasibility"
        ] == "INFEASIBLE":

            st.warning(
                "The alternative capacity assumption "
                "does not eliminate business "
                "infeasibility."
            )

        st.success(
            "Counterfactual workload reconciliation "
            "completed without persisting a revision."
        )

        with st.expander(
            "Independent Validation Certificate"
        ):

            st.json(
                result["artifacts"]["validation"]
            )

        with st.expander(
            "Simulated Timeline Comparison"
        ):

            st.json(
                result["artifacts"]["timeline_diff"]
            )

        st.download_button(
            "Download Counterfactual Result",

            data=json.dumps(
                result,
                indent=2,
                allow_nan=False,
            ),

            file_name=(
                f'{case["journey_id"]}'
                "_counterfactual.json"
            ),

            mime="application/json",

            key="replanning_download_simulation",
        )

    st.divider()

    render_sensitivity_analysis(
        context,
        case,
        original,
        recorded,
    )

def render_sensitivity_analysis(
    context,
    case,
    original,
    recorded,
):

    st.subheader(
        "Capacity Sensitivity Analysis"
    )

    st.caption(
        "Each point is generated by executing "
        "the original replanning engine. "
        "The chart does not interpolate "
        "unverified scheduling results."
    )

    if st.button(
        "Run Capacity Sensitivity Analysis",

        key="replanning_sensitivity",
    ):

        st.session_state.pop(
            SENSITIVITY_KEY,
            None,
        )

        candidates = {
            round(
                original * factor,
                2,
            )

            for factor in (
                0,
                0.25,
                0.5,
                0.75,
            )
        }

        candidates.add(
            recorded
        )

        candidates.discard(
            original
        )

        # Restrict proposed values to
        # durations representable in whole minutes.
        from fractions import Fraction

        candidates = sorted(
            value

            for value in candidates

            if (
                Fraction(str(value)) * 60
            ).denominator == 1
        )

        try:

            results = []

            with st.spinner(
                "Evaluating alternative "
                "capacity scenarios..."
            ):

                for candidate in candidates:

                    result = simulate_capacity_change(
                        context,
                        case["journey_id"],
                        candidate,
                    )

                    results.append(
                        {
                            key: value

                            for key, value in result.items()

                            if key != "artifacts"
                        }
                    )

            st.session_state[
                SENSITIVITY_KEY
            ] = results

        except Exception as exc:

            st.error(
                f"Sensitivity analysis failed: {exc}"
            )

    results = st.session_state.get(
        SENSITIVITY_KEY
    )

    if results:

        st.plotly_chart(
            build_sensitivity_chart(
                results
            ),

            width="stretch",

            key="replanning_sensitivity_chart",
        )

        fields = [
            "simulated_weekly_capacity_hours",

            "simulated_eligible_capacity_hours",

            "simulated_allocated_hours",

            "simulated_shortage_hours",

            "simulated_feasibility",

            "independent_validation",
        ]

        st.dataframe(
            pd.DataFrame(
                results
            )[fields],

            width="stretch",

            hide_index=True,
        )

def render_revision_lineage(context, case):

    st.subheader(
        "Operational Revision Lineage"
    )

    baseline = case[
        "baseline_revision"
    ]

    parent = case[
        "parent_revision"
    ]

    revised = case[
        "revised_revision"
    ]

    render_table(
        [
            {
                "role": role,

                "revision_id":
                    revision["revision_id"],

                "version":
                    revision["version"],

                "review_status":
                    revision["review_status"],

                "parent_id":
                    revision["parent_id"],
            }

            for role, revision in (
                ("Original Baseline", baseline),
                ("Immediate Parent", parent),
                ("Operational Candidate", revised),
            )
        ]
    )

    st.divider()

    st.subheader(
        "Governed Plan Currency"
    )

    if st.button(
        "Inspect Governed Plan Currency",

        key="replanning_currency_inspect",
    ):

        st.session_state.pop(
            CURRENCY_KEY,
            None,
        )

        try:

            with st.spinner(
                "Reading governed operational "
                "state from a consistent snapshot..."
            ):

                result = inspect_governed_currency(
                    context,
                    case["journey_id"],
                )

            st.session_state[
                CURRENCY_KEY
            ] = result

        except Exception as exc:

            st.error(
                f"Currency inspection failed: {exc}"
            )

    result = st.session_state.get(
        CURRENCY_KEY
    )

    if result is None:

        return

    projection = result["projection"]

    effective = projection[
        "effective_approved_revision"
    ]

    latest = projection[
        "latest_revision"
    ]

    columns = st.columns(3)

    columns[0].metric(
        "Plan Currency Classification",

        projection["classification"],
    )

    columns[1].metric(
        "Latest Revision Version",

        latest["version"]
        if latest else "None",
    )

    columns[2].metric(
        "Effective Approved Version",

        effective["version"]
        if effective else "None",
    )

    columns = st.columns(3)

    columns[0].metric(
        "Approval Event-aligned",

        str(
            projection["approval_event_aligned"]
        ),
    )

    columns[1].metric(
        "Management Intervention",

        str(
            projection[
                "management_intervention_required"
            ]
        ),
    )

    columns[2].metric(
        "Learning Execution Authorized",

        str(
            projection[
                "learning_execution_authorized"
            ]
        ),
    )

    if projection[
        "management_intervention_required"
    ]:

        st.warning(
            "Management intervention is required "
            "under the current governed "
            "plan currency classification."
        )

    rows = []

    for name, revision in (
        ("Latest Operational Candidate", latest),

        ("Effective Approved Plan", effective),
    ):

        if revision is None:

            rows.append(
                {
                    "role": name,

                    "revision_id": None,

                    "review_status": "NO_APPROVED_PLAN",
                }
            )

        else:

            rows.append(
                {
                    "role": name,

                    "revision_id":
                        revision["revision_id"],

                    "version":
                        revision["version"],

                    "review_status":
                        revision["review_status"],

                    "schedule_source":
                        revision["schedule_source"],

                    "event_ids":
                        revision["event_ids"],

                    "allocated_hours":
                        revision["allocated_minutes"] / 60,

                    "unallocated_hours":
                        revision["unallocated_minutes"] / 60,
                }
            )

    render_table(rows)

    st.write(
        "**Consumed events:**",
        projection["consumed_event_ids"],
    )

    st.write(
        "**Events missing from approval:**",
        projection["events_missing_from_approval"],
    )

    st.write(
        "**Governance alerts:**",
        projection["alerts"],
    )

    st.caption(
        "Retrieved through the backend's "
        "PlanCurrencyService using a simulated "
        "planner principal. This is not "
        "production user authentication."
    )

    with st.expander(
        "Complete Governed Currency Projection"
    ):

        st.json(projection)

def render_replay_validation(context, case):

    st.subheader(
        "Persisted Replanning Validation"
    )

    result = reconcile_replanning_case(
        case
    )

    columns = st.columns(3)

    columns[0].metric(
        "Recorded Backend Validation",

        result["recorded_backend_validation"],
    )

    columns[1].metric(
        "Independent Validation Checks",

        result["recorded_validation_checks"],
    )

    columns[2].metric(
        "Workload Conservation",

        result["workload_conservation"],
    )

    checks = [
        {
            "check": key,

            "status": value,
        }

        for key, value in result.items()

        if value == "PASS"
    ]

    render_table(checks)

    with st.expander(
        "Recorded Independent Validation"
    ):

        st.json(
            case["bundle"]["validation"]
        )

    st.divider()

    st.subheader(
        "Isolated Existing-event Replay"
    )

    event_id = st.selectbox(
        "Event to Replay",

        options=case["event_ids"],

        key=(
            "replanning_replay_event_"
            + case["journey_id"]
        ),
    )

    if st.button(
        "Replay Event in Sandbox",

        type="primary",

        key="replanning_execute_replay",
    ):

        st.session_state.pop(
            REPLAY_KEY,
            None,
        )

        try:

            with st.spinner(
                "Executing original event listener "
                "against an isolated database..."
            ):

                replay = replay_existing_event(
                    context,
                    event_id,
                )

            st.session_state[
                REPLAY_KEY
            ] = replay

        except Exception as exc:

            st.error(
                f"Event replay failed: {exc}"
            )

    replay = st.session_state.get(
        REPLAY_KEY
    )

    if (
        replay is not None
        and replay["event_id"] == event_id
    ):

        columns = st.columns(4)

        columns[0].metric(
            "Event Replay Status",

            "PASS"
            if replay["passed"]
            else "FAIL",
        )

        columns[1].metric(
            "New Revisions",

            replay["new_revisions"],
        )

        columns[2].metric(
            "New Requests",

            replay["new_requests"],
        )

        columns[3].metric(
            "Original Receipt Parity",

            "PASS"
            if replay["receipt_matches_original"]
            else "FAIL",
        )

        columns = st.columns(3)

        columns[0].metric(
            "Authoritative Database Unchanged",

            str(
                replay[
                    "authoritative_database_unchanged"
                ]
            ),
        )

        columns[1].metric(
            "Sandbox Removed",

            str(
                replay["sandbox_removed"]
            ),
        )

        columns[2].metric(
            "Automatic Approval",

            str(
                replay["automatic_approval"]
            ),
        )

        st.write(
            "**Listener processing time:**",

            f'{replay["processing_seconds"] * 1000:.3f} ms',
        )

        with st.expander(
            "Replay Receipt and Verification Evidence"
        ):

            st.json(replay)

    st.divider()

    st.subheader(
        "Recorded Event Processing Monitoring"
    )

    monitoring_path = (
        context.logs_directory
        / "12_monitoring.stdout"
    )

    monitoring = json.loads(
        monitoring_path.read_text(
            encoding="utf-8"
        )
    )

    columns = st.columns(4)

    columns[0].metric(
        "Recorded Deliveries",

        monitoring["total_deliveries"],
    )

    columns[1].metric(
        "Recorded Success Rate",

        f'{monitoring["success_rate_pct"]:.1f}%',
    )

    columns[2].metric(
        "Unique Confirmed Events",

        monitoring["unique_confirmed_events"],
    )

    columns[3].metric(
        "Repeated Receipts",

        monitoring["repeated_receipts"],
    )

    with st.expander(
        "Original Monitoring Report"
    ):

        st.json(monitoring)

    st.caption(
        "Monitoring metrics originate from the "
        "original pipeline execution and are "
        "separate from newly executed sandbox replays."
    )

def render():

    st.title(
        "Dynamic Replanning Simulator"
    )

    st.caption(
        "Operational events, capacity overlays, "
        "revised learning allocations, what-if "
        "simulation and governed plan currency."
    )

    context = get_active_context()

    if context is None:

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

        cases = load_replanning_cases(
            context
        )

        if not cases:

            st.info(
                "No persisted operational "
                "replanning cases are available."
            )

            return

        journeys = sorted({
            case["journey_id"]
            for case in cases
        })

        journey = st.selectbox(
            "Employee Journey",

            options=journeys,

            key="replanning_selected_journey",
        )

        journey_cases = [
            case for case in cases

            if case["journey_id"] == journey
        ]

        revision = st.selectbox(
            "Operational Revision",

            options=[
                case["revised_revision"]["revision_id"]

                for case in journey_cases
            ],

            key=(
                "replanning_selected_revision_"
                + journey
            ),
        )

        case = select_replanning_case(
            cases,

            journey,

            revision,
        )

        synchronize_context(
            context_identity(
                context,
                case,
            )
        )

        st.caption(
            "Selected operational events: "
            + ", ".join(case["event_ids"])
        )

        st.success(
            "Persisted replanning artifacts "
            "loaded and reconciled."
        )

        tabs = st.tabs(TAB_NAMES)

        renderers = [
            lambda: render_event_explorer(
                cases,
                case,
            ),

            lambda: render_impact_overview(
                cases,
                case,
            ),

            lambda: render_capacity_overlay(
                case,
            ),

            lambda: render_schedule_comparison(
                case,
            ),

            lambda: render_timeline_diff(
                case,
            ),

            lambda: render_what_if(
                context,
                case,
            ),

            lambda: render_revision_lineage(
                context,
                case,
            ),

            lambda: render_replay_validation(
                context,
                case,
            ),
        ]

        for tab, renderer in zip(
            tabs,
            renderers,
        ):

            with tab:

                try:

                    renderer()

                except Exception as exc:

                    st.error(
                        f"Replanning section failed: {exc}"
                    )

    except Exception as exc:

        st.error(
            f"Dynamic Replanning unavailable: {exc}"
        )


