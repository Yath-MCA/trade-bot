"""Candlestick chart for one symbol. Empty frames are not drawn."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from services.database_service import StoredSignal


def price_chart(frame: pd.DataFrame, title: str, markers: list[StoredSignal] | None = None) -> go.Figure:
    view = frame.tail(300).copy()
    figure = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        row_heights=[0.74, 0.26],
        vertical_spacing=0.04,
    )
    figure.add_trace(
        go.Candlestick(
            x=view["time"],
            open=view["open"],
            high=view["high"],
            low=view["low"],
            close=view["close"],
            name="Price",
            increasing_line_color="#3DDC97",
            decreasing_line_color="#F85149",
        ),
        row=1,
        col=1,
    )
    figure.add_trace(
        go.Scatter(x=view["time"], y=view["supertrend"], name="Supertrend", line={"color": "#3DDC97", "width": 1.6}),
        row=1,
        col=1,
    )
    figure.add_trace(
        go.Scatter(x=view["time"], y=view["bb_upper"], name="BB upper", line={"color": "#F85149", "width": 1}),
        row=1,
        col=1,
    )
    figure.add_trace(
        go.Scatter(
            x=view["time"],
            y=view["bb_lower"],
            name="BB lower",
            line={"color": "#56D4DD", "width": 1},
            fill="tonexty",
            fillcolor="rgba(88,166,255,0.08)",
        ),
        row=1,
        col=1,
    )
    figure.add_trace(
        go.Scatter(x=view["time"], y=view["bb_basis"], name="BB basis", line={"color": "#58A6FF", "width": 1, "dash": "dot"}),
        row=1,
        col=1,
    )
    for name, color in (("pivot", "#D29922"), ("r1", "#F85149"), ("s1", "#3DDC97")):
        figure.add_trace(
            go.Scatter(x=view["time"], y=view[name], name=name.upper(), line={"color": color, "width": 1, "dash": "dash"}),
            row=1,
            col=1,
        )
    lows = {pd.Timestamp(stamp).strftime("%Y-%m-%d %H:%M"): low for stamp, low in zip(view["time"], view["low"])}
    marks = markers or []
    if marks:
        figure.add_trace(
            go.Scatter(
                x=[pd.to_datetime(item.candle_time) for item in marks],
                y=[lows.get(item.candle_time, item.price) for item in marks],
                mode="markers+text",
                text=["BUY"] * len(marks),
                textposition="bottom center",
                name="BUY",
                marker={"color": "#3DDC97", "size": 11, "symbol": "triangle-up"},
            ),
            row=1,
            col=1,
        )
    figure.add_trace(
        go.Scatter(x=view["time"], y=view["rsi"], name="RSI", line={"color": "#BC8CFF", "width": 1.6}),
        row=2,
        col=1,
    )
    figure.add_hline(y=70, line_dash="dot", line_color="#8B949E", row=2, col=1)
    figure.update_layout(
        template="plotly_dark",
        height=680,
        title=title,
        xaxis_rangeslider_visible=False,
        legend={"orientation": "h", "y": 1.02},
        margin={"l": 10, "r": 10, "t": 48, "b": 10},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    figure.update_yaxes(title_text="RSI", row=2, col=1)
    return figure
