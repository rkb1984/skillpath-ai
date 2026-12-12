"""Visualizations for operational replanning and what-if analysis."""

import plotly.graph_objects as go


BLUE = "#2563EB"
GREEN = "#16A34A"
RED = "#DC2626"
AMBER = "#D97706"
GRAY = "#94A3B8"
NAVY = "#16324F"


def build_capacity_waterfall(summary):

    fig = go.Figure(
        go.Waterfall(
            measure=[
                "absolute",
                "relative",
                "total",
                "relative",
                "total",
            ],

            x=[
                "Original Capacity",
                "Event Adjustment",
                "Revised Capacity",
                "Time-fence Exclusion",
                "Eligible Capacity",
            ],

            y=[
                summary["original_capacity_hours"],
                summary["capacity_delta_hours"],
                0,
                -summary["excluded_capacity_hours"],
                0,
            ],

            textposition="outside",

            text=[
                f'{summary["original_capacity_hours"]:g} h',

                f'{summary["capacity_delta_hours"]:+g} h',

                f'{summary["revised_capacity_hours"]:g} h',

                f'{-summary["excluded_capacity_hours"]:+g} h',

                f'{summary["eligible_capacity_hours"]:g} h',
            ],

            connector=dict(
                line=dict(
                    color=GRAY,
                )
            ),

            decreasing=dict(
                marker=dict(color=RED)
            ),

            increasing=dict(
                marker=dict(color=GREEN)
            ),

            totals=dict(
                marker=dict(color=BLUE)
            ),
        )
    )

    fig.update_layout(
        title="Capacity Impact Bridge",
        yaxis_title="Learning hours",
        height=420,
        showlegend=False,
        margin=dict(l=30, r=30, t=60, b=80),
    )

    return fig


def build_workload_comparison(
    summary,
    simulation=None,
):

    scenarios = [
        "Baseline",
        "Recorded Replan",
    ]

    allocated = [
        summary["before_allocated_hours"],
        summary["after_allocated_hours"],
    ]

    unallocated = [
        summary["before_unallocated_hours"],
        summary["after_unallocated_hours"],
    ]

    completed = [
        0,
        summary["completed_hours"],
    ]

    if simulation is not None:

        scenarios.append(
            "What-if Preview"
        )

        allocated.append(
            simulation["simulated_allocated_hours"]
        )

        unallocated.append(
            simulation["simulated_shortage_hours"]
        )

        completed.append(
            simulation["artifacts"]["replan"][
                "completed_minutes"
            ] / 60
        )

    fig = go.Figure()

    for name, values, color in (
        ("Completed", completed, GREEN),
        ("Allocated", allocated, BLUE),
        ("Unallocated", unallocated, RED),
    ):

        fig.add_trace(
            go.Bar(
                name=name,
                x=scenarios,
                y=values,
                marker_color=color,
                text=[
                    f"{value:g} h"
                    if value else ""
                    for value in values
                ],
                textposition="inside",
            )
        )

    fig.update_layout(
        title="Learning Workload Comparison",
        barmode="stack",
        height=400,
        yaxis_title="Learning hours",
        legend=dict(orientation="h"),
        margin=dict(l=20, r=20, t=60, b=40),
    )

    return fig


def build_weekly_overlay_chart(records):

    weeks = [
        row["week_start"]
        for row in records
    ]

    fig = go.Figure()

    series = (
        (
            "Original Capacity",
            "original_capacity_hours",
            GRAY,
        ),

        (
            "Revised Capacity",
            "revised_capacity_hours",
            AMBER,
        ),

        (
            "Eligible Capacity",
            "eligible_capacity_hours",
            BLUE,
        ),
    )

    for name, field, color in series:

        fig.add_trace(
            go.Bar(
                name=name,
                x=weeks,
                y=[
                    row[field]
                    for row in records
                ],
                marker_color=color,
            )
        )

    fig.update_layout(
        title="Weekly Capacity Overlay",
        barmode="group",
        height=420,
        yaxis_title="Hours",
        xaxis_title="Week starting",
        hovermode="x unified",
        legend=dict(
            orientation="h",
            y=-0.25,
        ),
        margin=dict(l=20, r=20, t=60, b=100),
    )

    fig.update_xaxes(
        type="category",
        tickangle=-35,
    )

    return fig


def build_weekly_allocation_comparison(records):

    weeks = [
        row["week_start"]
        for row in records
    ]

    fig = go.Figure()

    for name, field, color in (
        (
            "Baseline Allocation",
            "before_allocated_hours",
            GRAY,
        ),
        (
            "Revised Allocation",
            "after_allocated_hours",
            BLUE,
        ),
    ):

        fig.add_trace(
            go.Bar(
                name=name,
                x=weeks,
                y=[
                    row[field]
                    for row in records
                ],
                marker_color=color,
            )
        )

    fig.add_trace(
        go.Scatter(
            name="Eligible Capacity",
            x=weeks,
            y=[
                row["eligible_capacity_hours"]
                for row in records
            ],
            mode="lines+markers",
            line=dict(
                color=GREEN,
                dash="dot",
                width=3,
            ),
        )
    )

    fig.update_layout(
        title="Baseline versus Revised Weekly Allocation",
        barmode="group",
        height=420,
        yaxis_title="Learning hours",
        hovermode="x unified",
        legend=dict(
            orientation="h",
            y=-0.25,
        ),
        margin=dict(l=20, r=20, t=60, b=100),
    )

    fig.update_xaxes(
        type="category",
        tickangle=-35,
    )

    return fig


