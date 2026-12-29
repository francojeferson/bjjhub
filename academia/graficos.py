"""Gráficos Plotly do diário."""

import plotly.graph_objects as go

ZONAS = [  # fração da frequência máxima, conforme o material
    ("Sem intensidade", 0.0, 0.4, "#6c757d"),
    ("Baixa", 0.4, 0.6, "#198754"),
    ("Moderada", 0.6, 0.8, "#ffc107"),
    ("Alta", 0.8, 1.0, "#dc3545"),
]


def _html(figura):
    figura.update_layout(margin={"l": 40, "r": 10, "t": 40, "b": 40}, height=320)
    return figura.to_html(full_html=False, include_plotlyjs="cdn")


def frequencia_cardiaca(amostras, maxima):
    figura = go.Figure(
        go.Scatter(
            x=list(range(1, len(amostras) + 1)), y=amostras, mode="lines+markers", name="bpm"
        )
    )
    for nome, de, ate, cor in ZONAS:
        figura.add_hrect(
            y0=de * maxima,
            y1=ate * maxima,
            fillcolor=cor,
            opacity=0.12,
            line_width=0,
            annotation_text=nome,
            annotation_position="top left",
        )
    piso, teto = min(amostras), max(amostras)
    figura.update_layout(
        title=f"Frequência cardíaca (máxima estimada: {maxima:.0f})",
        xaxis_title="Medição",
        yaxis_title="bpm",
        yaxis_range=[min(piso - 10, maxima * 0.35), max(teto + 10, maxima)],
    )
    return _html(figura)


def presencas(dados):
    figura = go.Figure(go.Bar(x=[mes for mes, _ in dados], y=[total for _, total in dados]))
    figura.update_layout(title="Presenças por mês", yaxis_title="Dias")
    figura.update_xaxes(type="category")
    return _html(figura)
