"""Interactive learning planner visualizations."""

from collections import defaultdict

import plotly.graph_objects as go


NAVY = "#16324F"
BLUE = "#2563EB"
GREEN = "#16A34A"
AMBER = "#D97706"
RED = "#DC2626"
GRAY = "#94A3B8"
PURPLE = "#7C3AED"


def build_competency_chart(records):

    """Compare observed proficiency against required proficiency."""

    fig = go.Figure()

    labels = [
        row["skill_name"]
        for row in records
    ]

    fig.add_trace(
        go.Bar(
            name="Target proficiency",
            y=labels,
            x=[
                row["target_proficiency"]
                for row in records
            ],
            orientation="h",
            marker_color=GRAY,
        )
    )

    observed = [
        row for row in records
        if row["current_proficiency"] is not None
    ]

    fig.add_trace(
        go.Bar(
            name="Observed proficiency",
            y=[
                row["skill_name"]
                for row in observed
            ],
            x=[
                row["current_proficiency"]
                for row in observed
            ],
            orientation="h",
            marker_color=BLUE,
            text=[
                f'{row["current_proficiency"]:.2f}'
                for row in observed
            ],
            textposition="outside",
        )
    )

    unknown = [
        row for row in records
        if row["current_proficiency"] is None
    ]

    if unknown:

        fig.add_trace(
            go.Scatter(
                name="Assessment required",
                x=[
                    row["target_proficiency"]
                    for row in unknown
                ],
                y=[
                    row["skill_name"]
                    for row in unknown
                ],
                mode="markers",
                marker=dict(
                    symbol="diamond-open",
                    size=15,
                    color=AMBER,
                    line=dict(width=3),
                ),
                hovertemplate=(
                    "%{y}<br>"
                    "Current proficiency: Unknown"
                    "<extra></extra>"
                ),
            )
        )

    fig.update_layout(
        title="Current versus Required Competency",
        barmode="group",
        height=max(
            350,
            len(records) * 65 + 150,
        ),
        xaxis_title="Proficiency level",
        yaxis_title=None,
        legend=dict(
            orientation="h",
            y=-0.18,
        ),
        margin=dict(l=20, r=40, t=60, b=70),
    )

    fig.update_yaxes(
        autorange="reversed"
    )

    fig.update_xaxes(
        rangemode="tozero"
    )

    return fig


def build_attainment_chart(summary):

    """Display published weighted attainment bounds."""

    lower = summary["attainment_lower"] * 100

    upper = summary["attainment_upper"] * 100

    coverage = summary["weighted_coverage"] * 100

    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            name="Established attainment",
            y=["Target attainment"],
            x=[lower],
            orientation="h",
            marker_color=BLUE,
            text=[f"{lower:.1f}%"],
            textposition="inside",
        )
    )

    fig.add_trace(
        go.Bar(
            name="Uncertainty from missing evidence",
            y=["Target attainment"],
            x=[upper - lower],
            orientation="h",
            marker_color=AMBER,
            text=[f"Up to {upper:.1f}%"],
            textposition="auto",
        )
    )

    fig.add_trace(
        go.Bar(
            name="Remaining shortfall at upper bound",
            y=["Target attainment"],
            x=[100 - upper],
            orientation="h",
            marker_color="#E2E8F0",
        )
    )

    fig.add_trace(
        go.Bar(
            name="Weighted evidence coverage",
            y=["Evidence coverage"],
            x=[coverage],
            orientation="h",
            marker_color=GREEN,
            text=[f"{coverage:.1f}%"],
            textposition="auto",
        )
    )

    fig.update_layout(
        title="Attainment and Evidence Coverage",
        barmode="stack",
        height=300,
        xaxis=dict(
            range=[0, 100],
            ticksuffix="%",
        ),
        legend=dict(
            orientation="h",
            y=-0.3,
        ),
        margin=dict(
            l=20,
            r=20,
            t=60,
            b=80,
        ),
    )

    return fig


