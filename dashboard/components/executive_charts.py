"""Executive visualizations for validated decision projections."""

import plotly.graph_objects as go

from dashboard.components.common_ui import COLORS


def configure_figure(
    figure,
    title,
    height=350,
):

    figure.update_layout(
        title=title,
        height=height,
        template="plotly_white",
        margin={
            "l": 30,
            "r": 30,
            "t": 60,
            "b": 30,
        },
        legend={
            "orientation": "h",
            "y": -0.15,
        },
        hoverlabel={
            "namelength": -1,
        },
    )

    return figure


def build_journey_readiness_chart(readiness):

    figure = go.Figure(
        go.Pie(
            labels=[
                "Actionable",
                "Blocked",
            ],
            values=[
                readiness["actionable_journeys"],
                readiness["blocked_journeys"],
            ],
            hole=0.60,
            marker={
                "colors": [
                    COLORS["primary"],
                    COLORS["danger"],
                ]
            },
            textinfo="label+value",
            sort=False,
        )
    )

    figure.add_annotation(
        text=str(
            readiness["total_journeys"]
        ),
        x=0.5,
        y=0.5,
        showarrow=False,
        font={"size": 28},
    )

    return configure_figure(
        figure,
        "Journey Planning Readiness",
    )

def build_competency_interval_chart(competency):

    rows = competency["journeys"]

    figure = go.Figure()

    for index, row in enumerate(rows):

        lower = row["attainment_lower"] * 100

        upper = row["attainment_upper"] * 100

        figure.add_trace(
            go.Scatter(
                x=[lower, upper],
                y=[
                    row["journey_id"],
                    row["journey_id"],
                ],
                mode="lines+markers",
                line={
                    "width": 8,
                    "color": COLORS["primary"],
                },
                marker={
                    "size": 12,
                },
                name="Attainment bounds",
                showlegend=index == 0,
                hovertemplate=(
                    f'{row["journey_id"]}<br>'
                    f'Lower: {lower:.2f}%<br>'
                    f'Upper: {upper:.2f}%'
                    "<extra></extra>"
                ),
            )
        )

    figure.add_trace(
        go.Scatter(
            x=[
                row["weighted_coverage"] * 100
                for row in rows
            ],
            y=[
                row["journey_id"]
                for row in rows
            ],
            mode="markers",
            name="Weighted evidence coverage",
            marker={
                "color": COLORS["warning"],
                "size": 12,
                "symbol": "diamond",
            },
            hovertemplate=(
                "%{y}<br>"
                "Evidence coverage: %{x:.2f}%"
                "<extra></extra>"
            ),
        )
    )

    figure.update_xaxes(
        title="Percentage",
        range=[0, 100],
        ticksuffix="%",
    )

    figure.update_yaxes(
        autorange="reversed"
    )

    return configure_figure(
        figure,
        "Competency Attainment Bounds",
    )


def build_skill_readiness_chart(competency):

    rows = competency["journeys"]

    journey_ids = [
        row["journey_id"]
        for row in rows
    ]

    figure = go.Figure()

    for label, field, color in (
        (
            "Strengths",
            "strength_count",
            COLORS["success"],
        ),
        (
            "Development gaps",
            "development_gap_count",
            COLORS["warning"],
        ),
        (
            "Unknown competency",
            "unknown_skills",
            COLORS["neutral"],
        ),
    ):

        figure.add_trace(
            go.Bar(
                name=label,
                x=journey_ids,
                y=[
                    row[field]
                    for row in rows
                ],
                marker_color=color,
            )
        )

    figure.update_layout(
        barmode="stack"
    )

    figure.update_yaxes(
        title="Required competencies",
        dtick=1,
    )

    return configure_figure(
        figure,
        "Required Competency Classification",
    )

def build_portfolio_workload_chart(operational):

    figure = go.Figure()

    for label, values, color in (
        (
            "Completed",
            [
                0,
                operational["completed_hours"],
            ],
            COLORS["completed"],
        ),
        (
            "Allocated",
            [
                operational["before_allocated_hours"],
                operational["after_allocated_hours"],
            ],
            COLORS["allocated"],
        ),
        (
            "Unallocated",
            [
                operational["before_unallocated_hours"],
                operational["after_unallocated_hours"],
            ],
            COLORS["unallocated"],
        ),
    ):

        figure.add_trace(
            go.Bar(
                name=label,
                x=[
                    "Baseline",
                    "Latest operational candidates",
                ],
                y=values,
                marker_color=color,
                text=[
                    f"{value:.1f} h"
                    if value > 0 else ""
                    for value in values
                ],
                textposition="auto",
            )
        )

    figure.update_layout(
        barmode="stack"
    )

    figure.update_yaxes(
        title="Learning hours",
        rangemode="tozero",
    )

    return configure_figure(
        figure,
        "Required Learning Workload",
        height=380,
    )


