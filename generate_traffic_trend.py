#!/usr/bin/python3
"""
Traffic trend over time.

GitHub only exposes 14 days of traffic, so the useful signal is to snapshot the
totals on every scheduled run and keep them. Each run appends today's numbers to
data/traffic-history.json (keyed by date, so re-running the same day just
overwrites) and redraws generated/traffic-trend.svg from that history.
"""

import datetime as dt
import json
import os
from typing import Any, Dict, List

import gh_api
from svg_style import card

HISTORY_PATH = "data/traffic-history.json"
WIDTH = 460
CHART_H = 90


def snapshot(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    """
    Totals for the current run across all owned repositories.
    """
    return {
        "views": sum(r["views"] for r in rows),
        "uniques": sum(r["uniques"] for r in rows),
        "clones": sum(r["clones"] for r in rows),
    }


def load_history() -> Dict[str, Dict[str, int]]:
    if not os.path.isfile(HISTORY_PATH):
        return {}
    with open(HISTORY_PATH) as f:
        return json.load(f)


def save_history(history: Dict[str, Dict[str, int]]) -> None:
    gh_api.ensure_dir(os.path.dirname(HISTORY_PATH))
    with open(HISTORY_PATH, "w") as f:
        json.dump(history, f, indent=1, sort_keys=True)
        f.write("\n")


def render(history: Dict[str, Dict[str, int]], days: int = 30) -> str:
    """
    Draw two sparklines (views and clones) over the recorded history.
    """
    keys = sorted(history)[-days:]
    height = 168
    if len(keys) < 2:
        body = [
            '<text class="label" x="20" y="70">Collecting history - '
            "come back after a few scheduled runs.</text>"
        ]
        return card(WIDTH, height, "Traffic trend", "\n".join(body))

    points = [(k, history[k].get("views", 0), history[k].get("clones", 0)) for k in keys]
    # Left margin doubles as room for the y-axis labels ("100%" needs ~28px).
    x0, x1 = 44, WIDTH - 30
    y0, y1 = 55, 55 + CHART_H
    step = (x1 - x0) / max(len(points) - 1, 1)
    # Dates at y1+18, legend at y1+38, scale note at y1+54 must all sit inside
    # the viewport, so grow the card to fit them plus a bottom margin.
    height = y1 + 65

    def polyline(index: int) -> str:
        # Each series is scaled to its own peak: clones routinely exceed views
        # by an order of magnitude, and a shared scale flattens the smaller one.
        peak_i = max(p[index] for p in points) or 1
        return " ".join(
            f"{x0 + i * step:.1f},{y1 - int(CHART_H * p[index] / peak_i)}"
            for i, p in enumerate(points)
        )

    # X-axis ticks: label up to 5 evenly spaced dates; the first/last anchor
    # at the plot edges so labels never overflow the card.
    n_ticks = min(len(points), 5)
    tick_idx = sorted({round(i * (len(points) - 1) / (n_ticks - 1)) for i in range(n_ticks)})
    ticks = []
    for t in tick_idx:
        tx = x0 + t * step
        anchor = "start" if t == tick_idx[0] else ("end" if t == tick_idx[-1] else "middle")
        ticks.append(
            f'<line class="grid-line" x1="{tx:.1f}" y1="{y1}" x2="{tx:.1f}" y2="{y1 + 4}" />'
        )
        ticks.append(
            f'<text class="muted" x="{tx:.1f}" y="{y1 + 18}" '
            f'text-anchor="{anchor}">{keys[t]}</text>'
        )

    body = [
        f'<line class="grid-line" x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" />',
        # Relative y-axis: each series is normalised to its own peak, so both
        # lines span the full height and 0/50/100% is exact for each of them.
        f'<line class="grid-line" x1="{x0}" y1="{y0}" x2="{x1}" y2="{y0}" />',
        f'<line class="grid-line" x1="{x0}" y1="{y0 + CHART_H // 2}" '
        f'x2="{x1}" y2="{y0 + CHART_H // 2}" />',
        f'<text class="muted" x="{x0 - 6}" y="{y0 + 4}" text-anchor="end">100%</text>',
        f'<text class="muted" x="{x0 - 6}" y="{y0 + CHART_H // 2 + 4}" '
        f'text-anchor="end">50%</text>',
        f'<text class="muted" x="{x0 - 6}" y="{y1 + 4}" text-anchor="end">0</text>',
        f'<polyline fill="none" stroke="#216e39" stroke-width="2" '
        f'points="{polyline(2)}" />',
        f'<polyline fill="none" stroke="#0366d6" stroke-width="2" '
        f'points="{polyline(1)}" />',
        *ticks,
        f'<text class="label" x="{x0}" y="{y1 + 38}">'
        f'<tspan fill="#0366d6">&#9644;</tspan> views (peak {max(p[1] for p in points):,})&#160;&#160;'
        f'<tspan fill="#216e39">&#9644;</tspan> clones (peak {max(p[2] for p in points):,})</text>',
        '<text class="muted" x="' + str(x0) + '" y="' + str(y1 + 54) + '">'
        'each line scaled to its own peak</text>',
    ]
    return card(WIDTH, height, "Traffic trend", "\n".join(body))


def main() -> None:
    rows = []
    for repo in gh_api.owned_repos():
        views = gh_api.rest(f"repos/{repo['full_name']}/traffic/views") or {}
        clones = gh_api.rest(f"repos/{repo['full_name']}/traffic/clones") or {}
        rows.append(
            {
                "views": views.get("count", 0),
                "uniques": views.get("uniques", 0),
                "clones": clones.get("count", 0),
            }
        )

    history = load_history()
    today = dt.date.today().isoformat()
    history[today] = snapshot(rows)
    save_history(history)

    gh_api.ensure_dir("generated")
    with open("generated/traffic-trend.svg", "w") as f:
        f.write(render(history))
    print(
        f"recorded {today} ({history[today]}) - {len(history)} day(s) of history, "
        "generated/traffic-trend.svg written"
    )


if __name__ == "__main__":
    main()