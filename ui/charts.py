"""Convert SaaS agent events into focused Plotly charts."""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go


def forecast_figure(result: dict[str, Any]) -> go.Figure | None:
    """Build the MRR forecast Plotly figure."""
    forecast = result.get("forecast", [])
    if not forecast:
        return None
    periods = [point["period"] for point in forecast]
    values = [point["value"] for point in forecast]
    figure = go.Figure(
        go.Scatter(
            x=periods,
            y=values,
            mode="lines+markers",
            name="Forecast",
        )
    )
    figure.update_layout(
        title=f"MRR Forecast ({result.get('method', 'baseline')})",
        xaxis_title="Period",
        yaxis_title="MRR",
        margin={"l": 20, "r": 20, "t": 50, "b": 20},
    )
    return figure


def anomaly_figure(result: dict[str, Any]) -> go.Figure | None:
    """Build actual, expected and flagged anomaly traces."""
    points = result.get("points", [])
    if not points:
        return None
    periods = [point["period"] for point in points]
    actual = [point["actual"] for point in points]
    expected = [point["expected"] for point in points]
    flagged = [point for point in points if point.get("flagged")]

    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=periods,
            y=actual,
            mode="lines+markers",
            name="Actual",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=periods,
            y=expected,
            mode="lines",
            name="Robust expected",
            line={"dash": "dash"},
        )
    )
    if flagged:
        figure.add_trace(
            go.Scatter(
                x=[point["period"] for point in flagged],
                y=[point["actual"] for point in flagged],
                mode="markers",
                name="Flagged",
                marker={"color": "red", "size": 12, "symbol": "diamond"},
            )
        )
    figure.update_layout(
        title=f"Churn Anomalies ({result.get('metadata', {}).get('region', 'APAC')})",
        xaxis_title="Period",
        yaxis_title="Churn events",
        margin={"l": 20, "r": 20, "t": 50, "b": 20},
    )
    return figure


def attribution_figure(result: dict[str, Any]) -> go.Figure | None:
    """Build an MRR contribution bar chart."""
    details = result.get("dimension_details", {})
    dimension = result.get("primary_dimension")
    if dimension is None or dimension not in details:
        dimension = next(iter(details), None)
    if dimension is None:
        return None
    elements = sorted(
        details[dimension].get("elements", []),
        key=lambda element: abs(element.get("delta", 0.0)),
        reverse=True,
    )[:8]
    if not elements:
        return None
    names = [element["element"] for element in elements]
    deltas = [element["delta"] for element in elements]
    colors = ["#c0392b" if delta < 0 else "#27ae60" for delta in deltas]
    figure = go.Figure(
        go.Bar(
            x=names,
            y=deltas,
            marker_color=colors,
            name="MRR delta",
        )
    )
    figure.update_layout(
        title=f"MRR Change Attribution by {dimension}",
        xaxis_title=dimension,
        yaxis_title="MRR delta",
        margin={"l": 20, "r": 20, "t": 50, "b": 80},
    )
    return figure


def anomaly_scan_figure(result: dict[str, Any]) -> go.Figure | None:
    """Build a severity-ordered regional anomaly incident chart."""
    incidents = result.get("incidents", [])
    if not incidents:
        return None
    labels = [
        f"{incident['region']} {incident['period']}"
        for incident in incidents[:12]
    ]
    scores = [incident.get("score", 0.0) for incident in incidents[:12]]
    colors = [
        "#c0392b" if incident.get("severity") == "Critical" else "#e67e22"
        for incident in incidents[:12]
    ]
    figure = go.Figure(
        go.Bar(
            x=labels,
            y=scores,
            marker_color=colors,
            name="Anomaly score",
        )
    )
    figure.update_layout(
        title="Regional Churn Anomaly Scan",
        xaxis_title="Region and period",
        yaxis_title="Adjusted score",
        yaxis_range=[0, 1],
        margin={"l": 20, "r": 20, "t": 50, "b": 100},
    )
    return figure


def text2sql_figure(
    columns: list[str],
    rows: list[list[Any]],
) -> go.Figure | None:
    """Build a basic chart when SQL rows contain a numeric value."""
    if not columns or len(columns) < 2 or not rows:
        return None
    x_values = [row[0] for row in rows]
    try:
        y_values = [float(row[1]) for row in rows]
    except (TypeError, ValueError, IndexError):
        return None
    first_column = columns[0].lower()
    time_series = any(
        marker in first_column
        for marker in ("date", "day", "month", "period", "time")
    )
    trace = (
        go.Scatter(x=x_values, y=y_values, mode="lines+markers")
        if time_series
        else go.Bar(x=x_values, y=y_values)
    )
    figure = go.Figure(trace)
    figure.update_layout(
        title=f"{columns[1]} by {columns[0]}",
        xaxis_title=columns[0],
        yaxis_title=columns[1],
        margin={"l": 20, "r": 20, "t": 50, "b": 60},
    )
    return figure


def figure_from_events(events: list[dict[str, Any]]) -> go.Figure | None:
    """Select the latest chartable event in a stream."""
    for event in reversed(events):
        payload = event.get("data", {})
        if event.get("type") == "analysis":
            action = payload.get("action")
            if action == "forecast":
                return forecast_figure(payload)
            if action == "anomaly":
                return anomaly_figure(payload)
            if action == "anomaly_scan":
                return anomaly_scan_figure(payload)
            if action == "attribution":
                return attribution_figure(payload)
        if event.get("type") == "rows":
            return text2sql_figure(
                list(payload.get("columns", [])),
                list(payload.get("rows", [])),
            )
    return None


def figures_from_events(events: list[dict[str, Any]]) -> list[go.Figure]:
    """Build charts for every chartable analysis and row event in order."""
    figures: list[go.Figure] = []
    for event in events:
        payload = event.get("data", {})
        figure = None
        if event.get("type") == "analysis":
            action = payload.get("action")
            if action == "forecast":
                figure = forecast_figure(payload)
            elif action == "anomaly":
                figure = anomaly_figure(payload)
            elif action == "anomaly_scan":
                figure = anomaly_scan_figure(payload)
            elif action == "attribution":
                figure = attribution_figure(payload)
        elif event.get("type") == "rows":
            figure = text2sql_figure(
                list(payload.get("columns", [])),
                list(payload.get("rows", [])),
            )
        if figure is not None:
            figures.append(figure)
    return figures