def build_portfolio_capacity_waterfall(operational):

    figure = go.Figure(
        go.Waterfall(
            x=[
                "Baseline capacity",
                "Operational change",
                "Revised calendar",
                "Time-fence exclusion",
                "Eligible capacity",
            ],
            measure=[
                "absolute",
                "relative",
                "total",
                "relative",
                "total",
            ],
            y=[
                operational["original_capacity_hours"],
                operational["capacity_delta_hours"],
                0,
                -operational["excluded_capacity_hours"],
                0,
            ],
            connector={
                "line": {
                    "color": COLORS["neutral"],
                }
            },
            decreasing={
                "marker": {
                    "color": COLORS["danger"],
                }
            },
            increasing={
                "marker": {
                    "color": COLORS["success"],
                }
            },
            totals={
                "marker": {
                    "color": COLORS["primary"],
                }
            },
        )
    )

    figure.update_yaxes(
        title="Capacity hours",
    )

    return configure_figure(
        figure,
        "Portfolio Capacity Decomposition",
        height=380,
    )


def build_journey_shortage_chart(operational):

    rows = operational["journeys"]

    figure = go.Figure()

    figure.add_trace(
        go.Bar(
            name="Baseline shortage",
            x=[
                row["journey_id"]
                for row in rows
            ],
            y=[
                row["before_unallocated_hours"]
                for row in rows
            ],
            marker_color=COLORS["neutral"],
        )
    )

    figure.add_trace(
        go.Bar(
            name="Revised shortage",
            x=[
                row["journey_id"]
                for row in rows
            ],
            y=[
                row["after_unallocated_hours"]
                for row in rows
            ],
            marker_color=COLORS["danger"],
        )
    )

    figure.update_layout(
        barmode="group"
    )

    figure.update_yaxes(
        title="Unallocated learning hours",
        rangemode="tozero",
    )

    return configure_figure(
        figure,
        "Learning Shortage by Journey",
    )

def build_governance_exposure_chart(governance):

    figure = go.Figure(
        go.Bar(
            x=[
                "Event-aligned approval",
                "Outdated approval",
                "No approved plan",
            ],
            y=[
                governance["event_aligned_approvals"],
                governance["outdated_approvals"],
                governance["journeys_without_approval"],
            ],
            marker_color=[
                COLORS["success"],
                COLORS["warning"],
                COLORS["danger"],
            ],
            text=[
                governance["event_aligned_approvals"],
                governance["outdated_approvals"],
                governance["journeys_without_approval"],
            ],
            textposition="auto",
        )
    )

    figure.update_yaxes(
        title="Employee journeys",
        dtick=1,
    )

    return configure_figure(
        figure,
        "Effective Approval Currency",
    )


def build_assessment_readiness_chart(assessment):

    rows = assessment["journeys"]

    figure = go.Figure()

    for label, field, color in (
        (
            "Module evaluations",
            "module_evaluations",
            COLORS["primary"],
        ),
        (
            "Independent diagnostics",
            "independent_assessments",
            COLORS["warning"],
        ),
    ):

        figure.add_trace(
            go.Bar(
                name=label,
                x=[
                    row["journey_id"]
                    for row in rows
                ],
                y=[
                    row[field]
                    for row in rows
                ],
                marker_color=color,
            )
        )

    figure.update_layout(
        barmode="stack"
    )

    figure.update_yaxes(
        title="Assessment activities",
        dtick=1,
    )

    return configure_figure(
        figure,
        "Assessment Specification Inventory",
    )

def build_quality_reconciliation_chart(health):

    figure = go.Figure(
        go.Bar(
            x=[
                "Accepted",
                "Quarantined",
                "Deferred",
            ],
            y=[
                health["accepted_records"],
                health["quarantined_records"],
                health["deferred_records"],
            ],
            marker_color=[
                COLORS["success"],
                COLORS["danger"],
                COLORS["warning"],
            ],
            text=[
                health["accepted_records"],
                health["quarantined_records"],
                health["deferred_records"],
            ],
            textposition="auto",
        )
    )

    figure.update_yaxes(
        title="Structured records",
    )

    return configure_figure(
        figure,
        "Data Quality Record Conservation",
    )


def build_feature_inventory_chart(health):

    records = sorted(
        health["feature_family_counts"].items(),
        key=lambda item: (
            item[1],
            item[0],
        ),
    )

    figure = go.Figure(
        go.Bar(
            x=[
                count
                for _, count in records
            ],
            y=[
                family
                for family, _ in records
            ],
            orientation="h",
            marker_color=COLORS["primary"],
        )
    )

    figure.update_xaxes(
        title="Published records"
    )

    return configure_figure(
        figure,
        "Published Feature Inventory",
        height=430,
    )


def build_pipeline_duration_chart(system):

    stages = system["stages"]

    labels = [
        row.get(
            "name",
            row.get(
                "stage",
                row.get(
                    "stage_id",
                    f"Stage {index + 1}",
                ),
            ),
        )
        for index, row in enumerate(stages)
    ]

    figure = go.Figure(
        go.Bar(
            x=[
                row["duration_seconds"]
                for row in stages
            ],
            y=labels,
            orientation="h",
            marker_color=COLORS["primary"],
        )
    )

    figure.update_xaxes(
        title="Recorded duration (seconds)"
    )

    figure.update_yaxes(
        autorange="reversed"
    )

    return configure_figure(
        figure,
        "Recorded Pipeline Stage Durations",
        height=480,
    )

