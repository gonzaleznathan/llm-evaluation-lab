"""Plotly figures. Colors follow a model's position in the run, so filtering never repaints them."""

from __future__ import annotations

import plotly.graph_objects as go

from src.core.metrics import ModelSummary
from src.schemas import Outcome

SERIES = ["#257de0", "#f47230", "#00b894"]
INK, MUTED, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
CATEGORY_NAMES = {"numeric_qa": "Numeric QA", "classification": "Classification", "json_extraction": "JSON extraction"}


def label(model_id: str) -> str:
    provider, _, name = model_id.partition("/")
    return f"{name} (simulated)" if provider == "offline" else name


def _style(fig: go.Figure, height: int, x: str, y: str | None = None) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=8, r=24, t=36, b=8), paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
                      font=dict(color=INK, size=13), legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, title=None),
                      hoverlabel=dict(bgcolor=SURFACE, font_color=INK))
    fig.update_xaxes(title=x, gridcolor=GRID, zeroline=False, automargin=True, title_font_color=MUTED)
    fig.update_yaxes(title=y, gridcolor=GRID, zeroline=False, automargin=True, title_font_color=MUTED)
    return fig


def category_bars(summaries: list[ModelSummary]) -> go.Figure:
    fig = go.Figure()
    for i, s in enumerate(summaries):
        keys = list(s.category_accuracy)
        values = [None if s.category_accuracy[k] is None else s.category_accuracy[k] * 100 for k in keys]
        fig.add_bar(name=label(s.model_id), y=[CATEGORY_NAMES.get(k, k) for k in keys], x=values, orientation="h",
                    marker=dict(color=SERIES[i], cornerradius=4), text=["" if v is None else f"{v:.0f}%" for v in values],
                    textposition="outside", textfont_color=INK, cliponaxis=False,
                    customdata=[s.category_scored[k] for k in keys],
                    hovertemplate="%{y}<br>%{x:.1f}% correct<br>%{customdata} scored cases<extra>%{fullData.name}</extra>")
    _style(fig, 110 + 90 * max(1, len(summaries[0].category_accuracy)), "Covered-case accuracy (%)")
    fig.update_layout(barmode="group", bargap=0.35, bargroupgap=0.08)
    fig.update_xaxes(range=[0, 108], tickvals=[0, 25, 50, 75, 100])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return fig


def tradeoff(points: list[tuple[int, str, float, float]], x_title: str, x_format: str) -> go.Figure:
    """Points are (series index, model ID, x, accuracy between 0 and 1)."""
    fig = go.Figure()
    top = max([p[2] for p in points], default=0)
    for i, model_id, x, y in points:
        on_left = x > top / 2 if top else i % 2 == 1  # keeps labels inside the plot and off each other
        fig.add_scatter(x=[x], y=[y * 100], mode="markers+text", name=label(model_id), text=[f"  {label(model_id)}  "],
                        textposition="middle left" if on_left else "middle right", textfont_color=INK, cliponaxis=False,
                        marker=dict(color=SERIES[i], size=14, line=dict(color=SURFACE, width=2)),
                        hovertemplate=f"{x_title}: %{{x:{x_format}}}<br>Accuracy: %{{y:.1f}}%<extra>%{{fullData.name}}</extra>")
    _style(fig, 340, x_title, "Covered-case accuracy (%)")
    fig.update_xaxes(range=[-top * 0.25, top * 1.35] if top else [-1, 1], tickformat=x_format)
    if not top:
        fig.update_xaxes(tickvals=[0])
    fig.update_yaxes(range=[0, 112], tickvals=[0, 25, 50, 75, 100])
    fig.update_layout(showlegend=len(points) > 1)
    return fig


def latency_curve(outcomes: list[Outcome], model_ids: list[str]) -> go.Figure:
    fig = go.Figure()
    for i, model_id in enumerate(model_ids):
        times = sorted(o.latency_ms for o in outcomes if o.model_id == model_id and o.latency_ms is not None)
        fig.add_scatter(x=times, y=[(n + 1) / len(times) * 100 for n in range(len(times))], name=label(model_id),
                        mode="lines", line=dict(color=SERIES[i], width=2, shape="hv"),
                        hovertemplate="%{y:.0f}% of replies within %{x:,.0f} ms<extra>%{fullData.name}</extra>")
    _style(fig, 340, "Time to reply (ms)", "Replies finished (%)")
    fig.update_yaxes(range=[0, 103])
    fig.update_xaxes(rangemode="tozero")
    fig.update_layout(showlegend=len(model_ids) > 1)
    return fig
