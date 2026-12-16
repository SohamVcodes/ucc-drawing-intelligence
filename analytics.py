"""
Plotly analytics and KPI calculation for extracted engineering drawing comments.

Generates:
1. Error Frequency Bar Chart (count by error category).
2. Cumulative Pareto Chart (frequency bars + cumulative % curve + 80% threshold).
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from models import DrawingCommentRecord


def records_to_dataframe(records: list[DrawingCommentRecord]) -> pd.DataFrame:
    """Convert a list of DrawingCommentRecord instances to a display/analytics DataFrame."""
    if not records:
        return pd.DataFrame(
            columns=[
                "Error ID",
                "Drawing Number",
                "Page Number",
                "Original Comment",
                "Error Category",
                "Interpretation",
                "Review Required",
                "Source",
                "Approval Status",
                "File Name",
            ]
        )
    return pd.DataFrame([record.to_tracker_row() for record in records])


def compute_kpis(records: list[DrawingCommentRecord]) -> dict[str, str | int]:
    """Compute summary metrics for the dashboard header cards."""
    if not records:
        return {
            "total": 0,
            "approved": 0,
            "pending": 0,
            "review_required": 0,
            "top_category": "N/A",
            "unique_drawings": 0,
        }

    total = len(records)
    approved = sum(1 for r in records if r.approval_status == "Approved")
    pending = total - approved
    review_required = sum(1 for r in records if r.review_required)
    unique_drawings = len({r.drawing_number for r in records if r.drawing_number != "Not Visible"})

    category_counts = pd.Series([r.error_category for r in records]).value_counts()
    top_category = str(category_counts.index[0]) if not category_counts.empty else "N/A"

    return {
        "total": total,
        "approved": approved,
        "pending": pending,
        "review_required": review_required,
        "top_category": top_category,
        "unique_drawings": unique_drawings,
    }


def _prepare_category_counts(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate comment counts by Error Category sorted descending for Pareto analysis."""
    if df.empty or "Error Category" not in df.columns:
        return pd.DataFrame(columns=["Error Category", "Count", "Cumulative Count", "Cumulative %"])

    counts = (
        df["Error Category"]
        .fillna("Other")
        .value_counts()
        .reset_index()
    )
    counts.columns = ["Error Category", "Count"]
    counts = counts.sort_values(by=["Count", "Error Category"], ascending=[False, True]).reset_index(drop=True)
    counts["Cumulative Count"] = counts["Count"].cumsum()
    total_count = counts["Count"].sum()
    counts["Cumulative %"] = (counts["Cumulative Count"] / total_count * 100.0).round(1)
    return counts


def build_error_frequency_figure(df: pd.DataFrame, title_suffix: str = "") -> go.Figure:
    """Create a Plotly horizontal/vertical bar chart of error counts per category."""
    counts = _prepare_category_counts(df)
    fig = go.Figure()

    if counts.empty:
        fig.update_layout(
            title="Error Frequency by Category (No data)",
            template="plotly_white",
            height=380,
        )
        return fig

    fig.add_trace(
        go.Bar(
            x=counts["Error Category"],
            y=counts["Count"],
            text=counts["Count"],
            textposition="outside",
            marker_color="#1f4e78",
            hovertemplate="<b>%{x}</b><br>Comments: %{y}<extra></extra>",
        )
    )

    title = "Error Frequency by Category"
    if title_suffix:
        title = f"{title} ({title_suffix})"

    fig.update_layout(
        title=title,
        xaxis_title="Error Category",
        yaxis_title="Number of Comments",
        template="plotly_white",
        height=420,
        margin=dict(t=55, b=90, l=50, r=30),
        xaxis=dict(tickangle=-25),
        yaxis=dict(dtick=1 if counts["Count"].max() <= 15 else None, rangemode="tozero"),
    )
    return fig


def build_pareto_figure(df: pd.DataFrame, title_suffix: str = "") -> go.Figure:
    """
    Create a Plotly Pareto chart combining category frequency bars and a
    cumulative percentage line (with an 80% Pareto reference line).
    """
    counts = _prepare_category_counts(df)
    fig = make_subplots(specs=[[{"secondary_y": True}]])

    if counts.empty:
        fig.update_layout(
            title="Cumulative Pareto Analysis (No data)",
            template="plotly_white",
            height=420,
        )
        return fig

    fig.add_trace(
        go.Bar(
            x=counts["Error Category"],
            y=counts["Count"],
            name="Error Count",
            marker_color="#2e75b6",
            text=counts["Count"],
            textposition="auto",
            hovertemplate="<b>%{x}</b><br>Count: %{y}<extra></extra>",
        ),
        secondary_y=False,
    )

    fig.add_trace(
        go.Scatter(
            x=counts["Error Category"],
            y=counts["Cumulative %"],
            name="Cumulative %",
            mode="lines+markers+text",
            text=[f"{val:.0f}%" for val in counts["Cumulative %"]],
            textposition="top center",
            line=dict(color="#c00000", width=3),
            marker=dict(size=8, color="#c00000"),
            hovertemplate="<b>%{x}</b><br>Cumulative: %{y:.1f}%<extra></extra>",
        ),
        secondary_y=True,
    )

    # 80% vital-few Pareto threshold line
    fig.add_hline(
        y=80,
        line_dash="dash",
        line_color="#595959",
        annotation_text="80% Threshold",
        annotation_position="bottom right",
        secondary_y=True,
    )

    title = "Cumulative Pareto Chart of Drawing Errors"
    if title_suffix:
        title = f"{title} ({title_suffix})"

    fig.update_layout(
        title=title,
        template="plotly_white",
        height=440,
        margin=dict(t=55, b=95, l=50, r=55),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        xaxis=dict(tickangle=-25),
    )
    fig.update_yaxes(
        title_text="Error Count",
        rangemode="tozero",
        dtick=1 if counts["Count"].max() <= 15 else None,
        secondary_y=False,
    )
    fig.update_yaxes(
        title_text="Cumulative Percentage (%)",
        range=[0, 110],
        ticksuffix="%",
        secondary_y=True,
    )
    return fig
