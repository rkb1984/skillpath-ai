"""Interactive baseline learning schedule visualizations."""

import plotly.graph_objects as go


BLUE = "#2563EB"
GREEN = "#16A34A"
RED = "#DC2626"
AMBER = "#D97706"
GRAY = "#CBD5E1"
NAVY = "#16324F"


def build_weekly_capacity_chart(records):

    """Display occupied and unused weekly learning capacity."""

    weeks = [
        row["week_start"]
        for row in records
    ]

    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            name="Allocated learning",
            x=weeks,
            y=[
                row["allocated_hours"]
                for row in records
            ],
            marker_color=BLUE,
        )
    )

    fig.add_trace(
        go.Bar(
            name="Unused capacity",
            x=weeks,
            y=[
                row["unused_hours"]
                for row in records
            ],
            marker_color=GRAY,
        )
    )

    fig.add_trace(
        go.Scatter(
            name="Available capacity",
            x=weeks,
            y=[
                row["capacity_hours"]
                for row in records
            ],
            mode="lines+markers",
            line=dict(
                color=NAVY,
                width=2,
                dash="dot",
            ),
        )
    )

    fig.update_layout(
        title="Weekly Learning Capacity and Allocation",
        barmode="stack",
        height=400,
        xaxis_title="Week starting",
        yaxis_title="Learning hours",
        legend=dict(
            orientation="h",
            y=-0.25,
        ),
        margin=dict(l=20, r=20, t=60, b=100),
        hovermode="x unified",
    )

    fig.update_xaxes(
        type="category",
        categoryorder="array",
        categoryarray=weeks,
        tickangle=-35,
    )

    fig.update_yaxes(
        rangemode="tozero"
    )

    return fig


def build_cumulative_workload_chart(
    records,
    required_hours,
):

    """Compare cumulative allocation against required workload."""

    weeks = [
        row["week_start"]
        for row in records
    ]

    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            name="Cumulative capacity",
            x=weeks,
            y=[
                row["cumulative_capacity_hours"]
                for row in records
            ],
            mode="lines+markers",
            line=dict(
                color=GREEN,
                width=2,
            ),
        )
    )

    fig.add_trace(
        go.Scatter(
            name="Cumulative allocation",
            x=weeks,
            y=[
                row["cumulative_allocated_hours"]
                for row in records
            ],
            mode="lines+markers",
            line=dict(
                color=BLUE,
                width=4,
            ),
        )
    )

    fig.add_trace(
        go.Scatter(
            name="Required learning workload",
            x=weeks,
            y=[
                required_hours
                for _ in weeks
            ],
            mode="lines",
            line=dict(
                color=RED,
                width=2,
                dash="dash",
            ),
        )
    )

    fig.update_layout(
        title="Cumulative Learning Workload",
        height=400,
        xaxis_title="Week starting",
        yaxis_title="Cumulative hours",
        hovermode="x unified",
        legend=dict(
            orientation="h",
            y=-0.25,
        ),
        margin=dict(l=20, r=20, t=60, b=100),
    )

    fig.update_xaxes(
        type="category",
        categoryorder="array",
        categoryarray=weeks,
        tickangle=-35,
    )

    fig.update_yaxes(
        rangemode="tozero"
    )

    return fig


def build_allocation_heatmap(
    modules,
    weeks,
    timeline,
):

    """Render actual weekly module allocations.

    Cells contain allocated hours, not task durations
    measured in calendar days.
    """

    week_labels = [
        row["week_start"]
        for row in weeks
    ]

    module_labels = [
        f'{row["module_id"]} — {row["module_name"]}'
        for row in modules
    ]

    allocation_index = {
        (
            row["module_id"],
            row["bucket_start"],
        ): row["allocated_hours"]

        for row in timeline
    }

    matrix = [
        [
            allocation_index.get(
                (
                    module["module_id"],
                    week,
                ),
                0,
            )

            for week in week_labels
        ]

        for module in modules
    ]

    text = [
        [
            f"{value:g} h"
            if value > 0
            else ""

            for value in row
        ]

        for row in matrix
    ]

    fig = go.Figure()

    if not modules or not weeks:
        return fig

    maximum = max(
        (
            value
            for row in matrix
            for value in row
        ),
        default=0,
    )

    fig.add_trace(
        go.Heatmap(
            x=week_labels,
            y=module_labels,
            z=matrix,
            text=text,
            texttemplate="%{text}",
            colorscale=[
                [0.0, "#F1F5F9"],
                [0.01, "#DBEAFE"],
                [0.5, "#60A5FA"],
                [1.0, BLUE],
            ],
            zmin=0,
            zmax=max(maximum, 1),
            xgap=2,
            ygap=2,
            colorbar=dict(
                title="Hours"
            ),
            hovertemplate=(
                "%{y}<br>"
                "Week: %{x}<br>"
                "Allocated: %{z} hours"
                "<extra></extra>"
            ),
        )
    )

    fig.update_layout(
        title="Time-phased Learning Allocation Matrix",
        height=max(
            360,
            len(modules) * 45 + 170,
        ),
        xaxis_title="Week starting",
        yaxis_title=None,
        margin=dict(
            l=20,
            r=20,
            t=80,
            b=60,
        ),
    )

    fig.update_xaxes(
        type="category",
        side="top",
        categoryorder="array",
        categoryarray=week_labels,
        tickangle=-35,
    )

    fig.update_yaxes(
        autorange="reversed",
        automargin=True,
    )

    return fig


def build_module_allocation_chart(records):

    """Display allocated and unallocated module workload."""

    labels = [
        f'{row["module_id"]} — {row["module_name"]}'
        for row in records
    ]

    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            name="Allocated",
            y=labels,
            x=[
                row["allocated_hours"]
                for row in records
            ],
            orientation="h",
            marker_color=BLUE,
        )
    )

    fig.add_trace(
        go.Bar(
            name="Unallocated",
            y=labels,
            x=[
                row["unallocated_hours"]
                for row in records
            ],
            orientation="h",
            marker_color=RED,
        )
    )

    fig.update_layout(
        title="Module Workload Fulfillment",
        barmode="stack",
        height=max(
            350,
            len(records) * 45 + 100,
        ),
        xaxis_title="Learning hours",
        legend=dict(
            orientation="h",
            y=-0.15,
        ),
        margin=dict(
            l=20,
            r=30,
            t=60,
            b=70,
        ),
    )

    fig.update_yaxes(
        autorange="reversed",
        automargin=True,
    )

    return fig


def build_portfolio_chart(records):

    """Compare workload allocation across employee journeys."""

    journeys = [
        row["journey_id"]
        for row in records
    ]

    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            name="Allocated workload",
            x=journeys,
            y=[
                row["allocated_hours"]
                for row in records
            ],
            marker_color=BLUE,
        )
    )

    fig.add_trace(
        go.Bar(
            name="Unallocated workload",
            x=journeys,
            y=[
                row["unallocated_hours"]
                for row in records
            ],
            marker_color=RED,
        )
    )

    fig.add_trace(
        go.Scatter(
            name="Employee capacity",
            x=journeys,
            y=[
                row["capacity_hours"]
                for row in records
            ],
            mode="markers",
            marker=dict(
                size=16,
                symbol="diamond",
                color=GREEN,
            ),
        )
    )

    fig.update_layout(
        title="Portfolio Workload and Employee Capacity",
        barmode="stack",
        height=400,
        xaxis_title="Employee journey",
        yaxis_title="Hours",
        legend=dict(
            orientation="h",
            y=-0.2,
        ),
        margin=dict(
            l=20,
            r=20,
            t=60,
            b=80,
        ),
    )

    return fig