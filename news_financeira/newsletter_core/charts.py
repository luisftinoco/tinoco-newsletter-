"""Geração de gráfico minimalista Tinoco.io (5–6 pregões) com matplotlib headless."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import matplotlib

matplotlib.use("Agg")  # Obrigatório antes de pyplot em servidor Linux sem display
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

from .schemas import RelativeSeries

logger = logging.getLogger("newsletter")


def _format_pct_axis(val: float, _pos: int) -> str:
    """Formata eixo Y em percentual PT-BR."""
    if abs(val) < 0.05:
        return "0%"
    sign = "+" if val > 0 else "-"
    return f"{sign}{abs(val):.1f}%".replace(".", ",")


def generate_performance_chart(
    series: Optional[RelativeSeries],
    output_path: Path,
) -> Optional[Path]:
    """
    Gera PNG minimalista comparando Ibovespa, S&P 500 e Dólar nos últimos pregões.

    Returns:
        `output_path` em caso de sucesso, ou `None` se a série for insuficiente.
    """
    if series is None or len(series.dates) < 3:
        return None

    n = len(series.dates)
    if not (len(series.ibov_pct) == n and len(series.sp500_pct) == n and len(series.dolar_pct) == n):
        return None

    output_path.parent.mkdir(parents=True, exist_ok=True)
    x = list(range(n))

    fig, ax = plt.subplots(figsize=(6.4, 2.65), dpi=150)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")

    ax.axhline(0.0, color="#cbd5e1", linewidth=1.0, linestyle=":", zorder=1)

    curves = [
        ("Ibov", series.ibov_pct, "#1a2a6c", "-", 2.4),
        ("S&P", series.sp500_pct, "#d97706", "-", 2.0),
        ("Dólar", series.dolar_pct, "#64748b", "--", 1.8),
    ]

    endpoints: list[tuple[float, str, str]] = []
    for name, values, color, linestyle, lw in curves:
        ax.plot(
            x,
            values,
            color=color,
            linestyle=linestyle,
            linewidth=lw,
            marker="o",
            markersize=3.2,
            zorder=3,
        )
        last_v = values[-1]
        sign = "+" if last_v > 0 else ("-" if last_v < 0 else "")
        label_txt = f"{name} {sign}{abs(last_v):.1f}%".replace(".", ",")
        endpoints.append((last_v, label_txt, color))

    # Ajusta verticalmente rótulos finais muito próximos para evitar sobreposição
    all_vals = [*series.ibov_pct, *series.sp500_pct, *series.dolar_pct, 0.0]
    y_span = max(1.0, max(all_vals) - min(all_vals))
    min_gap = y_span * 0.14

    endpoints.sort(key=lambda item: item[0])
    placed_y: list[float] = []
    for raw_y, label_txt, color in endpoints:
        y_pos = raw_y
        if placed_y and (y_pos - placed_y[-1]) < min_gap:
            y_pos = placed_y[-1] + min_gap
        placed_y.append(y_pos)
        ax.text(
            n - 0.85,
            y_pos,
            label_txt,
            color=color,
            fontsize=8.2,
            fontweight="bold",
            va="center",
            ha="left",
        )

    ax.set_xlim(-0.15, n - 1 + 1.15)
    pad = y_span * 0.18
    ax.set_ylim(min(all_vals) - pad, max(max(all_vals), max(placed_y)) + pad)

    ax.set_xticks(x)
    ax.set_xticklabels(series.dates, fontsize=8.0, color="#64748b")
    ax.yaxis.set_major_formatter(FuncFormatter(_format_pct_axis))
    ax.tick_params(axis="y", labelsize=8.0, colors="#64748b", length=0)
    ax.tick_params(axis="x", length=0, pad=6)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#e2e8f0")
    ax.spines["bottom"].set_color("#e2e8f0")
    ax.grid(axis="y", color="#f1f5f9", linewidth=0.8, zorder=0)

    ax.set_title(
        f"Desempenho relativo ({series.dates[0]} a {series.dates[-1]})",
        loc="left",
        fontsize=9.5,
        fontweight="bold",
        color="#0f172a",
        pad=10,
    )
    fig.text(
        0.98,
        0.02,
        "Fonte: Yahoo Finance · Tinoco.io",
        ha="right",
        va="bottom",
        fontsize=7.2,
        color="#94a3b8",
    )

    plt.tight_layout(rect=[0, 0.05, 1, 1])
    try:
        fig.savefig(output_path, dpi=150, facecolor="#ffffff")
    finally:
        plt.close(fig)

    logger.info(f"Gráfico de desempenho salvo em {output_path}")
    return output_path
