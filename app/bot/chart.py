"""Graphique de la projection (PNG) : trois scénarios et le total versé."""

from io import BytesIO

import matplotlib

matplotlib.use("Agg")  # pas d'écran sur le serveur

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from app.core.projection import Projection  # noqa: E402

_COLORS = {"Prudent": "#8a94a6", "Attendu": "#1f6feb", "Optimiste": "#2da44e"}


def _thousands(value: float, _: int) -> str:
    return f"{value / 1000:g} k€" if value else "0"


def render_chart(projection: Projection) -> bytes:
    """Courbes de capital par année pour chaque scénario ; la ligne grise est ce que tu verses de ta poche."""
    years = list(range(projection.years + 1))
    invested = [float(projection.capital + projection.monthly * 12 * year) for year in years]
    figure, axis = plt.subplots(figsize=(7, 4), dpi=150)
    try:
        axis.fill_between(years, invested, color="#d0d7de", alpha=0.6, label="Versé")
        for scenario in projection.scenarios:
            axis.plot(
                years,
                [float(value) for value in scenario.yearly],
                color=_COLORS[scenario.label],
                linewidth=2,
                label=f"{scenario.label} {float(scenario.rate) * 100:g} %",
            )
        axis.set_title(f"Projection à {projection.years} ans", loc="left", fontsize=12, fontweight="bold")
        axis.set_xlabel("Années")
        axis.yaxis.set_major_formatter(FuncFormatter(_thousands))
        axis.grid(axis="y", alpha=0.3)
        axis.spines[["top", "right"]].set_visible(False)
        axis.legend(frameon=False, loc="upper left")
        figure.tight_layout()
        buffer = BytesIO()
        figure.savefig(buffer, format="png")
        return buffer.getvalue()
    finally:
        plt.close(figure)
