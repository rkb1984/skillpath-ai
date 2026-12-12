"""Visualizations for assessment and human governance."""

from collections import defaultdict

import plotly.graph_objects as go


BLUE = "#2563EB"
GREEN = "#16A34A"
AMBER = "#D97706"
RED = "#DC2626"
GRAY = "#94A3B8"
NAVY = "#16324F"


def build_assessment_inventory_chart(records):

    journeys = [
        row["journey_id"]
        for row in records
    ]

    fig = go.Figure()

    for name, field, color in (
        (
            "Module Evaluations",
            "module_evaluations",
            BLUE,
        ),
        (
            "Independent Diagnostics",
            "independent_assessments",
            AMBER,
        ),
    ):

        fig.add_trace(
            go.Bar(
                name=name,
                x=journeys,
                y=[
                    row[field]
                    for row in records
                ],
                marker_color=color,
                text=[
                    row[field]
                    for row in records
                ],
                textposition="inside",
            )
        )

    fig.update_layout(
        title="Portfolio Assessment Inventory",
        barmode="stack",
        yaxis_title="Assessment activities",
        height=360,
        legend=dict(orientation="h"),
        margin=dict(l=20, r=20, t=60, b=40),
    )

    return fig


def build_rubric_chart(rubric, score=None):

    criteria = rubric["criteria"]

    labels = [
        row["criterion"]
        for row in criteria
    ]

    maximum = [
        row["maximum_score"]
        for row in criteria
    ]

    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            name="Maximum Points",
            y=labels,
            x=maximum,
            orientation="h",
            marker_color=GRAY,
        )
    )

    if score is not None:

        points = {
            row["criterion"]:
                row["hypothetical_awarded_points"]

            for row in score["criteria"]
        }

        fig.add_trace(
            go.Bar(
                name="Hypothetical Points",
                y=labels,
                x=[
                    points[label]
                    for label in labels
                ],
                orientation="h",
                marker_color=BLUE,
            )
        )

    fig.update_layout(
        title="Rubric Criterion Scores",
        barmode="overlay",
        xaxis_title="Points",
        height=350,
        legend=dict(orientation="h"),
    )

    fig.update_yaxes(
        autorange="reversed",
        automargin=True,
    )

    return fig


def build_prerequisite_gate_chart(
    modules,
    gates,
):

    """Display prerequisite evaluation dependencies."""

    if not modules:

        return go.Figure()

    dependencies = defaultdict(list)

    for gate in gates:

        dependencies[
            gate["dependent_module_id"]
        ].append(
            gate["prerequisite_module_id"]
        )

    ordered = sorted(
        modules,
        key=lambda row: row["sequence"],
    )

    depths = {}

    for module in ordered:

        module_id = module["module_id"]

        parents = dependencies[module_id]

        depths[module_id] = (
            1 + max(
                depths[parent]
                for parent in parents
            )

            if parents else 0
        )

    layers = defaultdict(list)

    for module in ordered:

        layers[
            depths[module["module_id"]]
        ].append(
            module["module_id"]
        )

    positions = {}

    for depth, module_ids in layers.items():

        for index, module_id in enumerate(
            module_ids
        ):

            positions[module_id] = (
                depth,
                (len(module_ids) - 1) / 2 - index,
            )

    fig = go.Figure()

    for gate in gates:

        source = positions[
            gate["prerequisite_module_id"]
        ]

        target = positions[
            gate["dependent_module_id"]
        ]

        fig.add_annotation(
            x=target[0] - 0.08,
            y=target[1],
            ax=source[0] + 0.08,
            ay=source[1],
            xref="x",
            yref="y",
            axref="x",
            ayref="y",
            text="",
            showarrow=True,
            arrowhead=3,
            arrowsize=1,
            arrowwidth=1.8,
            arrowcolor=GRAY,
        )

    fig.add_trace(
        go.Scatter(
            x=[
                positions[row["module_id"]][0]
                for row in ordered
            ],
            y=[
                positions[row["module_id"]][1]
                for row in ordered
            ],
            mode="markers+text",

            text=[
                row["module_id"]
                for row in ordered
            ],

            textposition="middle center",

            textfont=dict(
                color="white",
                size=12,
            ),

            marker=dict(
                size=45,
                color=[
                    AMBER
                    if dependencies[row["module_id"]]
                    else BLUE

                    for row in ordered
                ],
            ),

            customdata=[
                [
                    row["module_name"],
                    row["learning_progression_status"],
                    row["review_status"],
                ]

                for row in ordered
            ],

            hovertemplate=(
                "%{customdata[0]}<br>"
                "Progression: %{customdata[1]}<br>"
                "Review: %{customdata[2]}"
                "<extra></extra>"
            ),
        )
    )

    fig.update_layout(
        title="Human-signed Prerequisite Gates",
        showlegend=False,
        height=max(
            400,
            max(map(len, layers.values())) * 100 + 150,
        ),
        margin=dict(l=40, r=40, t=60, b=40),
    )

    fig.update_xaxes(
        visible=False,
        range=[
            -0.5,
            max(depths.values()) + 0.5,
        ],
    )

    fig.update_yaxes(
        visible=False,
    )

    return fig


def build_review_transition_chart(result):

    stages = [
        ("Initial", result["initial_currency"]),
        ("Submitted", result["pending_currency"]),
        ("Final", result["final_currency"]),
    ]

    latest = [
        projection["latest_revision"]["version"]
        for _, projection in stages
    ]

    effective = [
        (
            projection[
                "effective_approved_revision"
            ]["version"]

            if projection[
                "effective_approved_revision"
            ] is not None

            else None
        )

        for _, projection in stages
    ]

    labels = [
        name
        for name, _ in stages
    ]

    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=labels,
            y=latest,
            name="Latest Candidate",
            mode="lines+markers+text",
            line=dict(
                color=BLUE,
                width=3,
            ),
            marker=dict(size=12),

            text=[
                projection[
                    "latest_revision"
                ]["review_status"]

                for _, projection in stages
            ],

            textposition="top center",
        )
    )

    fig.add_trace(
        go.Scatter(
            x=labels,
            y=effective,
            name="Effective Approved Revision",
            mode="lines+markers",
            line=dict(
                color=GREEN,
                width=3,
                dash="dot",
            ),
            marker=dict(size=10),
            connectgaps=False,
        )
    )

    fig.update_layout(
        title="Sandbox Review Lifecycle",
        yaxis_title="Revision version",
        height=380,
        legend=dict(
            orientation="h",
            y=-0.2,
        ),
    )

    fig.update_yaxes(
        dtick=1,
        rangemode="tozero",
    )

    return fig