def build_prerequisite_chart(graph):

    """Render the selected module dependency graph."""

    nodes = graph["nodes"]

    edges = graph["edges"]

    fig = go.Figure()

    if not nodes:

        return fig

    levels = defaultdict(list)

    for node in nodes:

        levels[node["depth"]].append(node)

    positions = {}

    for depth, members in sorted(levels.items()):

        members = sorted(
            members,
            key=lambda node: node["module_id"],
        )

        center = (len(members) - 1) / 2

        for index, node in enumerate(members):

            positions[node["module_id"]] = (
                depth,
                center - index,
            )

    # Draw dependencies as directed arrows.

    for edge in edges:

        source_x, source_y = positions[
            edge["source"]
        ]

        target_x, target_y = positions[
            edge["target"]
        ]

        fig.add_annotation(
            x=target_x,
            y=target_y,
            ax=source_x,
            ay=source_y,
            xref="x",
            yref="y",
            axref="x",
            ayref="y",
            showarrow=True,
            arrowhead=3,
            arrowsize=1.2,
            arrowwidth=1.5,
            arrowcolor=GRAY,
            standoff=18,
            startstandoff=18,
            text="",
        )

    groups = {
        "Greedy root": {
            "color": GREEN,
            "nodes": [],
        },
        "Prerequisite covering a skill": {
            "color": BLUE,
            "nodes": [],
        },
        "Other prerequisite": {
            "color": GRAY,
            "nodes": [],
        },
    }

    for node in nodes:

        if node["selected_as_root"]:

            group = "Greedy root"

        elif node["covers_development_skill"]:

            group = "Prerequisite covering a skill"

        else:

            group = "Other prerequisite"

        groups[group]["nodes"].append(node)

    for group, properties in groups.items():

        members = properties["nodes"]

        if not members:

            continue

        fig.add_trace(
            go.Scatter(
                name=group,
                x=[
                    positions[n["module_id"]][0]
                    for n in members
                ],
                y=[
                    positions[n["module_id"]][1]
                    for n in members
                ],
                mode="markers+text",
                text=[
                    n["module_id"]
                    for n in members
                ],
                textposition="bottom center",
                marker=dict(
                    size=35,
                    color=properties["color"],
                    line=dict(
                        color="white",
                        width=2,
                    ),
                ),
                customdata=[
                    [
                        n["module_name"],
                        n["duration_hours"],
                        n["depth"],
                    ]
                    for n in members
                ],
                hovertemplate=(
                    "%{text}<br>"
                    "%{customdata[0]}<br>"
                    "Duration: %{customdata[1]} hours<br>"
                    "Dependency depth: %{customdata[2]}"
                    "<extra></extra>"
                ),
            )
        )

    fig.update_layout(
        title="Learning Module Prerequisite Network",
        height=max(
            420,
            150 + max(
                len(group)
                for group in levels.values()
            ) * 110,
        ),
        xaxis=dict(
            title="Dependency depth",
            dtick=1,
            showgrid=True,
            zeroline=False,
        ),
        yaxis=dict(
            visible=False,
        ),
        legend=dict(
            orientation="h",
            y=-0.18,
        ),
        margin=dict(
            l=30,
            r=40,
            t=70,
            b=90,
        ),
        hovermode="closest",
    )

    return fig


def build_workload_chart(summary):

    """Compare module workload against baseline capacity."""

    required = summary["learning_hours"]

    capacity = summary[
        "baseline_capacity_hours"
    ]

    status = summary[
        "aggregate_capacity_status"
    ]

    labels = [
        "Required learning workload"
    ]

    values = [required]

    colors = [
        RED
        if status == "INSUFFICIENT_AGGREGATE"
        else BLUE
    ]

    if capacity is not None:

        labels.append(
            "Baseline available capacity"
        )

        values.append(capacity)

        colors.append(GREEN)

    fig = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker_color=colors,
            text=[
                f"{value:.1f} h"
                for value in values
            ],
            textposition="outside",
        )
    )

    fig.update_layout(
        title="Learning Workload versus Baseline Capacity",
        height=300,
        xaxis_title="Hours",
        showlegend=False,
        margin=dict(
            l=20,
            r=60,
            t=60,
            b=40,
        ),
    )

    fig.update_yaxes(
        autorange="reversed"
    )

    fig.update_xaxes(
        range=[
            0,
            max(max(values) * 1.2, 1),
        ]
    )

    return fig