def build_comparison_heatmap(
    records,
    mode="before",
):

    fields = {
        "before": (
            "before_hours",
            "Baseline Allocation",
        ),

        "after": (
            "after_hours",
            "Revised Allocation",
        ),

        "delta": (
            "delta_hours",
            "Allocation Delta",
        ),
    }

    if mode not in fields:

        raise ValueError(
            "Unsupported heatmap mode."
        )

    field, title = fields[mode]

    if not records:
        return go.Figure()

    weeks = sorted({
        row["week_start"]
        for row in records
    })

    modules = list(
        dict.fromkeys(
            (
                row["module_id"],
                row["module_name"],
            )
            for row in records
        )
    )

    index = {
        (
            row["module_id"],
            row["week_start"],
        ): row[field]

        for row in records
    }

    matrix = [
        [
            index.get(
                (module_id, week),
                0,
            )

            for week in weeks
        ]

        for module_id, _ in modules
    ]

    text = [
        [
            f"{value:+g}"
            if mode == "delta" and value != 0
            else (
                f"{value:g}"
                if value != 0
                else ""
            )

            for value in row
        ]

        for row in matrix
    ]

    if mode == "delta":

        limit = max(
            1,
            max(
                abs(row["delta_hours"])
                for row in records
            ),
        )

        color_options = {
            "colorscale": [
                [0, RED],
                [0.5, "#F8FAFC"],
                [1, GREEN],
            ],

            "zmin": -limit,

            "zmax": limit,
        }

    else:

        limit = max(
            1,
            max(
                max(
                    row["before_hours"],
                    row["after_hours"],
                )
                for row in records
            ),
        )

        color_options = {
            "colorscale": [
                [0, "#F1F5F9"],
                [0.5, "#93C5FD"],
                [1, BLUE],
            ],

            "zmin": 0,

            "zmax": limit,
        }

    fig = go.Figure(
        go.Heatmap(
            x=weeks,

            y=[
                f"{module_id} — {name}"
                for module_id, name in modules
            ],

            z=matrix,

            text=text,

            texttemplate="%{text}",

            xgap=2,

            ygap=2,

            colorbar=dict(
                title="Hours"
            ),

            hovertemplate=(
                "%{y}<br>"
                "Week: %{x}<br>"
                "Hours: %{z}"
                "<extra></extra>"
            ),

            **color_options,
        )
    )

    fig.update_layout(
        title=title,
        height=max(
            360,
            len(modules) * 43 + 160,
        ),
        margin=dict(
            l=20,
            r=20,
            t=80,
            b=40,
        ),
    )

    fig.update_xaxes(
        type="category",
        side="top",
        tickangle=-35,
    )

    fig.update_yaxes(
        autorange="reversed",
        automargin=True,
    )

    return fig


def build_module_shortage_chart(records):

    labels = [
        f'{row["module_id"]} — {row["module_name"]}'
        for row in records
    ]

    fig = go.Figure()

    for name, field, color in (
        (
            "Baseline Shortage",
            "before_unallocated_hours",
            GRAY,
        ),

        (
            "Revised Shortage",
            "after_unallocated_hours",
            RED,
        ),
    ):

        fig.add_trace(
            go.Bar(
                name=name,

                y=labels,

                x=[
                    row[field]
                    for row in records
                ],

                orientation="h",

                marker_color=color,
            )
        )

    fig.update_layout(
        title="Module-level Learning Shortages",
        barmode="group",
        height=max(
            350,
            len(records) * 50 + 100,
        ),
        xaxis_title="Unallocated hours",
        legend=dict(
            orientation="h",
        ),
    )

    fig.update_yaxes(
        autorange="reversed",
        automargin=True,
    )

    return fig


def build_sensitivity_chart(records):

    records = sorted(
        records,
        key=lambda row: row[
            "simulated_weekly_capacity_hours"
        ],
    )

    capacity = [
        row["simulated_weekly_capacity_hours"]
        for row in records
    ]

    fig = go.Figure()

    for name, field, color in (
        (
            "Allocated Learning",
            "simulated_allocated_hours",
            BLUE,
        ),
        (
            "Unallocated Learning",
            "simulated_shortage_hours",
            RED,
        ),
    ):

        fig.add_trace(
            go.Scatter(
                name=name,

                x=capacity,

                y=[
                    row[field]
                    for row in records
                ],

                mode="lines+markers",

                line=dict(
                    color=color,
                    width=3,
                ),
            )
        )

    fig.update_layout(
        title="Capacity Sensitivity Analysis",
        xaxis_title="Weekly capacity in affected buckets",
        yaxis_title="Learning hours",
        height=420,
        hovermode="x unified",
        legend=dict(
            orientation="h",
        ),
    )

    return fig