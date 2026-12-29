"""Gráficos Plotly do diário."""

import plotly.graph_objects as go


def _html(figura):
    figura.update_layout(margin={"l": 40, "r": 10, "t": 40, "b": 40}, height=320)
    return figura.to_html(full_html=False, include_plotlyjs="cdn")


def presencas(dados):
    figura = go.Figure(go.Bar(x=[mes for mes, _ in dados], y=[total for _, total in dados]))
    figura.update_layout(title="Presenças por mês", yaxis_title="Dias")
    figura.update_xaxes(type="category")
    return _html(figura)
